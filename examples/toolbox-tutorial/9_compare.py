# %% [markdown]
# # Chapter 9: two sources for the same figures, compared in a notebook
#
# A fund's returns come from our own books and from a second vendor, in a different shape, with
# other ids. Compare them, name the systematic differences before counting the breaks, and save
# the comparison's settings so a nightly job runs the same comparison. Run it as a script from the
# repository root (see docs/tutorials/toolbox/README.md), or open it in VS Code or Jupyter, where
# each `# %%` cell runs on its own and the results display as tables:
#
#     uv run python examples/toolbox-tutorial/9_compare.py
#
# It takes no folder argument. Its only output is the saved settings in
# toolbox-tutorial-out/compare, written from the repository root. It needs the `pandas` extra.

# %%
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from quant_toolbox.quality import frame as qf

# The planted differences: the vendor reports us_large in percent, europe one day late, and
# treasuries wrong on three dates. Nothing else differs, so the comparison must find exactly these.
rng = np.random.default_rng(2024)
index = pd.bdate_range("2024-01-01", periods=120)
ours = pd.DataFrame(
    rng.normal(0.0004, 0.01, (120, 3)),
    index=index,
    columns=["us_large", "europe", "treasuries"],
)
theirs = ours.copy()
theirs["us_large"] = theirs["us_large"] * 100
theirs["europe"] = ours["europe"].shift(1)
theirs.iloc[[30, 61, 90], 2] += 0.02

# %%
# Look. The vendor's file is long: one row per date and security, with the return in `ret`.
vendor = (
    theirs.rename(
        columns={"us_large": "us_large.vd", "europe": "europe.vd", "treasuries": "treasuries.vd"}
    )
    .reset_index()
    .melt(id_vars="index", var_name="security", value_name="ret")
    .rename(columns={"index": "date"})
)
print(qf.shape(vendor))
print(vendor.head(3).to_string(index=False))

# %%
# Compare. `ids` renames the vendor's securities to ours, on both sides, so the columns line up.
# The comparison names the causes first, then counts the breaks that are left.
ids = {"us_large.vd": "us_large", "europe.vd": "europe", "treasuries.vd": "treasuries"}
comparison = qf.compare(ours, vendor, value="ret", ids=ids)
print(comparison.headline())
print("\n".join(comparison.structure.lines()))
print("\nCauses:")
print("\n".join(f"  {line}" for line in comparison.cause_lines()))
print("\nColumns, worst first:")
print(comparison.columns.to_string())

# %%
# Breaks, worst first. The percent column breaks on every date, which is one cause, not 120 breaks.
print(comparison.breaks.head(5).to_string(index=False))

# %%
# Normalize. With normalize=True the scale and lag causes that explain at least 95% of a column are
# applied to the vendor's side, and the cells are compared again (zeros written for blanks are
# blanked too). The last date, which the lag leaves with no vendor value, is left out with a note.
normalized = qf.compare(ours, vendor, value="ret", ids=ids, normalize=True)
print(normalized.headline())
print("\n".join(f"  {line}" for line in normalized.cause_lines()))
print("\nThe breaks left, worst first:")
print(normalized.breaks.to_string(index=False))

# %%
# Save the settings. A nightly job compares tomorrow's file with the same ids and tolerances. The
# file names the options; a function for ids would be named here and supplied when the job runs.
rules = qf.Rules().compare(ids=ids, atol=1e-6, rtol=0.0, dates="exact")
OUT = Path("toolbox-tutorial-out") / "compare"
OUT.mkdir(parents=True, exist_ok=True)
rules.to_toml(OUT / "vendor.toml")
print((OUT / "vendor.toml").read_text(encoding="utf-8"))
same = qf.Rules.from_toml(OUT / "vendor.toml")
print(f"read back equal: {same == rules}")
nightly = qf.compare(ours, vendor, value="ret", **same.compare_options())
print(nightly.headline())

# %%
# Notify. `to_notice` turns the comparison into a notice whose key changes only when the causes
# or the breaking columns change, so a job alerts once per new problem, not once per run.
notice = nightly.to_notice(name="vendor-feed", source="nightly job")
print(notice.subject)
print(notice.summary)
for label, text in notice.facts:
    print(f"  {label}: {text}")
