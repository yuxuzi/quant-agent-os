"""Data steward at Ulceby Credit: clean a messy vendor CSV and keep every version.

Quirks: N/A, '-' and blank cells mean missing; '1,234.5' thousands; '3.2%' strings; a date
repeated with a corrected value; an exact repeated row; rows out of date order. Every name and
number is generated.
"""

from __future__ import annotations

import csv
import hashlib
import io
from pathlib import Path

import numpy as np
from _harness import Outcome

from quant_toolbox import cleaning
from quant_toolbox.cleaning import Fix

ROWS = 24
MISSING_BY_HAND = {"", "n/a", "-"}


def _vendor_csv(rng: np.random.Generator) -> str:
    """A vendor file: unsorted, one repeated date with a correction, one exact repeat."""
    days = [f"2024-{m:02d}-{d:02d}" for m in range(1, 13) for d in (5, 19)][:ROWS]
    nav = np.round(rng.uniform(1000.0, 1500.0, ROWS), 2)
    rows: list[list[str]] = []
    for i, day in enumerate(days):
        value = f"{nav[i]:,.2f}" if nav[i] >= 1234.5 else f"{nav[i]:.2f}"
        yld = f"{rng.uniform(1.0, 5.0):.1f}%"
        rows.append([day, value, yld, str(int(rng.integers(10, 99)))])
    rows[3][1] = "N/A"  # missing nav
    rows[7][2] = "-"  # missing yield
    rows[11][2] = ""  # blank yield
    rows[15][3] = ""  # blank units
    corrected = [days[5], f"{rng.uniform(1000, 1500):.2f}", "2.5%", "42"]
    rows.append(corrected)  # the same date again: the correction, the later row
    rows.append(list(rows[0]))  # an exact repeat of the first row
    order = rng.permutation(len(rows))
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["date", "nav", "yield", "units"])
    writer.writerows(rows[i] for i in order)
    return buffer.getvalue()


def _missing(cells: list[str]) -> int:
    return sum(cell.strip().lower() in MISSING_BY_HAND for cell in cells)


def run(out: Path) -> Outcome:
    """Profile, plan, fix, and version a vendor file; refuse an unknown fix step."""
    rng = np.random.default_rng(21)
    o = Outcome()
    source = out / "vendor.csv"
    text = _vendor_csv(rng)
    source.write_text(text, encoding="utf-8")
    original_sha = hashlib.sha256(source.read_bytes()).hexdigest()

    raw = cleaning.load(source)
    o.true("load keeps every row", len(raw.rows) == ROWS + 2, f"{len(raw.rows)} rows")
    o.true("load keeps cells as text", all(isinstance(c, str) for r in raw.rows for c in r))

    found = cleaning.check(raw)
    for name in ("nav", "yield", "units"):
        want = _missing(raw.column(name))
        got = next(p.missing for p in found.columns if p.name == name)
        o.close(f"missing count {name}", got, want)
    o.true("check names the date repeat", any("repeat" in i.message.lower() for i in found.issues))

    plan = cleaning.enable(found.plan, "normalize", "nav", kind="number")
    plan = cleaning.enable(plan, "normalize", "yield", kind="number", percent="points")
    plan = cleaning.enable(plan, "normalize", "units", kind="number")
    plan = cleaning.enable(plan, "sort")
    plan = cleaning.enable(plan, "drop_duplicates")
    plan = cleaning.enable(plan, "keep_last", "date")
    fixed, changes = cleaning.fix(raw, plan)

    o.true(
        "MISSING_TOKENS covers the planted spellings",
        {"n/a", "-", ""} <= set(cleaning.MISSING_TOKENS),
        str(sorted(cleaning.MISSING_TOKENS)),
    )
    plan_path = found.save_plan(out / "plan.json")
    o.true("load_plan reads back the saved plan", cleaning.load_plan(plan_path) == found.plan)

    dates = fixed.column("date")
    o.close("rows after keep_last", len(fixed.rows), len(set(dates)))
    o.true("dates now sorted", dates == sorted(dates), str(dates[:3]))
    o.true("exact repeat dropped", sum(c.op == "drop_duplicates" for c in changes) == 1)
    o.true("earlier date row dropped", sum(c.op == "keep_last" for c in changes) == 1)
    corrected_line = next(c for c in changes if c.op == "keep_last")
    o.true("keep_last names a line", corrected_line.line >= 2, f"line {corrected_line.line}")
    o.true("raw table untouched", raw.rows != fixed.rows and len(raw.rows) == ROWS + 2)

    frame = cleaning.to_frame(fixed, found.kinds)
    o.true("to_frame gives a DataFrame", hasattr(frame, "dtypes"))
    o.true(
        "nav column is float", str(frame["nav"].dtype).startswith("float"), str(frame["nav"].dtype)
    )

    versions = cleaning.Versions(out / "versions" / "vendor")
    versions.start(source)
    kept = out / "versions" / "vendor" / "original.csv"
    o.true(
        "original kept byte for byte", hashlib.sha256(kept.read_bytes()).hexdigest() == original_sha
    )
    o.true("original is read-only", not (kept.stat().st_mode & 0o200))
    versions.commit(plan, note="formats and repeats")
    o.true("version 1 written", (out / "versions" / "vendor" / "v1.csv").is_file())
    o.true(
        "source still unchanged", hashlib.sha256(source.read_bytes()).hexdigest() == original_sha
    )
    o.true("history lists two versions", len(versions.history()) == 2)
    o.true(
        "version 1 has the changes",
        versions.history()[-1].changes == len(changes),
        f"{versions.history()[-1].changes} vs {len(changes)}",
    )

    bad = Fix("explode", "nav")
    o.refuses(
        "unknown fix step",
        lambda: cleaning.fix(raw, [bad]),
        (cleaning.CleaningError,),
        mentions="Unknown step",
    )
    ragged = out / "ragged.csv"
    ragged.write_text("date,nav,units\n2024-01-05,1,234.50,10\n2024-01-19,1100.00,11\n", "utf-8")
    ragged_found = cleaning.check(cleaning.load(ragged))
    o.true(
        "unquoted thousands flagged as ragged",
        any(i.code == "ragged_rows" for i in ragged_found.issues),
    )
    return o
