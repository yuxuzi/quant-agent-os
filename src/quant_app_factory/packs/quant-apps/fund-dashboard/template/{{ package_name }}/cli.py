"""One page for the books a team watches. Settings come from config.toml."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Annotated

import typer

from . import dashboard
from .panels import available, describe, flags
from .settings import load_settings

app = typer.Typer(help=__doc__, no_args_is_help=True)
ConfigOption = Annotated[Path, typer.Option(help="The settings file.")]
OutOption = Annotated[Path, typer.Option(help="Where the page goes.")]
AsOfOption = Annotated[
    dt.datetime | None,
    typer.Option(formats=["%Y-%m-%d"], help="Use returns up to this date. Default: today."),
]


def _fail(error: Exception | str) -> typer.Exit:
    typer.secho(str(error), fg=typer.colors.RED, err=True)
    return typer.Exit(code=1)


@app.command()
def build(
    as_of: AsOfOption = None,
    out: OutOption = Path("dashboard"),
    config: ConfigOption = Path("config.toml"),
) -> None:
    """Write the page, index.html, and its figures, results.json, replacing the last ones."""
    try:
        page = dashboard.build(config, out, as_of=as_of.date() if as_of else None)
    except ValueError as error:
        raise _fail(error) from error
    typer.echo(f"Wrote {page}")


@app.command()
def serve(
    port: Annotated[int, typer.Option(help="The port on 127.0.0.1; 0 picks a free one.")] = 8050,
    every: Annotated[float, typer.Option(help="Seconds between checks for changed files.")] = 5.0,
    out: OutOption = Path("dashboard"),
    config: ConfigOption = Path("config.toml"),
) -> None:
    """Rebuild the page whenever its files change, and serve it on this machine only."""
    try:
        load_settings(config)
        dashboard.serve(config, out, port, every=every, report=typer.echo)
    except ValueError as error:
        raise _fail(error) from error
    except KeyboardInterrupt:
        typer.echo("Stopped.")


@app.command()
def check(
    as_of: AsOfOption = None,
    config: ConfigOption = Path("config.toml"),
) -> None:
    """Print each book's flags. Exits 1 when any book is flagged, so a scheduler can alert."""
    try:
        settings = load_settings(config)
        view = dashboard.open_view(
            settings, config.resolve().parent, as_of=as_of.date() if as_of else None
        )
    except ValueError as error:
        raise _fail(error) from error
    rows = flags(view)
    for row in rows:
        detail = f": {'; '.join(row.reasons)}" if row.reasons else ""
        typer.echo(f"{'FLAG' if row.reasons else 'ok'}: {row.book}{detail}")
    flagged = sum(bool(row.reasons) for row in rows)
    typer.echo(f"{flagged} of {len(rows)} books flagged, as of {view.as_of}.")
    if flagged:
        raise typer.Exit(code=1)


@app.command()
def panels() -> None:
    """List the panels you can name in config.toml, including your firm's own."""
    for name, panel in sorted(available().items()):
        typer.echo(f"{name}: {describe(panel)}")


if __name__ == "__main__":
    app()
