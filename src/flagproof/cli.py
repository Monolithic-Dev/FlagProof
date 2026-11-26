"""Flagproof CLI entry point."""

import typer

from flagproof import __version__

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
        raise typer.Exit(0)
