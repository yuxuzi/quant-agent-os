"""Build the dashboard: open the files, run the chosen panels, and write one page.

`serve` rebuilds the page when a file it reads changes, and serves it on 127.0.0.1 only.
"""

from __future__ import annotations

import datetime as dt
import functools
import http.server
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from quant_toolbox import audit
from quant_toolbox.data import (
    Table,
    TableError,
    demo_returns,
    infer_frequency,
    load_csv,
    load_table,
)
from quant_toolbox.quality import Kind, Subject, run_checks
from quant_toolbox.report import Document, TextBlock, render_html, to_dict

from . import __version__
from .firm.loaders import LOADERS
from .settings import Settings, load_settings

CONVENTIONS = [
    "Returns are simple returns per period, as given; a missing return is a gap, not a zero.",
    "Growth compounds from 1. Drawdown is from the running peak of that growth.",
    "Exposures are the sum of weights (net) and of their sizes (gross), as fractions of NAV.",
    "Every figure is computed from your files. The page contains no interpretation or advice.",
]


@dataclass(frozen=True)
class View:
    """The data every panel reads: the books, an optional benchmark, positions, and the as-of."""

    books: Table
    settings: Settings
    as_of: dt.date
    periods_per_year: int
    benchmark: np.ndarray[Any, np.dtype[np.float64]] | None = None
    positions: Table | None = None
    notes: list[str] = field(default_factory=list)

    def book(self, name: str) -> tuple[list[dt.date], np.ndarray[Any, np.dtype[np.float64]]]:
        """One book's dates and returns, from its first to its last reported return."""
        values = self.books.column(name)
        present = np.flatnonzero(np.isfinite(values))
        if present.size == 0:
            return [], values[:0]
        first, last = int(present[0]), int(present[-1]) + 1
        return self.books.dates[first:last], values[first:last]


def open_view(settings: Settings, base: Path = Path(), *, as_of: dt.date | None = None) -> View:
    """Load the settings' files into a `View`, or the demo when they say so."""
    notes: list[str] = []
    if settings.returns == "demo":
        table = demo_returns(500)
        benchmark_name = settings.benchmark or "Index"
        as_of = as_of or table.dates[-1]
    else:
        table = read_returns(base / settings.returns, settings)
        finite = table.values[np.isfinite(table.values)]
        if finite.size and float(finite.min()) < -1.0:
            raise TableError(
                f"{settings.returns} has a return below -100%; if the returns are in percent "
                "(1.5 for 1.5%), divide them by 100 first."
            )
        levels = levels_column(table)
        if levels is not None:
            raise TableError(
                f"{settings.returns}: column '{levels}': these look like levels (NAV 100, 101.3, "
                "...), not returns; convert with pct_change."
            )
        benchmark_name = settings.benchmark
        as_of = as_of or dt.date.today()
    table = table.until(as_of)
    benchmark = table.column(benchmark_name) if benchmark_name else None
    names = [name for name in table.columns if name != benchmark_name]
    if not names:
        raise TableError("The returns file has no books besides the benchmark.")
    books = table.select(names)
    periods = settings.periods_per_year or infer_frequency(books.dates).periods_per_year
    positions = None
    if settings.positions:
        positions = load_table(base / settings.positions, LOADERS).until(as_of)
    if settings.periods_per_year == 0:
        notes.append(f"{periods} periods a year, read from the dates.")
    notes += unit_note(books)
    notes += quality_notes("returns", books, "returns")
    return View(books, settings, as_of, periods, benchmark, positions, notes)


def read_returns(path: Path, settings: Settings) -> Table:
    """The returns file: a firm's loader for its suffix, or a CSV read with ``date_format``."""
    if settings.date_format and path.suffix.lower() not in LOADERS:
        if path.suffix.lower() != ".csv":
            raise TableError(
                f"{path.name}: date_format reads the dates of a CSV file; use a CSV returns file, "
                "or remove date_format from config.toml."
            )
        if not path.is_file():
            raise TableError(f"No file at {path}.")
        return load_csv(path, date_format=settings.date_format)
    return load_table(path, LOADERS)


def levels_column(table: Table) -> str | None:
    """Return the first column that reads as levels (a NAV or a price), not returns, or None.

    Levels sit well above zero and rise smoothly: a median above 0.5 with first-order
    autocorrelation above 0.9. Such a file is refused before any panel is drawn from it.
    """
    for name in table.columns:
        values = np.asarray(table.column(name), dtype=np.float64)
        finite = values[np.isfinite(values)]
        if finite.size < 3 or float(np.median(finite)) <= 0.5:
            continue
        centred = finite - finite.mean()
        spread = float(np.dot(centred, centred))
        if spread > 0 and float(np.dot(centred[:-1], centred[1:])) / spread > 0.9:
            return name
    return None


def unit_note(table: Table) -> list[str]:
    """A data note when a file read as fractions has percent-sized values.

    A return of more than 10% in a typical period is implausible as a fraction, so such a file is
    likely percent points, which would make every figure 100 times too large. The note says which
    reading was used; the dashboard has no unit setting, so the reading is always fractions.
    """
    finite = table.values[np.isfinite(table.values)]
    if finite.size == 0:
        return []
    typical = float(np.median(np.abs(finite)))
    if typical <= 0.1:
        return []
    return [
        f"The typical size is {typical:.2f} a period, so the unit is ambiguous: read as fractions "
        "(1 = 100%). If they are percent points (1.5 = 1.5%), divide them by 100 first."
    ]


def quality_notes(name: str, table: Table, kind: Kind) -> list[str]:
    """Quant Toolbox's quality findings on ``table``: each message once, ten shown and a count."""
    found = run_checks(Subject.from_table(name, table, kind))
    messages = list(dict.fromkeys(finding.message for finding in found.findings))
    notes = messages[:10]
    if len(messages) > 10:
        notes.append(f"{len(messages) - 10} more quality findings on {name} are not shown.")
    return notes


def build_document(view: View, panels: dict[str, Callable[[View], list[Any]]]) -> Document:
    """Run the settings' panels into a document."""
    chosen = view.settings.panels
    unknown = [name for name in chosen if name not in panels]
    if unknown:
        raise TableError(
            f"config.toml names unknown panels {', '.join(unknown)}; "
            f"available: {', '.join(sorted(panels))}."
        )
    blocks = [block for name in chosen for block in panels[name](view)]
    if view.notes:
        blocks.append(TextBlock("Data notes", view.notes))
    blocks.append(TextBlock("Conventions", CONVENTIONS))
    return Document(
        title=view.settings.title,
        subtitle=f"As of {view.as_of}. Computed figures only.",
        blocks=blocks,
    )


def write_dashboard(
    document: Document, view: View, out: Path, *, source: str, refresh: int = 0
) -> Path:
    """Write ``index.html`` and ``results.json`` into ``out``, replacing the last ones."""
    out.mkdir(parents=True, exist_ok=True)
    page = render_html(document, charts=view.settings.charts)
    if refresh:
        page = page.replace("<head>", f'<head><meta http-equiv="refresh" content="{refresh}">', 1)
    created = dt.datetime.now(dt.UTC)
    results: dict[str, Any] = {
        **to_dict(document),
        "provenance": audit.provenance(
            version=__version__,
            where=Path(__file__),
            fingerprints={"returns_fingerprint": view.books.fingerprint()},
            now=created,
            source=source,
            as_of=view.as_of.isoformat(),
        ),
    }
    # Write beside, then replace, so a page open in a browser never reads half a file.
    staged = out / "index.html.part"
    staged.write_text(page, "utf-8")
    staged.replace(out / "index.html")
    audit.write_json(out / "results.json", results)
    return out / "index.html"


def build(config: Path, out: Path, *, as_of: dt.date | None = None, refresh: int = 0) -> Path:
    """Read ``config``, build the page, and write it into ``out``."""
    from .panels import available

    settings = load_settings(config)
    view = open_view(settings, config.resolve().parent, as_of=as_of)
    return write_dashboard(
        build_document(view, available()), view, out, source=settings.returns, refresh=refresh
    )


def inputs(config: Path) -> list[Path]:
    """The files a rebuild depends on: the settings and the files they name."""
    settings = load_settings(config)
    base = config.resolve().parent
    named = [settings.returns, settings.positions]
    return [config, *(base / name for name in named if name and name != "demo")]


def stamp(paths: list[Path]) -> tuple[float | None, ...]:
    """Each file's modification time, or None when it is missing."""
    return tuple(path.stat().st_mtime if path.is_file() else None for path in paths)


def rebuild_if_changed(
    config: Path, out: Path, last: tuple[float | None, ...] | None, *, refresh: int = 0
) -> tuple[tuple[float | None, ...], str]:
    """Rebuild when an input changed since ``last``; return the new stamp and what happened.

    A failed rebuild keeps the last good page, so a half-written file never blanks the screen.
    """
    try:
        current = stamp(inputs(config))
    except ValueError as error:
        return last or (), f"Kept the last page: {error}"
    if current == last:
        return current, ""
    try:
        page = build(config, out, refresh=refresh)
    except (ValueError, OSError) as error:
        return last or (), f"Kept the last page: {error}"
    return current, f"Rebuilt {page}"


def serve(
    config: Path,
    out: Path,
    port: int,
    *,
    every: float = 5.0,
    report: Callable[[str], None] = print,
) -> None:
    """Rebuild the page when its files change and serve ``out`` on 127.0.0.1 until stopped."""
    refresh = load_settings(config).refresh_seconds
    stop = threading.Event()

    def watch() -> None:
        last: tuple[float | None, ...] | None = None
        while not stop.is_set():
            last, message = rebuild_if_changed(config, out, last, refresh=refresh)
            if message:
                report(message)
            stop.wait(every)

    out.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    report(f"Serving http://127.0.0.1:{server.server_address[1]}/ (Ctrl-C stops)")
    try:
        server.serve_forever()
    finally:
        stop.set()
        server.server_close()
