"""Data quality on pandas, for a notebook: explore a DataFrame, then check and fix it.

Import it as ``from quant_toolbox.quality import frame as qf``. A DataFrame has dates as its
index and one column per asset. `explore` profiles it without judging anything:
`DataFrame.describe` and `DataFrame.info`, plus the missing cells by date, the repeated dates, and
the dates' frequency, all as pandas objects a notebook can slice and display. `check` runs the
built-in checks (the numpy engine, unchanged), a firm's own function, or a pandera schema, and
returns a `FrameReport`: the findings as a DataFrame, a mask of the flagged cells, and a
styled view. `fix` applies fixes to a copy and returns a `Fixed`: the new frame and a table of every
changed cell. Semantic and lossy fixes run only when allowed. `Rules` saves what was decided as
TOML, and `run` applies saved rules: `check`, then `fix` on its report, returning a `Run`.
`draft` turns a report into first rules: structural fixes on, semantic and lossy ones proposed.

It needs the ``pandas`` extra, loaded inside the functions that use it, so this module imports
with numpy alone. The numpy checks of `quant_toolbox.quality` (`Subject`, `run_checks`) are
unchanged.
"""

from quant_toolbox.quality._causes import Cause
from quant_toolbox.quality.frame._check import FrameReport, check
from quant_toolbox.quality.frame._compare import Comparison, Structure, compare, ids
from quant_toolbox.quality.frame._draft import ANSWERS, Draft, Proposal, draft
from quant_toolbox.quality.frame._explore import Profile, explore
from quant_toolbox.quality.frame._fix import FIXES, Fixed, fix
from quant_toolbox.quality.frame._rules import Rules, Run, run
from quant_toolbox.quality.frame._shape import Shape, shape, to_wide

__all__ = [
    "ANSWERS",
    "FIXES",
    "Cause",
    "Comparison",
    "Draft",
    "Fixed",
    "FrameReport",
    "Profile",
    "Proposal",
    "Rules",
    "Run",
    "Shape",
    "Structure",
    "check",
    "compare",
    "draft",
    "explore",
    "fix",
    "ids",
    "run",
    "shape",
    "to_wide",
]
