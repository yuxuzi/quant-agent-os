# %% [markdown]
# # Chapter 8: data quality on pandas, in a notebook
#
# Explore a DataFrame, check it, and fix it, with every change listed. Run it as a script from the
# repository root (see docs/tutorials/toolbox/README.md), or open it in VS Code or Jupyter, where
# each `# %%` cell runs on its own and the results display as tables:
#
#     uv run python examples/toolbox-tutorial/8_quality_frame.py
#
# It takes no folder argument. Its only output is the saved rules in toolbox-tutorial-out/quality
# (section 9), written from the repository root. It needs the `pandas` extra, which the tutorial's
# setup installs.

# %%
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from quant_toolbox.quality import QualityError
from quant_toolbox.quality import frame as qf

DATA = Path(__file__).resolve().parents[1] / "analytics-tutorials" / "data"


def show(table: pd.DataFrame) -> None:
    """Print a table whole, as a notebook would display it, with text columns left-aligned."""
    widths = {
        name: max(len(str(value)) for value in table[name])
        for name in table.columns
        if pd.api.types.is_string_dtype(table[name]) and len(table)
    }
    formatters = {
        name: (lambda value, w=width: f"{value!s:<{w}}") for name, width in widths.items()
    }
    print(table.to_string(formatters=formatters, justify="left"))


# %%
# 1. A year of three sleeves' daily returns, with five problems planted in a copy.
# A file with title lines above its header, or a footer below its data, is read with
# pd.read_csv(path, skiprows=N, skipfooter=M, engine="python"): qf reads the frame it is given.
book = pd.read_csv(DATA / "book_assets.csv", index_col="date", parse_dates=True)
sleeves = book.loc["2024", ["us_large", "treasuries", "gold"]].copy()
sleeves.iloc[40, 0] *= 100  # one day keyed in percent
sleeves.iloc[100:106, 2] = 0.0  # a frozen price: six zero returns
sleeves.iloc[150, 1] = np.nan  # a hole
sleeves = pd.concat([sleeves, sleeves.iloc[[200]]]).sort_index()  # a date sent twice
order = [*range(60), 61, 60, *range(62, len(sleeves))]
sleeves = sleeves.iloc[order]  # two rows out of order
sleeves.attrs["name"] = "sleeves"


# %%
# 2. Look: explore judges nothing and changes nothing.
profile = qf.explore(sleeves, name="sleeves")
print(profile.headline())
show(profile.summary[["values", "missing", "first", "last", "mean", "min", "max"]])


# %%
# 3. Check: every built-in check, one findings table, and a mask of the flagged cells.
report = qf.check(sleeves, periods_per_year=252)
print(f"\n{len(report.findings)} findings from {len(report.report.checked)} checks")
show(report.findings[["check", "severity", "column", "count", "message"]])
print(f"flagged cells: {int(report.mask.to_numpy().sum())}")
# In a notebook, report.style(sleeves) shows the table with the flagged cells coloured.


# %%
# 4. Your own idea of a problem is a function that returns a boolean frame.
def big_moves(frame: pd.DataFrame) -> pd.DataFrame:
    """True where a sleeve moves more than 20% in a day, which none of them should."""
    return frame.abs() > 0.2


show(qf.check(sleeves, big_moves).findings[["check", "column", "dates", "message"]])


# %%
# 5. Fix the structure: a new frame, every change listed, the original untouched.
tidy = qf.fix(sleeves, "sort_dates", "drop_repeated_rows")
print(f"\n{tidy.applied}: {tidy.moved} rows moved, {tidy.dropped} dropped")
show(tidy.changes)
print(f"original still has {len(sleeves)} rows; the fixed frame has {len(tidy.frame)}")


# %%
# 6. A fix that changes what a number means runs only when you allow it.
typo = qf.check(tidy.frame, "outliers")
units = qf.fix(tidy.frame, "percent_to_decimal", on=typo, allow=("semantic",))
show(units.changes)


# %%
# 7. A fix that loses information is refused until you allow it.
hole = qf.check(units.frame, "missing_values")
try:
    qf.fix(units.frame, "ffill", on=hole)
except QualityError as refused:
    print(f"\nrefused: {refused}")


# %%
# 8. Check again: what is left is for a person.
after = qf.check(units.frame, periods_per_year=252)
print(f"\nafter: {len(after.findings)} findings")
show(after.findings[["check", "column", "message"]])
print(f"fix classes: {qf.FIXES}")


# %%
# 8b. Two fixes that need the report. join_ids joins an asset's two ids (a ticker change), and
# adjust_split sets a split bar to its split-adjusted return. Both are semantic: allow them.
index = pd.bdate_range("2024-01-01", periods=60)
renamed = pd.DataFrame(
    np.random.default_rng(5).normal(0.0, 0.01, (60, 2)), index=index, columns=["ABC001", "ABC001N"]
)
renamed.iloc[30:, 0] = np.nan  # ABC001 ends
renamed.iloc[:30, 1] = np.nan  # ABC001N starts
renamed.iloc[45, 1] = -0.5115  # a 2-for-1 split, filed unadjusted
renamed.attrs["name"] = "renamed"
found = qf.check(renamed, "id_change", "split_like")
show(found.findings[["check", "column", "message"]])
joined = qf.fix(renamed, "join_ids", "adjust_split", on=found, allow=("semantic",))
print(f"\ncolumns: {list(joined.frame.columns)}; bar {joined.frame.iloc[45, 0]:.4f}")
show(joined.changes)


# %%
# 9. Save the rules: what you decided here, as data a scheduled job can run. The file names checks
# and fixes; big_moves is a function of yours, supplied by name when the job runs.
rules = (
    qf.Rules(kind="returns")
    .check("outliers", outlier_mads=8)
    .check("early_end")
    .check("missing_values")
    .check("big_moves")
    .severity(outliers="error")
    .fix("sort_dates")
    .fix("drop_repeated_rows")
    .fix("ffill", limit=2)
    .allow("lossy")
)
OUT = Path("toolbox-tutorial-out") / "quality"
OUT.mkdir(parents=True, exist_ok=True)
rules.to_toml(OUT / "quality.toml")
print((OUT / "quality.toml").read_text(encoding="utf-8"))
same = qf.Rules.from_toml(OUT / "quality.toml")
print(f"read back equal: {same == rules}")
saved = qf.run(sleeves, same, functions={"big_moves": big_moves})
print(f"\n{len(saved.report.findings)} findings; the fixed frame has {len(saved.frame)} rows")
show(saved.report.findings[["check", "severity", "column", "count", "message"]])
print(f"changed cells: {0 if saved.fixed is None else len(saved.fixed.changes)}")
