"""Data quality on pandas, for a notebook: explore a DataFrame, then check and fix it.

Import it as ``from quant_toolbox.quality import frame as qf``. A DataFrame has dates as its
index and one column per asset. `explore` profiles it without judging anything:
`DataFrame.describe` and `DataFrame.info`, plus the missing cells by date, the repeated dates, and
the dates' frequency, all as pandas objects a notebook can slice and display. `check` runs the
built-in checks (the numpy engine, unchanged), a firm's own function, or a pandera schema, and
returns a `FrameReport`: the findings as a DataFrame, a mask of the flagged cells, and a
styled view.

It needs the ``pandas`` extra, loaded inside the functions that use it, so this module imports
with numpy alone. The numpy checks of `quant_toolbox.quality` (`Subject`, `run_checks`) are
unchanged.
"""

from quant_toolbox.quality.frame._check import FrameReport, check
from quant_toolbox.quality.frame._explore import Profile, explore

__all__ = ["FrameReport", "Profile", "check", "explore"]
