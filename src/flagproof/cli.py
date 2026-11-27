"""Flagproof CLI entry point."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from flagproof import __version__
from flagproof.constants import EXIT_OK, EXIT_VIOLATED
from flagproof.engine.parity import DEFAULT_ENGINE_TEST_DATA, run_parity
from flagproof.errors import FlagproofError

app = typer.Typer(
    name="flagproof",
    help="Don't sample your flags. Prove them.",
    no_args_is_help=True,
)


@app.callback(invoke_without_command=True)
def main(
    version: bool = typer.Option(False, "--version", help="Print version and exit."),
) -> None:
    """Flagproof CLI root callback."""
    if version:
        typer.echo(f"flagproof {__version__}")
        raise typer.Exit(EXIT_OK)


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
