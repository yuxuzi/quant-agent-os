"""Quality: checks a dataset before any metric reads it, and reports every problem it finds.

A `Subject` is a wide table as it arrived, before it becomes a `data.Table`, so repeated or
backward dates can still be named. `run_checks` runs the built-in `CHECKS` (or a chosen few, or
a firm's own `Check`s) with the thresholds of a `QualityConfig` and returns a `QualityReport`:
`Finding`s with a check, a `notify.Severity`, a column, dates, and a sentence. A check never
changes the data. `check_model` checks a long table's schema against `data.model`, and
`check_restatements` reports figures whose vintages changed. `QualityReport.to_notice` turns a
report into a `notify.Notice` whose key changes only when the problems do, so a scheduled job
alerts once per new problem.

`parity_report` and `assert_parity` compare a rebuild with a reference run stage by stage and say
where the first difference is and which candidate patterns (a scale, sign, lag, or offset) it
fits, as `quality.frame.compare` finds them, none established as the cause;
`quant_toolbox.testing` re-exports them for tests.

`quant_toolbox.quality.scenarios` holds seeded datasets with one planted problem each and the
findings they must produce.
"""

from quant_toolbox.quality._checks import CHECKS, run_checks
from quant_toolbox.quality._long import check_model, check_restatements
from quant_toolbox.quality._model import (
    KINDS,
    Check,
    Finding,
    Kind,
    QualityConfig,
    QualityError,
    QualityReport,
    Run,
    Subject,
)
from quant_toolbox.quality._parity import (
    Parity,
    StageParity,
    Tolerance,
    assert_parity,
    assert_same_events,
    parity_report,
)

__all__ = [
    "CHECKS",
    "KINDS",
    "Check",
    "Finding",
    "Kind",
    "Parity",
    "QualityConfig",
    "QualityError",
    "QualityReport",
    "Run",
    "StageParity",
    "Subject",
    "Tolerance",
    "assert_parity",
    "assert_same_events",
    "check_model",
    "check_restatements",
    "parity_report",
    "run_checks",
]
