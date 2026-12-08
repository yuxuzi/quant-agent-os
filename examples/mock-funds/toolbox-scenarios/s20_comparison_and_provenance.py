"""Allocator at Thurlstone Family Office: compare three managers in one document, with provenance.

Quirks: the three managers report at different frequencies (daily, weekly, monthly), so their
data fingerprints differ too. Every name and number is generated.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import numpy as np
from _harness import Outcome

from quant_toolbox import performance
from quant_toolbox.audit import (
    code_version,
    latest_run,
    new_run_folder,
    provenance,
    run_name,
    write_json,
)
from quant_toolbox.report import TableBlock, comparison_document, comparison_markdown, run_document

VERSION = "1.0.4"
NOW = dt.datetime(2026, 12, 1, 9, 0, 0, tzinfo=dt.UTC)


def _result(
    out: Path, title: str, dates: list[dt.date], returns: np.ndarray, ppy: int, seed: str
) -> dict[str, Any]:
    """A run's results document, as a firm's tool would save it, with its provenance."""
    fingerprint = hashlib.sha256(returns.tobytes() + seed.encode()).hexdigest()
    return {
        "kind": "manager",
        "title": title,
        "period": [dates[0].isoformat(), dates[-1].isoformat()],
        "bars": len(dates),
        "assets": 1,
        "parameters": {"periods per year": ppy, "fee bps": 25},
        "metrics": {
            "sharpe_ratio": performance.sharpe_ratio(returns, ppy),
            "annualized_return": performance.annualized_return(returns, ppy),
            "max_drawdown": performance.max_drawdown(returns),
        },
        "series": {"dates": [d.isoformat() for d in dates], "net_returns": returns.tolist()},
        "conventions": {"returns": "net of fees", "risk free": "0"},
        "limitations": ["Manager-reported figures; not audited."],
        "provenance": provenance(
            version=VERSION, where=out, fingerprints={"data_fingerprint": fingerprint}, now=NOW
        ),
    }


def _sharpe_numpy(returns: np.ndarray, ppy: int) -> float:
    """Annualised Sharpe with a zero risk-free rate, in numpy alone."""
    return float(np.mean(returns) / np.std(returns, ddof=1) * np.sqrt(ppy))


def _row(table: TableBlock, word: str) -> list[object]:
    """The first row whose label contains ``word``."""
    for row in table.rows:
        if word in str(row[0]).lower():
            return list(row)
    raise LookupError(f"no row with {word!r} in {table.title!r}")


def _num(cell: object) -> float:
    """A table cell that must hold a number."""
    if not isinstance(cell, int | float):
        raise TypeError(f"expected a number in the table, got {cell!r}")
    return float(cell)


def _table(document: Any, title: str) -> TableBlock:
    """The table block with that title."""
    for block in document.blocks:
        if isinstance(block, TableBlock) and block.title == title:
            return block
    raise LookupError(f"no table titled {title!r}")


def run(out: Path) -> Outcome:
    """Three managers compared, a run document, provenance, and the run folders."""
    rng = np.random.default_rng(20)
    o = Outcome()
    start = dt.date(2024, 1, 2)
    daily_dates = [start + dt.timedelta(days=i) for i in range(504)]
    daily = rng.normal(0.0004, 0.008, 504)
    weekly_dates = [start + dt.timedelta(weeks=i) for i in range(104)]
    weekly = rng.normal(0.0080, 0.02, 104)
    monthly_dates = [dt.date(2024 + m // 12, m % 12 + 1, 28) for m in range(24)]
    monthly = rng.normal(0.007, 0.03, 24)

    alpha = _result(out, "Alpha daily", daily_dates, daily, 252, "a")
    beta = _result(out, "Beta weekly", weekly_dates, weekly, 52, "b")
    gamma = _result(out, "Gamma monthly", monthly_dates, monthly, 12, "c")
    runs = [("Alpha", alpha), ("Beta", beta), ("Gamma", gamma)]

    doc = comparison_document(runs)
    computed = _table(doc, "Computed results")
    sharpe_cells = _row(computed, "sharpe")
    for position, (ppy, returns) in enumerate([(252, daily), (52, weekly), (12, monthly)], 1):
        want = _sharpe_numpy(returns, ppy)
        o.true(
            f"{runs[position - 1][0]} Sharpe in the table",
            sharpe_cells[position] == f"{want:.2f}",
            f"table {sharpe_cells[position]!r}, numpy {want:.4f}",
        )
    runs_table = _table(doc, "Runs")
    o.true("different data is noted", "different data" in (runs_table.note or ""), runs_table.note)
    labels = [str(row[0]) for row in runs_table.rows]
    if not any("frequen" in label.lower() or "per year" in label.lower() for label in labels):
        o.finding(
            "comparison_document's Runs table has no frequency row (rows: "
            f"{', '.join(labels)}); the results schema has no frequency field, so a daily and a "
            "monthly Sharpe show only what each run put in its parameters"
        )
    markdown = comparison_markdown(runs)
    o.true("markdown names every manager", all(name in markdown for name, _ in runs))

    years = _table(run_document(alpha), "Calendar years")
    year_2025 = next(row for row in years.rows if str(row[0]) == "2025")[1]
    in_2025 = np.array([r for d, r in zip(daily_dates, daily, strict=True) if d.year == 2025])
    o.close("2025 calendar return", _num(year_2025), float(np.prod(1 + in_2025) - 1))

    # No refusal is documented for one run, so the check records what comes back.
    one = comparison_document([("Only", alpha)])
    o.true("one run: no refusal documented, a one-column document comes back", len(one.blocks) > 0)
    o.finding(
        f"comparison_document([one run]) returns a document titled {one.title!r} with no refusal "
        "(the docstring documents none)"
    )

    root = out / "runs"
    shutil.rmtree(root, ignore_errors=True)  # a rerun starts from no run folders
    first = new_run_folder(root, run_name("alpha-backtest", now=NOW))
    second = new_run_folder(root, run_name("alpha-backtest", now=NOW))
    o.true("same-second run gets a -2 folder", second.name.endswith("-2"), second.name)
    write_json(first / "results.json", alpha)
    o.files.append(first / "results.json")
    saved = json.loads((first / "results.json").read_text(encoding="utf-8"))
    o.true(
        "results round-trip as JSON",
        saved["metrics"]["sharpe_ratio"] == alpha["metrics"]["sharpe_ratio"],
    )
    write_json(first / "nan.json", {"x": float("nan")})
    o.true(
        "NaN is written as null", '"x": null' in (first / "nan.json").read_text(encoding="utf-8")
    )

    later = root / "20261202T090000Z-beta-run"
    later.mkdir(parents=True)
    write_json(later / "results.json", beta)
    o.true("latest run is the newest by name", latest_run(root) == later, str(latest_run(root)))
    o.refuses(
        "no runs under the root",
        lambda: latest_run(out / "empty"),
        (ValueError,),
        mentions="No runs",
    )

    code = code_version(VERSION, out)
    o.true("code version names the package", code["package"] == VERSION, str(code))
    # A run that names its input 'returns' gets no data fingerprint in the comparison.
    stray = _result(out, "Stray", daily_dates[:5], daily[:5], 252, "d")
    stray["provenance"] = provenance(
        version=VERSION, where=out, fingerprints={"returns": "ee"}, now=NOW
    )
    stray_doc = comparison_document([("Stray", stray), ("Alpha", alpha)])
    data_row = _row(_table(stray_doc, "Runs"), "data")
    o.true("a non-standard fingerprint key shows as '?'", data_row[1] == "?", str(data_row))
    o.finding(
        "audit.provenance takes free-form fingerprint names, but comparison_document reads only "
        f"'data_fingerprint': with 'returns' the Runs table shows Data {data_row[1]!r} and no note "
        "that the runs used different data"
    )
    stamp = provenance(version=VERSION, where=out, fingerprints={"returns": "ab"}, now=NOW)
    o.true(
        "fingerprints are sha256-prefixed",
        stamp["returns"] == "sha256:ab",
        str(stamp.get("returns")),
    )
    o.true("provenance records the time", stamp["created"].startswith("2026-12-01T09:00:00"))
    return o
