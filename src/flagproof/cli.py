"""Flagproof CLI entry point."""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import typer

from flagproof import __version__
from flagproof.actions.model import load_change
from flagproof.audit import append_audit
from flagproof.checks.diff import diff_change
from flagproof.checks.fixprove import (
    FixResult,
    generate_fixes,
    load_plan,
    prove_plan,
    write_plan,
)
from flagproof.checks.lint import LintReport, run_lint
from flagproof.checks.verify import FindingsDoc, exit_code_for, verify
from flagproof.config.loader import load_config
from flagproof.constants import (
    EXIT_OK,
    EXIT_UNKNOWN,
    EXIT_USAGE_ERROR,
    EXIT_VIOLATED,
    MAX_FIX_CANDIDATES,
    SOLVER_TIMEOUT_MS,
    CandidateStatus,
    CollisionVerdict,
    PreflightVerdict,
    Verdict,
)
from flagproof.engine.parity import DEFAULT_ENGINE_TEST_DATA, run_parity
from flagproof.engine.replay import DecidedByEntry, explain_decided_by, replay_user
from flagproof.errors import FlagproofError, UsageError
from flagproof.invariants.compile import eval_invariant_violation_concrete
from flagproof.invariants.parser import load_invariants
from flagproof.report.card import render_report
from flagproof.report.text import (
    render_diff_text,
    render_explain_text,
    render_fix_text,
    render_lint_text,
    render_text,
)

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


def _ensure_out_dir(out_dir: Path) -> None:
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        probe = out_dir / ".flagproof_write_test"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise UsageError(f"Output directory not writable: {out_dir}") from exc


def _resolve_opts(
    ctx: typer.Context,
    *,
    document: Path | None = None,
    invariants: Path | None = None,
    out: Path | None = None,
    fmt: str | None = None,
    timeout_ms: int | None = None,
    environment: str | None = None,
    no_llm: bool = False,
    no_color: bool = False,
) -> tuple[GlobalOpts, str, bool]:
    base: GlobalOpts = ctx.obj if isinstance(ctx.obj, GlobalOpts) else GlobalOpts()
    merged = GlobalOpts(
        environment=environment if environment is not None else base.environment,
        document=document if document is not None else base.document,
        invariants=invariants if invariants is not None else base.invariants,
        out=out if out is not None else base.out,
        fmt=fmt if fmt is not None else base.fmt,
        timeout_ms=timeout_ms if timeout_ms is not None else base.timeout_ms,
        no_llm=no_llm or base.no_llm,
        no_color=no_color or base.no_color or bool(os.getenv("NO_COLOR")),
        verbose=base.verbose,
    )
    if merged.fmt not in ("text", "json"):
        typer.echo(
            f"Invalid --format {merged.fmt!r}: expected 'text' or 'json'.",
            err=True,
        )
        raise typer.Exit(EXIT_USAGE_ERROR)
    return merged, merged.fmt, not merged.no_color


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
        raise typer.Exit(EXIT_USAGE_ERROR)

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
        typer.Option("--roster", help="JSON list of user trait maps for roster match count."),
    ] = None,
    explain: Annotated[
        bool,
        typer.Option(
            "--explain", help="Populate Finding.explanation via Explainer agent/template."
        ),
    ] = False,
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
    opts, output_fmt, use_color = _resolve_opts(
        ctx,
        document=document,
        invariants=invariants,
        out=out,
        fmt=fmt,
        timeout_ms=timeout_ms,
        environment=environment,
        no_llm=no_llm,
        no_color=no_color,
    )
    t0 = time.perf_counter()
    try:
        config, sha = load_config(
            document=opts.document,
            environment=opts.environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(
            opts.invariants,
            config,
            environment_override=opts.environment,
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

        _ensure_out_dir(opts.out)
        findings_doc = verify(
            config,
            inv_file,
            timeout_ms=opts.timeout_ms,
            roster=roster_data,
            all_segments=all_segments,
            check_keeps=keeps,
            parity_bugs_path=opts.out / "parity_bugs.jsonl",
        )

        decided_map: dict[str, dict[str, DecidedByEntry]] = {}
        fixes_map: dict[str, FixResult] = {}
        for f in findings_doc.findings:
            if f.verdict == Verdict.VIOLATED and f.witness is not None:
                decided_map[f.id] = explain_decided_by(config, f.witness)
                fixes_map[f.id] = generate_fixes(
                    config,
                    inv_file,
                    f,
                    timeout_ms=opts.timeout_ms,
                )
                if explain:
                    from flagproof.agents.explainer import explain_finding

                    f.explanation = explain_finding(
                        config,
                        inv_file,
                        f,
                        use_llm=not opts.no_llm,
                        verbose=opts.verbose,
                    )

        (opts.out / "findings.json").write_text(
            findings_doc.model_dump_json(by_alias=True, indent=2) + "\n",
            encoding="utf-8",
        )
        report_html = render_report(
            findings_doc,
            fixes=fixes_map,
            roster_note=roster is not None,
            decided_by=decided_map,
        )
        (opts.out / "report.html").write_text(report_html, encoding="utf-8")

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
        if opts.verbose:
            ms = int((time.perf_counter() - t0) * 1000)
            s = findings_doc.summary
            typer.echo(
                f"level=info cmd=verify ms={ms} verdicts={s.violated}v/{s.proved}p/{s.unknown}u",
                err=True,
            )

        if output_fmt == "json":
            typer.echo(findings_doc.model_dump_json(by_alias=True, indent=2))
        else:
            typer.echo(
                render_text(
                    findings_doc,
                    color=use_color,
                    ascii_icons=not _supports_utf8_stdout(),
                    report_path=str(opts.out / "report.html"),
                    roster_note=roster is not None,
                )
            )
        raise typer.Exit(code)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("lint")
def lint_cmd(
    ctx: typer.Context,
    strict: Annotated[
        bool,
        typer.Option("--strict", help="Exit 1 if any lint finding is reported."),
    ] = False,
    document: Annotated[
        Path | None,
        typer.Option("--document", help="Local environment document JSON path."),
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
) -> None:
    """Detect shadowed overrides, unreachable variants, and impossible segments."""
    opts, output_fmt, _ = _resolve_opts(
        ctx,
        document=document,
        out=out,
        fmt=fmt,
        timeout_ms=timeout_ms,
        environment=environment,
    )
    try:
        config, sha = load_config(
            document=opts.document,
            environment=opts.environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        _ensure_out_dir(opts.out)
        findings, cov, notes = run_lint(config, timeout_ms=opts.timeout_ms)
        report = LintReport(
            environment=config.environment,
            config_sha256=sha,
            findings=findings,
            coverage=cov,
            notes=notes,
        )
        (opts.out / "lint.json").write_text(
            report.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )
        code = EXIT_VIOLATED if (strict and findings) else EXIT_OK
        append_audit(
            actor="cli",
            command="lint",
            environment=config.environment,
            config_sha256=sha,
            result=f"{len(findings)} findings",
            finding_ids=[f.id for f in findings],
            exit_code=code,
            write=False,
        )
        if output_fmt == "json":
            typer.echo(report.model_dump_json(indent=2))
        else:
            typer.echo(
                render_lint_text(
                    findings,
                    cov,
                    ascii_icons=not _supports_utf8_stdout(),
                )
            )
        raise typer.Exit(code)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("diff")
def diff_cmd(
    ctx: typer.Context,
    change: Annotated[
        Path | None,
        typer.Option("--change", help="Proposed change JSON or YAML file."),
    ] = None,
    between: Annotated[
        tuple[Path, Path] | None,
        typer.Option("--between", help="Compare two environment document snapshots: OLD NEW."),
    ] = None,
    alternatives: Annotated[
        bool,
        typer.Option("--alternatives", help="Generate safe fix alternatives on violation."),
    ] = False,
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
) -> None:
    """Verify a proposed action-DSL change against invariants and keeps."""
    opts, output_fmt, _ = _resolve_opts(
        ctx,
        document=document,
        invariants=invariants,
        out=out,
        fmt=fmt,
        timeout_ms=timeout_ms,
        environment=environment,
    )
    try:
        if between is not None:
            from flagproof.checks.culprit import behavioural_diff

            old_cfg, _ = load_config(document=between[0], environment=opts.environment)
            new_cfg, _ = load_config(document=between[1], environment=opts.environment)
            inv_file = load_invariants(
                opts.invariants,
                new_cfg,
                environment_override=opts.environment,
            )
            brep = behavioural_diff(old_cfg, new_cfg, inv_file, timeout_ms=opts.timeout_ms)
            _ensure_out_dir(opts.out)
            (opts.out / "between.json").write_text(
                brep.model_dump_json(by_alias=True, indent=2) + "\n",
                encoding="utf-8",
            )
            if output_fmt == "json":
                typer.echo(brep.model_dump_json(by_alias=True, indent=2))
            else:
                lines = [
                    f"Behaviour changed for {len(brep.changed_features)} feature(s): "
                    + (", ".join(c.feature for c in brep.changed_features) or "none"),
                    f"  {brep.culprit_summary}",
                ]
                for v in brep.new_violations:
                    w = (
                        " ".join(f"{k}={val}" for k, val in v.witness.traits.items())
                        if v.witness
                        else ""
                    )
                    lines.append(f"  violation: {v.invariant_id} ({w})")
                typer.echo("\n".join(lines))
            raise typer.Exit(EXIT_VIOLATED if brep.new_violations else EXIT_OK)

        if change is None:
            raise UsageError("Provide --change FILE or --between OLD NEW.", path="change")

        config, sha = load_config(
            document=opts.document,
            environment=opts.environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(
            opts.invariants,
            config,
            environment_override=opts.environment,
        )
        chg = load_change(change)
        _ensure_out_dir(opts.out)
        res = diff_change(
            config,
            inv_file,
            chg,
            timeout_ms=opts.timeout_ms,
            alternatives=alternatives,
        )
        (opts.out / "diff.json").write_text(
            res.model_dump_json(by_alias=True, indent=2) + "\n",
            encoding="utf-8",
        )
        code = 1 if res.verdict == Verdict.VIOLATED else 2 if res.verdict == Verdict.UNKNOWN else 0
        append_audit(
            actor="cli",
            command="diff",
            environment=config.environment,
            config_sha256=sha,
            result=res.verdict.value,
            finding_ids=[f.id for f in res.new_violations],
            exit_code=code,
            write=False,
        )
        if output_fmt == "json":
            typer.echo(res.model_dump_json(by_alias=True, indent=2))
        else:
            typer.echo(render_diff_text(res, ascii_icons=not _supports_utf8_stdout()))
        raise typer.Exit(code)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("explain")
def explain_cmd(
    ctx: typer.Context,
    traits: Annotated[
        str,
        typer.Option("--traits", help="JSON object of user traits."),
    ],
    identifier: Annotated[
        str | None,
        typer.Option("--identifier", help="Optional synthetic identifier."),
    ] = None,
    document: Annotated[
        Path | None,
        typer.Option("--document", help="Local environment document JSON path."),
    ] = None,
    invariants: Annotated[
        Path | None,
        typer.Option("--invariants", help="Path to flagproof.yaml."),
    ] = None,
    fmt: Annotated[
        str | None,
        typer.Option("--format", help="Output format: text or json."),
    ] = None,
    environment: Annotated[
        str | None,
        typer.Option("--environment", help="Flagsmith environment name override."),
    ] = None,
) -> None:
    """Show what Flagsmith serves for a user and which override/default decided each flag."""
    opts, output_fmt, _ = _resolve_opts(
        ctx,
        document=document,
        invariants=invariants,
        fmt=fmt,
        environment=environment,
    )
    try:
        try:
            traits_obj = json.loads(traits)
        except json.JSONDecodeError as exc:
            raise UsageError(f"Invalid --traits JSON: {exc}", path="traits") from exc
        if not isinstance(traits_obj, dict):
            raise UsageError("--traits must be a JSON object", path="traits")

        config, sha = load_config(
            document=opts.document,
            environment=opts.environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = (
            load_invariants(opts.invariants, config, environment_override=opts.environment)
            if opts.invariants.is_file()
            else None
        )
        ident = identifier or "fp-explain-000001"
        served = replay_user(config, traits_obj, ident)
        decided = explain_decided_by(config, traits_obj, ident)

        agrees = True
        for fname, st in served.items():
            if fname in decided and (
                decided[fname].enabled != st.enabled or decided[fname].value != st.value
            ):
                agrees = False
        if not agrees:
            typer.echo(
                "Warning: concrete evaluator disagreed with Flagsmith engine.",
                err=True,
            )

        inv_checks = (
            [
                (inv.id, not eval_invariant_violation_concrete(inv, traits_obj, served))
                for inv in inv_file.invariants
            ]
            if inv_file is not None
            else []
        )

        append_audit(
            actor="cli",
            command="explain",
            environment=config.environment,
            config_sha256=sha,
            finding_ids=[],
            result="ok" if agrees else "mismatch",
            exit_code=EXIT_OK,
            write=False,
        )
        if output_fmt == "json":
            payload = {
                "identifier": ident,
                "served": {
                    fname: {
                        "enabled": st.enabled,
                        "value": st.value,
                        "decided_by": decided[fname].decided_by
                        if fname in decided
                        else "environment_default",
                    }
                    for fname, st in sorted(served.items())
                },
                "invariants": [{"id": inv_id, "satisfied": ok} for inv_id, ok in inv_checks],
                "engine_agrees": agrees,
            }
            typer.echo(json.dumps(payload, indent=2))
        else:
            typer.echo(
                render_explain_text(
                    ident,
                    served,
                    decided,
                    invariants=inv_checks,
                    ascii_icons=not _supports_utf8_stdout(),
                )
            )
        raise typer.Exit(EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("fix")
def fix_cmd(
    ctx: typer.Context,
    finding: Annotated[
        str,
        typer.Option("--finding", help="Target finding ID (e.g. F-0001)."),
    ],
    max_candidates: Annotated[
        int,
        typer.Option("--max", help="Maximum accepted candidates to keep."),
    ] = MAX_FIX_CANDIDATES,
    no_llm: Annotated[
        bool,
        typer.Option("--no-llm", help="Use deterministic template candidates only."),
    ] = False,
    fixes_dir: Annotated[
        Path,
        typer.Option("--fixes-dir", help="Directory where accepted plans are written."),
    ] = Path("fixes"),
    document: Annotated[
        Path | None,
        typer.Option("--document", help="Local environment document JSON path."),
    ] = None,
    invariants: Annotated[
        Path | None,
        typer.Option("--invariants", help="Path to flagproof.yaml."),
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
) -> None:
    """Generate, prove, and write YAML fix plan files for a violated Finding."""
    opts, output_fmt, _ = _resolve_opts(
        ctx,
        document=document,
        invariants=invariants,
        fmt=fmt,
        timeout_ms=timeout_ms,
        environment=environment,
        no_llm=no_llm,
    )
    try:
        config, sha = load_config(
            document=opts.document,
            environment=opts.environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(
            opts.invariants,
            config,
            environment_override=opts.environment,
        )
        base_doc = verify(config, inv_file, timeout_ms=opts.timeout_ms)
        target = next((f for f in base_doc.findings if f.id == finding), None)
        if target is None:
            raise UsageError(f"Unknown finding ID {finding!r}", path="finding")

        from flagproof.agents.fixer import fix as agent_fix

        fix_res = agent_fix(
            config,
            inv_file,
            target,
            max_candidates=max_candidates,
            use_llm=not opts.no_llm,
            timeout_ms=opts.timeout_ms,
            verbose=opts.verbose,
        )
        written: list[tuple[str, str]] = []
        for idx, cand in enumerate(fix_res.accepted, start=1):
            p = write_plan(
                cand,
                target,
                out_dir=fixes_dir,
                environment=config.environment,
            )
            written.append((str(p), cand.candidate_id or f"C{idx}"))

        code = EXIT_OK if fix_res.accepted else EXIT_VIOLATED
        append_audit(
            actor="cli",
            command="fix",
            environment=config.environment,
            config_sha256=sha,
            result=f"{len(fix_res.accepted)} accepted",
            finding_ids=[target.id],
            exit_code=code,
            write=False,
        )
        if output_fmt == "json":
            payload = fix_res.model_dump(mode="json")
            payload["plans"] = [{"path": p, "candidate": c} for p, c in written]
            typer.echo(json.dumps(payload, indent=2))
        else:
            typer.echo(
                render_fix_text(
                    fix_res,
                    written_plans=written,
                    ascii_icons=not _supports_utf8_stdout(),
                )
            )
        raise typer.Exit(code)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("prove")
def prove_cmd(
    ctx: typer.Context,
    plan: Annotated[
        Path,
        typer.Option("--plan", help="Path to a fix plan YAML file (e.g. fixes/P-0001.yaml)."),
    ],
    document: Annotated[
        Path | None,
        typer.Option("--document", help="Local environment document JSON path."),
    ] = None,
    invariants: Annotated[
        Path | None,
        typer.Option("--invariants", help="Path to flagproof.yaml."),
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
) -> None:
    """Re-prove a fix plan file against current invariants and Flagsmith config."""
    opts, output_fmt, _ = _resolve_opts(
        ctx,
        document=document,
        invariants=invariants,
        fmt=fmt,
        timeout_ms=timeout_ms,
        environment=environment,
    )
    try:
        loaded_plan = load_plan(plan)
        config, sha = load_config(
            document=opts.document,
            environment=opts.environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(
            opts.invariants,
            config,
            environment_override=opts.environment,
        )
        res = prove_plan(loaded_plan, config, inv_file, timeout_ms=opts.timeout_ms)
        ok = res.status == CandidateStatus.ACCEPTED
        code = EXIT_OK if ok else EXIT_VIOLATED
        append_audit(
            actor="cli",
            command="prove",
            environment=config.environment,
            config_sha256=sha,
            result=res.status.value,
            finding_ids=loaded_plan.for_findings,
            exit_code=code,
            write=False,
        )
        if output_fmt == "json":
            typer.echo(res.model_dump_json(indent=2))
        else:
            if ok:
                typer.echo(f"{loaded_plan.plan_id}: ACCEPTED (all invariants and keeps proved)")
            else:
                reason = res.rejected_by.reason if res.rejected_by else "rejected"
                typer.echo(f"{loaded_plan.plan_id}: REJECTED ({reason})")
        raise typer.Exit(code)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("report")
def report_cmd(
    ctx: typer.Context,
    findings: Annotated[
        Path,
        typer.Option("--findings", help="Path to findings.json."),
    ] = Path("out/findings.json"),
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Output directory."),
    ] = None,
) -> None:
    """Re-render the single-file HTML report from an existing findings.json."""
    opts, _, _ = _resolve_opts(ctx, out=out)
    try:
        if not findings.is_file():
            raise UsageError(f"Findings file not found: {findings}")
        try:
            doc = FindingsDoc.model_validate_json(findings.read_text(encoding="utf-8"))
        except Exception as exc:
            raise UsageError(f"Could not parse findings file {findings}: {exc}") from exc

        _ensure_out_dir(opts.out)
        html = render_report(doc)
        dest = opts.out / "report.html"
        dest.write_text(html, encoding="utf-8")
        typer.echo(f"Wrote {dest}")
        raise typer.Exit(EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("mcp")
def mcp_cmd(
    http: Annotated[
        bool,
        typer.Option("--http", help="Serve streamable HTTP instead of stdio."),
    ] = False,
    port: Annotated[
        int,
        typer.Option("--port", help="HTTP port when --http is passed."),
    ] = 8765,
) -> None:
    """Start the read-only Flagproof MCP server."""
    from flagproof.mcp.server import run_mcp_server

    run_mcp_server(http=http, port=port)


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


@app.command("propose-invariant")
def propose_invariant_cmd(
    ctx: typer.Context,
    text: Annotated[
        str,
        typer.Argument(help="Plain-language rule to translate into a draft invariant."),
    ],
    proposals_dir: Annotated[
        Path,
        typer.Option("--proposals-dir", help="Directory for draft proposal files."),
    ] = Path("proposals"),
    document: Annotated[
        Path | None,
        typer.Option("--document", help="Local environment document JSON path."),
    ] = None,
    invariants: Annotated[
        Path | None,
        typer.Option("--invariants", help="Path to flagproof.yaml."),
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
) -> None:
    """Translate a plain-language rule into a validated draft YAML under proposals/."""
    opts, output_fmt, _ = _resolve_opts(
        ctx,
        document=document,
        invariants=invariants,
        fmt=fmt,
        timeout_ms=timeout_ms,
        environment=environment,
    )
    try:
        config, sha = load_config(
            document=opts.document,
            environment=opts.environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(
            opts.invariants,
            config,
            environment_override=opts.environment,
        )
        from flagproof.agents.policy_writer import propose as agent_propose

        prop = agent_propose(
            text,
            config,
            inv_file,
            proposals_dir=proposals_dir,
            timeout_ms=opts.timeout_ms,
            verbose=opts.verbose,
        )
        append_audit(
            actor="cli",
            command="propose-invariant",
            environment=config.environment,
            config_sha256=sha,
            result=prop.status,
            finding_ids=[],
            exit_code=EXIT_OK,
            write=False,
        )
        if output_fmt == "json":
            payload = {
                "status": prop.status,
                "draft_path": str(prop.draft_path) if prop.draft_path else None,
                "invariant": prop.invariant.model_dump(mode="json", by_alias=True)
                if prop.invariant
                else None,
                "validation": "ok" if prop.status == "ok" else "cannot_express",
                "dry_check_verdict": prop.dry_check_verdict.value
                if prop.dry_check_verdict
                else None,
                "reason": prop.reason,
            }
            typer.echo(json.dumps(payload, indent=2))
        else:
            if prop.status == "cannot_express":
                typer.echo(f"cannot_express: {prop.reason}")
            else:
                verdict_str = prop.dry_check_verdict.value if prop.dry_check_verdict else "UNKNOWN"
                typer.echo(f"Draft written: {prop.draft_path}")
                typer.echo(f"Validation: ok  |  Dry-check: {verdict_str}")
                typer.echo(
                    "Note: Draft only. A human must copy it to flagproof.yaml in a pull request."
                )
        raise typer.Exit(EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("watch")
def watch_cmd(
    ctx: typer.Context,
    interval: Annotated[
        int,
        typer.Option("--interval", help="Polling interval in seconds (minimum 5)."),
    ] = 30,
    webhook_port: Annotated[
        int | None,
        typer.Option("--webhook-port", help="Optional port for POST /webhook/flagsmith."),
    ] = None,
    open_draft_pr: Annotated[
        bool,
        typer.Option("--open-draft-pr", help="Open a draft GitHub PR on confirmed violation."),
    ] = False,
    repo: Annotated[
        str | None,
        typer.Option("--repo", help="GitHub org/repo slug for draft PRs."),
    ] = None,
    document_source: Annotated[
        Path | None,
        typer.Option("--document-source", help="Directory feed of JSON snapshots for demo/tests."),
    ] = None,
    document: Annotated[
        Path | None,
        typer.Option("--document", help="Local environment document JSON path."),
    ] = None,
    invariants: Annotated[
        Path | None,
        typer.Option("--invariants", help="Path to flagproof.yaml."),
    ] = None,
    timeout_ms: Annotated[
        int | None,
        typer.Option("--timeout-ms", help="Per-query solver timeout in milliseconds."),
    ] = None,
    environment: Annotated[
        str | None,
        typer.Option("--environment", help="Flagsmith environment name override."),
    ] = None,
) -> None:
    """Continuously monitor a Flagsmith environment for invariant regressions."""
    from flagproof.watch.watcher import make_directory_loader, run_watch

    opts, _, _ = _resolve_opts(
        ctx,
        document=document,
        invariants=invariants,
        timeout_ms=timeout_ms,
        environment=environment,
    )
    try:
        if interval < 5:
            raise UsageError(f"--interval must be at least 5 seconds, got {interval}")

        if document_source is not None:
            loader = make_directory_loader(document_source)
        elif opts.document is not None:
            doc_path = opts.document
            loader = lambda: load_config(document=doc_path, environment=opts.environment)  # noqa: E731
        else:
            api_url = os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com")
            server_key = os.getenv("FLAGSMITH_SERVER_KEY")
            loader = lambda: load_config(  # noqa: E731
                environment=opts.environment,
                api_url=api_url,
                server_key=server_key,
            )

        run_watch(
            interval=interval,
            webhook_port=webhook_port,
            open_draft=open_draft_pr,
            repo=repo or os.getenv("GITHUB_REPOSITORY"),
            document_loader=loader,
            invariants_path=opts.invariants,
        )
        raise typer.Exit(EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("apply")
def apply_cmd(
    ctx: typer.Context,
    plan: Annotated[
        Path,
        typer.Option("--plan", help="Path to an approved plan YAML under fixes/."),
    ],
    i_know_this_is_not_ci: Annotated[
        bool,
        typer.Option(
            "--i-know-this-is-not-ci",
            help="Allow local apply override when FLAGPROOF_DEMO=1.",
        ),
    ] = False,
    invariants: Annotated[
        Path | None,
        typer.Option("--invariants", help="Path to flagproof.yaml."),
    ] = None,
    timeout_ms: Annotated[
        int | None,
        typer.Option("--timeout-ms", help="Per-query solver timeout in milliseconds."),
    ] = None,
) -> None:
    """Re-prove a fix plan, apply via Flagsmith Management API, verify, or rollback."""
    from flagproof.apply.applier import apply_plan

    opts, output_fmt, _ = _resolve_opts(
        ctx,
        invariants=invariants,
        timeout_ms=timeout_ms,
    )
    try:
        if i_know_this_is_not_ci:
            typer.echo("WARNING: running apply outside CI (--i-know-this-is-not-ci).", err=True)
        res = apply_plan(
            plan,
            invariants_path=opts.invariants,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
            admin_key=os.getenv("FLAGSMITH_ADMIN_KEY"),
            local_override=i_know_this_is_not_ci,
            timeout_ms=opts.timeout_ms,
        )
        if output_fmt == "json":
            typer.echo(
                json.dumps(
                    {
                        "plan_id": res.plan_id,
                        "environment": res.environment,
                        "before_sha256": res.before_sha256,
                        "after_sha256": res.after_sha256,
                        "invariants_proved": res.invariants_proved,
                        "invariants_total": res.invariants_total,
                    },
                    indent=2,
                )
            )
        else:
            typer.echo(
                f"verified: {res.invariants_proved}/{res.invariants_total} invariants PROVED"
            )
        raise typer.Exit(EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("interlock")
def interlock_cmd(
    environment: Annotated[
        str | None,
        typer.Option("--environment", "-e", envvar="FLAGPROOF_ENVIRONMENT"),
    ] = None,
    invariants: Annotated[
        Path,
        typer.Option("--invariants", "-i", envvar="FLAGPROOF_INVARIANTS"),
    ] = Path("flagproof.yaml"),
    document: Annotated[
        Path | None,
        typer.Option("--document", "-d", envvar="FLAGPROOF_DOCUMENT"),
    ] = None,
    print_settings: Annotated[
        bool,
        typer.Option("--print-settings", help="Print Claude Code PreToolUse settings JSON."),
    ] = False,
    server_name: Annotated[
        str,
        typer.Option("--server-name", help="MCP server name used in PreToolUse matcher."),
    ] = "flagsmith",
) -> None:
    """Fail-closed Claude Code PreToolUse Interlock hook for Flagsmith MCP writes."""
    if print_settings:
        from flagproof.interlock.settings import render_claude_settings

        typer.echo(
            render_claude_settings(server_name=server_name, environment=environment or "demo"),
            nl=False,
        )
        raise typer.Exit(EXIT_OK)

    from flagproof.interlock.hook import main_interlock

    code = main_interlock(environment=environment, invariants_path=invariants, document=document)
    raise typer.Exit(code)


receipt_app = typer.Typer(help="Inspect stored Flagproof verification receipts.")
app.add_typer(receipt_app, name="receipt")


@receipt_app.command("show")
def receipt_show_cmd(
    receipt_id: Annotated[str, typer.Argument(help="Full receipt sha256 or prefix.")],
    receipts_dir: Annotated[
        Path,
        typer.Option("--dir", help="Directory holding receipt JSON files."),
    ] = Path(".flagproof/receipts"),
) -> None:
    """Print a stored hash-bound verification receipt as JSON."""
    from flagproof.receipt import load_receipt

    try:
        rec = load_receipt(receipt_id, receipts_dir=receipts_dir)
        typer.echo(json.dumps(rec.model_dump(mode="json", by_alias=True), indent=2))
        raise typer.Exit(EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("preflight")
def preflight_cmd(
    experiment: Annotated[
        Path,
        typer.Option("--experiment", help="Experiment spec YAML/JSON file."),
    ],
    document: Annotated[
        Path | None,
        typer.Option("--document", "-d", envvar="FLAGPROOF_DOCUMENT"),
    ] = None,
    invariants: Annotated[
        Path,
        typer.Option("--invariants", "-i", envvar="FLAGPROOF_INVARIANTS"),
    ] = Path("flagproof.yaml"),
    environment: Annotated[
        str | None,
        typer.Option("--environment", "-e", envvar="FLAGPROOF_ENVIRONMENT"),
    ] = None,
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: text or json."),
    ] = "text",
) -> None:
    """Run E1..E4 Experiment Pre-flight checks before launching an experiment."""
    from flagproof.checks.preflight import load_experiment_spec, preflight_experiment
    from flagproof.report.preflight_card import render_preflight_text

    try:
        cfg, _ = load_config(
            document=document,
            environment=environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(invariants, cfg, environment_override=environment)
        spec = load_experiment_spec(experiment)
        res = preflight_experiment(cfg, inv_file, spec, timeout_ms=SOLVER_TIMEOUT_MS)
        if output_format.lower() == "json":
            typer.echo(res.model_dump_json(by_alias=True, indent=2))
        else:
            typer.echo(render_preflight_text(res))

        if res.verdict == PreflightVerdict.CLEAN:
            raise typer.Exit(EXIT_OK)
        if res.verdict == PreflightVerdict.BLOCKED:
            raise typer.Exit(EXIT_VIOLATED)
        raise typer.Exit(EXIT_UNKNOWN)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("ramp")
def ramp_cmd(
    plan: Annotated[
        Path,
        typer.Option("--plan", help="Ramp plan YAML file (ramp-beta-pro.yaml)."),
    ],
    document: Annotated[
        Path | None,
        typer.Option("--document", "-d", envvar="FLAGPROOF_DOCUMENT"),
    ] = None,
    invariants: Annotated[
        Path,
        typer.Option("--invariants", "-i", envvar="FLAGPROOF_INVARIANTS"),
    ] = Path("flagproof.yaml"),
    environment: Annotated[
        str | None,
        typer.Option("--environment", "-e", envvar="FLAGPROOF_ENVIRONMENT"),
    ] = None,
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: text or json."),
    ] = "text",
) -> None:
    """Prove all split percentages along a rollout ramp in one symbolic solver query."""
    from flagproof.checks.ramp import check_ramp, load_ramp_plan
    from flagproof.report.preflight_card import render_ramp_text

    try:
        cfg, _ = load_config(
            document=document,
            environment=environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(invariants, cfg, environment_override=environment)
        ramp_plan = load_ramp_plan(plan)
        res = check_ramp(cfg, inv_file, ramp_plan, timeout_ms=SOLVER_TIMEOUT_MS)
        if output_format.lower() == "json":
            typer.echo(res.model_dump_json(by_alias=True, indent=2))
        else:
            typer.echo(render_ramp_text(res))

        if res.verdict == Verdict.PROVED:
            raise typer.Exit(EXIT_OK)
        if res.verdict == Verdict.VIOLATED:
            raise typer.Exit(EXIT_VIOLATED)
        raise typer.Exit(EXIT_UNKNOWN)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("atlas")
def atlas_cmd(
    document: Annotated[
        Path | None,
        typer.Option("--document", "-d", envvar="FLAGPROOF_DOCUMENT"),
    ] = None,
    invariants: Annotated[
        Path,
        typer.Option("--invariants", "-i", envvar="FLAGPROOF_INVARIANTS"),
    ] = Path("flagproof.yaml"),
    environment: Annotated[
        str | None,
        typer.Option("--environment", "-e", envvar="FLAGPROOF_ENVIRONMENT"),
    ] = None,
    features: Annotated[
        str | None,
        typer.Option("--features", help="Comma-separated feature subset."),
    ] = None,
    invariants_only: Annotated[
        bool,
        typer.Option("--invariants-only", help="Track only invariant/keep features."),
    ] = False,
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: text, json, or html."),
    ] = "text",
    out_file: Annotated[
        Path | None,
        typer.Option("--out-file", help="Optional destination path when writing HTML."),
    ] = None,
) -> None:
    """Compute the reachable-state Atlas with minimum segment overlap depth (FR-32)."""
    from flagproof.checks.atlas import build_atlas
    from flagproof.report.atlas_card import render_atlas_html, render_atlas_text

    try:
        cfg, _ = load_config(
            document=document,
            environment=environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(invariants, cfg, environment_override=environment)
        f_list = [x.strip() for x in features.split(",") if x.strip()] if features else None
        rep = build_atlas(
            cfg,
            inv_file,
            features=f_list,
            invariants_only=invariants_only,
            timeout_ms=SOLVER_TIMEOUT_MS,
        )
        fmt_l = output_format.lower()
        if fmt_l == "json":
            typer.echo(rep.model_dump_json(by_alias=True, indent=2))
        elif fmt_l == "html":
            html_txt = render_atlas_html(rep)
            dest = out_file or Path("out/atlas.html")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(html_txt, encoding="utf-8")
            typer.echo(f"Atlas HTML written to {dest}")
        else:
            typer.echo(render_atlas_text(rep))
        raise typer.Exit(EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("collide")
def collide_cmd(
    changes: Annotated[
        list[Path],
        typer.Argument(help="Two or more change JSON/YAML files to compose and check."),
    ],
    document: Annotated[
        Path | None,
        typer.Option("--document", "-d", envvar="FLAGPROOF_DOCUMENT"),
    ] = None,
    invariants: Annotated[
        Path,
        typer.Option("--invariants", "-i", envvar="FLAGPROOF_INVARIANTS"),
    ] = Path("flagproof.yaml"),
    environment: Annotated[
        str | None,
        typer.Option("--environment", "-e", envvar="FLAGPROOF_ENVIRONMENT"),
    ] = None,
    max_orders: Annotated[
        int,
        typer.Option("--max-orders", help="Maximum composition permutations to check."),
    ] = 24,
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: text or json."),
    ] = "text",
) -> None:
    """Compose multiple change files across merge orders and detect joint violations."""
    from flagproof.checks.collide import collide_changes, render_collide_text

    try:
        cfg, _ = load_config(
            document=document,
            environment=environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(invariants, cfg, environment_override=environment)
        loaded_changes = [load_change(p) for p in changes]
        res = collide_changes(
            cfg,
            inv_file,
            loaded_changes,
            max_orders=max_orders,
            timeout_ms=SOLVER_TIMEOUT_MS,
        )
        if output_format.lower() == "json":
            typer.echo(res.model_dump_json(by_alias=True, indent=2))
        else:
            typer.echo(render_collide_text(res))

        if res.verdict == CollisionVerdict.SAFE_TOGETHER:
            raise typer.Exit(EXIT_OK)
        if res.verdict == CollisionVerdict.ORDER_DEPENDENT:
            raise typer.Exit(EXIT_UNKNOWN)
        raise typer.Exit(EXIT_VIOLATED)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("ask")
def ask_cmd(
    question: Annotated[str, typer.Argument(help="Question about flag targeting rules or users.")],
    document: Annotated[
        Path | None,
        typer.Option("--document", "-d", envvar="FLAGPROOF_DOCUMENT"),
    ] = None,
    invariants: Annotated[
        Path,
        typer.Option("--invariants", "-i", envvar="FLAGPROOF_INVARIANTS"),
    ] = Path("flagproof.yaml"),
    environment: Annotated[
        str | None,
        typer.Option("--environment", "-e", envvar="FLAGPROOF_ENVIRONMENT"),
    ] = None,
    no_llm: Annotated[bool, typer.Option("--no-llm")] = False,
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: text or json."),
    ] = "text",
) -> None:
    """Answer a question over environment rules using the solver and Flagsmith engine (FR-31)."""
    from flagproof.ask.execute import execute_query
    from flagproof.ask.planner import plan_question
    from flagproof.ask.render import render_answer_text

    try:
        cfg, _ = load_config(
            document=document,
            environment=environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(invariants, cfg, environment_override=environment)
        q_ir = plan_question(question, cfg, inv_file, no_llm=no_llm)
        ans = execute_query(q_ir, cfg, inv_file, timeout_ms=SOLVER_TIMEOUT_MS)
        if output_format.lower() == "json":
            typer.echo(ans.model_dump_json(by_alias=True, indent=2))
        else:
            typer.echo(render_answer_text(ans))
        raise typer.Exit(EXIT_UNKNOWN if ans.verdict == Verdict.UNKNOWN else EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("why-not")
def why_not_cmd(
    feature: Annotated[str, typer.Option("--feature", help="Target feature name.")],
    state: Annotated[
        str, typer.Option("--state", help="Wanted state (enabled, disabled, variant).")
    ],
    traits: Annotated[str, typer.Option("--traits", help="User traits JSON object.")] = "{}",
    identifier: Annotated[
        str, typer.Option("--identifier", help="User identifier.")
    ] = "fp-whynot-000001",
    document: Annotated[
        Path | None,
        typer.Option("--document", "-d", envvar="FLAGPROOF_DOCUMENT"),
    ] = None,
    invariants: Annotated[
        Path,
        typer.Option("--invariants", "-i", envvar="FLAGPROOF_INVARIANTS"),
    ] = Path("flagproof.yaml"),
    environment: Annotated[
        str | None,
        typer.Option("--environment", "-e", envvar="FLAGPROOF_ENVIRONMENT"),
    ] = None,
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: text or json."),
    ] = "text",
) -> None:
    """Find minimal trait changes explaining why a user does not get a feature state."""
    from flagproof.ask.render import render_whynot_text
    from flagproof.checks.whynot import why_not

    try:
        try:
            traits_obj = json.loads(traits)
        except json.JSONDecodeError as exc:
            raise UsageError(f"Invalid --traits JSON: {exc}", path="traits") from exc
        if not isinstance(traits_obj, dict):
            raise UsageError("--traits must be a JSON object", path="traits")
        cfg, _ = load_config(
            document=document,
            environment=environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(invariants, cfg, environment_override=environment)
        res = why_not(
            cfg,
            traits_obj,
            identifier,
            feature,
            state,
            declared_traits=inv_file.traits,
            timeout_ms=SOLVER_TIMEOUT_MS,
        )
        if output_format.lower() == "json":
            typer.echo(res.model_dump_json(by_alias=True, indent=2))
        else:
            typer.echo(render_whynot_text(res))
        raise typer.Exit(EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("bisect")
def bisect_cmd(
    invariant: Annotated[str, typer.Option("--invariant", help="Invariant ID (e.g. I-002).")],
    snapshots: Annotated[
        Path,
        typer.Option("--snapshots", help="Directory containing chronologically named snapshots."),
    ] = Path(".flagproof/snapshots"),
    invariants: Annotated[
        Path,
        typer.Option("--invariants", "-i", envvar="FLAGPROOF_INVARIANTS"),
    ] = Path("flagproof.yaml"),
    environment: Annotated[
        str | None,
        typer.Option("--environment", "-e", envvar="FLAGPROOF_ENVIRONMENT"),
    ] = None,
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: text or json."),
    ] = "text",
) -> None:
    """Binary-search snapshot history to locate the first commit introducing a violation."""
    from flagproof.checks.culprit import bisect_snapshots
    from flagproof.watch.snapshots import load_ordered_snapshots

    try:
        snaps = load_ordered_snapshots(snapshots)
        if len(snaps) < 2:
            raise UsageError(f"Need at least 2 snapshots in {snapshots}", path="snapshots")
        inv_file = load_invariants(invariants, snaps[-1][1], environment_override=environment)
        res = bisect_snapshots(snaps, inv_file, invariant, timeout_ms=SOLVER_TIMEOUT_MS)
        if output_format.lower() == "json":
            typer.echo(res.model_dump_json(indent=2))
        else:
            typer.echo(
                f"flagproof bisect  {res.invariant_id}  checks={res.solver_checks}\n"
                f"  good={res.good_label} -> first_bad={res.first_bad_label}\n"
                f"  {res.culprit_summary}"
            )
        raise typer.Exit(EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("simplify")
def simplify_cmd(
    document: Annotated[
        Path | None,
        typer.Option("--document", "-d", envvar="FLAGPROOF_DOCUMENT"),
    ] = None,
    invariants: Annotated[
        Path,
        typer.Option("--invariants", "-i", envvar="FLAGPROOF_INVARIANTS"),
    ] = Path("flagproof.yaml"),
    environment: Annotated[
        str | None,
        typer.Option("--environment", "-e", envvar="FLAGPROOF_ENVIRONMENT"),
    ] = None,
    plan_out: Annotated[
        Path | None,
        typer.Option("--plan-out", help="Directory to write T0 fix plans for removable overrides."),
    ] = None,
    output_format: Annotated[
        str,
        typer.Option("--format", help="Output format: text or json."),
    ] = "text",
) -> None:
    """Detect overrides whose removal is provably a no-op (tier T0) and write fix plans."""
    from flagproof.checks.simplify import find_simplifications

    try:
        cfg, _ = load_config(
            document=document,
            environment=environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(invariants, cfg, environment_override=environment)
        rep = find_simplifications(
            cfg, inv_file, plan_out_dir=plan_out, timeout_ms=SOLVER_TIMEOUT_MS
        )
        if output_format.lower() == "json":
            typer.echo(rep.model_dump_json(by_alias=True, indent=2))
        else:
            lines = [
                f"flagproof simplify  env={rep.environment}  "
                f"tested={rep.overrides_tested}  removable={len(rep.removable)}"
            ]
            for item in rep.removable:
                p_note = f" -> {item.plan_path}" if item.plan_path else ""
                lines.append(
                    f"  [T0] remove {item.feature}/{item.segment} (prio {item.priority}){p_note}"
                )
            lines.append(
                f"  rules {rep.coverage.rules_supported}/{rep.coverage.rules_total} supported"
            )
            typer.echo("\n".join(lines))
        raise typer.Exit(EXIT_VIOLATED if rep.removable else EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


bundle_app = typer.Typer(
    help="Generate or verify self-contained proof bundles (SMT2, cvc5 recheck, SARIF, badge).",
    invoke_without_command=True,
)
app.add_typer(bundle_app, name="bundle")


@bundle_app.callback()
def bundle_default_cmd(
    ctx: typer.Context,
    document: Annotated[
        Path | None,
        typer.Option("--document", "-d", envvar="FLAGPROOF_DOCUMENT"),
    ] = None,
    invariants: Annotated[
        Path,
        typer.Option("--invariants", "-i", envvar="FLAGPROOF_INVARIANTS"),
    ] = Path("flagproof.yaml"),
    environment: Annotated[
        str | None,
        typer.Option("--environment", "-e", envvar="FLAGPROOF_ENVIRONMENT"),
    ] = None,
    out: Annotated[
        Path,
        typer.Option("--out", help="Output bundle directory."),
    ] = Path("out/bundle"),
) -> None:
    """Write a complete proof bundle (attestation, SMT2 queries, cvc5 recheck, SARIF, SVG badge)."""
    if ctx.invoked_subcommand is not None:
        return
    from flagproof.bundle.writer import write_bundle

    try:
        cfg, _ = load_config(
            document=document,
            environment=environment,
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        inv_file = load_invariants(invariants, cfg, environment_override=environment)
        att, doc, _ = write_bundle(
            cfg,
            inv_file,
            out_dir=out,
            invariants_path=invariants,
            timeout_ms=SOLVER_TIMEOUT_MS,
        )
        typer.echo(
            f"Bundle written to {out}  recheck={att.recheck_status}  verdicts={att.verdicts}"
        )
        if att.recheck_status == "mismatch":
            raise typer.Exit(EXIT_UNKNOWN)
        raise typer.Exit(exit_code_for(doc))
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@bundle_app.command("verify")
def bundle_verify_cmd(
    bundle_dir: Annotated[Path, typer.Argument(help="Bundle directory to hash-check and recheck.")],
) -> None:
    """Offline verify query hashes and re-run cvc5 against a saved proof bundle."""
    from flagproof.bundle.writer import verify_bundle

    try:
        res = verify_bundle(bundle_dir)
        typer.echo(
            f"Bundle verified ({res['queries_verified']} queries, cvc5={res['cvc5_checked']})"
        )
        raise typer.Exit(EXIT_OK)
    except FlagproofError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc
