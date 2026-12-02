"""Quality: checks a dataset before any metric reads it, and reports every problem it finds.

A `Subject` is a wide table as it arrived, before it becomes a `data.Table`, so repeated or
backward dates can still be named. `run_checks` runs the built-in `CHECKS` (or a chosen few, or
a firm's own `Check`s) with the thresholds of a `QualityConfig` and returns a `QualityReport`:
`Finding`s with a check, a `notify.Severity`, a column, dates, and a sentence. A check never
changes the data. `check_model` checks a long table's schema against `data.model`, and
`check_restatements` reports figures whose vintages changed. `QualityReport.to_notice` turns a
report into a `notify.Notice` whose key changes only when the problems do, so a scheduled job
alerts once per new problem.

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

__all__ = [
    "CHECKS",
    "KINDS",
    "Check",
    "Finding",
    "Kind",
    "QualityConfig",
    "QualityError",
    "QualityReport",
    "Run",
    "Subject",
    "check_model",
    "check_restatements",
    "run_checks",
]
