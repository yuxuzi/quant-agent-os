"""Build a risk report: open the data, run the chosen sections, and write the files."""

from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path
from typing import Any

from quant_toolbox import audit
from quant_toolbox.data import Table, TableError, demo_book, load_cross_section, load_table
from quant_toolbox.quality import Kind, Subject, run_checks
from quant_toolbox.report import Document, TextBlock, render_html, render_markdown, to_dict

from . import __version__
from .firm.loaders import LOADERS
from .risk import RiskView, build_view
from .sections import available
from .settings import Settings

CONVENTIONS = [
    "Positions are weights of NAV, with shorts negative.",
    "Return-based risk applies today's weights to past asset returns. It is not the fund's record.",
    "A stress applies each scenario's return to today's weights, linearly.",
    "Every figure is computed from your files. The report contains no interpretation or advice.",
]


def open_view(
    settings: Settings,
    base: Path = Path(),
    *,
    positions: Path | None = None,
    as_of: dt.date | None = None,
) -> RiskView:
    """Load the settings' files into a `RiskView`, or the demo when they say so."""
    if positions is None and settings.positions == "demo":
        book, prices, groups = demo_book()
        return build_view(book, settings, prices=prices, groups=groups, as_of=as_of)
    prices_table = load_table(base / settings.prices, LOADERS) if settings.prices else None
    table = read_positions(positions or base / settings.positions, prices_table, as_of)
    groups_map = load_groups(base / settings.groups) if settings.groups else None
    view = build_view(table, settings, prices=prices_table, groups=groups_map, as_of=as_of)
    if prices_table is not None:
        view.notes.extend(quality_notes("prices", prices_table, "prices"))
    return view


def quality_notes(name: str, table: Table, kind: Kind) -> list[str]:
    """Quant Toolbox's quality findings on ``table``: each message once, ten shown and a count."""
    found = run_checks(Subject.from_table(name, table, kind))
    messages = list(dict.fromkeys(finding.message for finding in found.findings))
    notes = messages[:10]
    if len(messages) > 10:
        notes.append(f"{len(messages) - 10} more quality findings on {name} are not shown.")
    return notes


_DATE_CELL = re.compile(r"\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})\s*")


def read_positions(path: Path, prices: Table | None, as_of: dt.date | None) -> Table:
    """The positions file: a dated table, or one row per asset (asset, weight) held at one date.

    A file with no dates is the weights as of ``as_of``, else the prices' last date, since such a
    file does not say when its weights were set; with neither, it is refused, never dated today.
    """
    if not path.is_file() or _is_dated(path):
        return load_table(path, LOADERS)
    if as_of is None and prices is None:
        raise TableError(
            f"{path.name} has one row per asset and no dates, and there are no prices to date it "
            "by; pass --as-of with the date its weights were set."
        )
    day = as_of or prices.dates[-1]  # type: ignore[union-attr]  # checked above
    try:
        return load_cross_section(path, on=day)
    except TableError:
        return load_table(path, LOADERS)  # the usual refusal, which names the first column


def _is_dated(path: Path) -> bool:
    """Whether the first data row of ``path`` starts with a date, rather than an asset name."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = [row for row in csv.reader(handle) if any(cell.strip() for cell in row)]
    return len(rows) < 2 or _DATE_CELL.fullmatch(rows[1][0]) is not None


def load_groups(path: Path) -> dict[str, str]:
    """Read a CSV with the columns ``asset`` and ``group``."""
    if not path.is_file():
        raise TableError(f"No groups file at {path}.")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or {"asset", "group"} - set(reader.fieldnames):
            raise TableError(f"{path} needs the columns asset and group.")
        return {row["asset"].strip(): row["group"].strip() for row in reader}


def build_document(view: RiskView) -> Document:
    """Run the settings' sections into a document."""
    sections = available()
    chosen = view.settings.sections
    unknown = [name for name in chosen if name not in sections]
    if unknown:
        raise TableError(
            f"config.toml names unknown sections {', '.join(unknown)}; "
            f"available: {', '.join(sorted(sections))}."
        )
    blocks = [block for name in chosen for block in sections[name](view)]
    if view.notes and "notes" not in chosen:
        blocks.append(TextBlock("Data notes", view.notes))
    blocks.append(TextBlock("Conventions", CONVENTIONS))
    firm = f"{view.settings.firm_name}: " if view.settings.firm_name else ""
    return Document(
        title=f"{firm}Risk monitor",
        subtitle=f"As of {view.as_of}. Computed figures only.",
        blocks=blocks,
    )


def fingerprint(table: Table) -> str:
    """The provenance form of a table's fingerprint."""
    return f"sha256:{table.fingerprint()}"


def write_report(document: Document, view: RiskView, root: Path, *, source: str) -> Path:
    """Write a new run folder with the HTML, Markdown, and JSON forms; return the folder."""
    created = dt.datetime.now(dt.UTC)
    folder = audit.new_run_folder(root, audit.run_name("risk", created))
    charts = view.settings.charts
    (folder / "report.html").write_text(render_html(document, charts=charts), "utf-8")
    (folder / "report.md").write_text(render_markdown(document), "utf-8")
    results: dict[str, Any] = {
        **to_dict(document),
        "provenance": audit.provenance(
            version=__version__,
            where=Path(__file__),
            fingerprints={"positions_fingerprint": view.history.fingerprint()},
            now=created,
            source=source,
            as_of=view.as_of.isoformat(),
        ),
    }
    audit.write_json(folder / "results.json", results)
    return folder
