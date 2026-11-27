"""Flagproof CLI entry point."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import typer

from flagproof import __version__
from flagproof.audit import append_audit
from flagproof.checks.verify import exit_code_for, verify
from flagproof.config.loader import load_config
from flagproof.constants import EXIT_OK, EXIT_VIOLATED, SOLVER_TIMEOUT_MS
from flagproof.engine.parity import DEFAULT_ENGINE_TEST_DATA, run_parity
from flagproof.errors import FlagproofError, UsageError
from flagproof.invariants.parser import load_invariants
from flagproof.report.text import render_text

app = typer.Typer(
    name="flagproof",
    help="Don't sample your flags. Prove them.",
    no_args_is_help=True,
)


@dataclass
class GlobalOpts:
    """Shared CLI options populated by the root callback."""

    environment: str | None = None
    document: Path | None = None
    invariants: Path = Path("flagproof.yaml")
    out: Path = Path("out")
    fmt: str = "text"
    timeout_ms: int = SOLVER_TIMEOUT_MS
    no_llm: bool = False
    no_color: bool = False
    verbose: bool = False


def _supports_utf8_stdout() -> bool:
    enc = getattr(sys.stdout, "encoding", None) or ""
    return "utf" in enc.lower()


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option("--version", help="Print version and exit."),
    ] = False,
    environment: Annotated[
        str | None,
        typer.Option("--environment", help="Flagsmith environment name override."),
    ] = None,
    document: Annotated[
        Path | None,
        typer.Option("--document", help="Local environment document JSON path (offline mode)."),
    ] = None,
    invariants: Annotated[
        Path,
        typer.Option("--invariants", help="Path to flagproof.yaml."),
    ] = Path("flagproof.yaml"),
    out: Annotated[
        Path,
        typer.Option("--out", help="Output directory."),
    ] = Path("out"),
    fmt: Annotated[
        str,
        typer.Option("--format", help="Output format: text or json."),
    ] = "text",
    timeout_ms: Annotated[
        int,
        typer.Option("--timeout-ms", help="Per-query solver timeout in milliseconds."),
    ] = SOLVER_TIMEOUT_MS,
    no_llm: Annotated[
        bool,
        typer.Option("--no-llm", help="Disable LLM agents and use deterministic templates."),
    ] = False,
    no_color: Annotated[
        bool,
        typer.Option("--no-color", help="Disable ANSI color output."),
    ] = False,
    verbose: Annotated[
        bool,
        typer.Option("-v", "--verbose", help="Verbose output on stderr."),
    ] = False,
) -> None:
    """Flagproof CLI root callback."""
    if version:
        typer.echo(f"flagproof {__version__}")
        raise typer.Exit(EXIT_OK)

    if fmt not in ("text", "json"):
        typer.echo(f"Invalid --format {fmt!r}: expected 'text' or 'json'.", err=True)
        raise typer.Exit(3)

    ctx.obj = GlobalOpts(
        environment=environment,
        document=document,
        invariants=invariants,
        out=out,
        fmt=fmt,
        timeout_ms=timeout_ms,
        no_llm=no_llm,
        no_color=no_color or bool(os.getenv("NO_COLOR")),
        verbose=verbose,
    )


@app.command("verify")
def verify_cmd(
    ctx: typer.Context,
    keeps: Annotated[
        bool,
        typer.Option("--keeps", help="Also verify absolute keeps against current config."),
    ] = False,
    all_segments: Annotated[
        bool,
        typer.Option(
            "--all-segments", help="Count coverage over all segments, not just overrides."
        ),
    ] = False,
    roster: Annotated[
        Path | None,
        typer.Option("--roster", help="JSON list of user traits for roster match count."),
    ] = None,
    document: Annotated[
        Path | None,
        typer.Option("--document", help="Local environment document JSON path."),
    ] = None,
    invariants: Annotated[
        Path | None,
        typer.Option("--invariants", help="Path to flagproof.yaml."),
    ] = None,
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Output directory."),
    ] = None,
    fmt: Annotated[
        str | None,
        typer.Option("--format", help="Output format: text or json."),
    ] = None,
    timeout_ms: Annotated[
        int | None,
        typer.Option("--timeout-ms", help="Per-query solver timeout in milliseconds."),
    ] = None,
    environment: Annotated[
        str | None,
        typer.Option("--environment", help="Flagsmith environment name override."),
    ] = None,
    no_llm: Annotated[
        bool,
        typer.Option("--no-llm", help="Disable LLM agents."),
    ] = False,
    no_color: Annotated[
        bool,
        typer.Option("--no-color", help="Disable ANSI color output."),
    ] = False,
) -> None:
    """Verify all invariants in flagproof.yaml against the Flagsmith environment."""
    opts: GlobalOpts = ctx.obj if isinstance(ctx.obj, GlobalOpts) else GlobalOpts()
    doc_path = document if document is not None else opts.document
    inv_path = invariants if invariants is not None else opts.invariants
    out_dir = out if out is not None else opts.out
    output_fmt = fmt if fmt is not None else opts.fmt
    t_ms = timeout_ms if timeout_ms is not None else opts.timeout_ms
    env_override = environment if environment is not None else opts.environment
    use_color = not (no_color or opts.no_color)

    if output_fmt not in ("text", "json"):
        typer.echo(f"Invalid --format {output_fmt!r}: expected 'text' or 'json'.", err=True)
        raise typer.Exit(3)

    try:
        config, sha = load_config(
            document=doc_path,
            environment=env_override,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(
            inv_path,
            config,
            environment_override=env_override,
        )

        roster_data: list[dict[str, Any]] | None = None
        if roster is not None:
            if not roster.is_file():
                raise UsageError(f"Roster file not found: {roster}")
            try:
                loaded = json.loads(roster.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise UsageError(f"Could not parse roster {roster}: {exc}") from exc
            if not isinstance(loaded, list):
                raise UsageError(f"Roster {roster} must be a JSON array")
            roster_data = loaded

        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise UsageError(f"Output directory not writable: {out_dir}") from exc

        findings_doc = verify(
            config,
            inv_file,
            timeout_ms=t_ms,
            roster=roster_data,
            all_segments=all_segments,
            check_keeps=keeps,
            parity_bugs_path=out_dir / "parity_bugs.jsonl",
        )

        findings_path = out_dir / "findings.json"
        try:
            findings_path.write_text(
                findings_doc.model_dump_json(by_alias=True, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            raise UsageError(f"Output directory not writable: {out_dir}") from exc

        code = exit_code_for(findings_doc)
        summary_verdict = "VIOLATED" if code == 1 else "UNKNOWN" if code == 2 else "PROVED"
        append_audit(
            actor="cli",
            command="verify",
            environment=config.environment,
            config_sha256=sha,
            result=summary_verdict,
            finding_ids=[f.id for f in findings_doc.findings],
            exit_code=code,
            write=False,
        )

        if output_fmt == "json":
            typer.echo(findings_doc.model_dump_json(by_alias=True, indent=2))
        else:
            typer.echo(
                render_text(
                    findings_doc,
                    color=use_color,
                    ascii_icons=not _supports_utf8_stdout(),
                    report_path=str(out_dir / "report.html"),
                )
            )
        raise typer.Exit(code)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("parity")
def parity_cmd(
    engine_test_data: Annotated[
        Path,
        typer.Option(
            "--engine-test-data",
            help="Path to Flagsmith engine-test-data repository.",
        ),
    ] = DEFAULT_ENGINE_TEST_DATA,
) -> None:
    """Run engine-test-data through Flagsmith's engine and Flagproof's Z3 encoder."""
    try:
        report = run_parity(engine_test_data)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc

    typer.echo(
        f"agree {report.agree} | disagree {len(report.disagree)} "
        f"| skipped-unsupported {len(report.skipped_unsupported)}"
    )
    for case_id, feat_name, expected, got in report.disagree:
        typer.echo(f"  DISAGREE {case_id} feature={feat_name}: expected={expected} got={got}")
    for case_id, reasons in report.skipped_unsupported:
        typer.echo(f"  SKIP {case_id}: {', '.join(reasons)}")

    raise typer.Exit(EXIT_OK if not report.disagree else EXIT_VIOLATED)
