"""A data-quality report as a callout, so its findings sit above the numbers they affect."""

from __future__ import annotations

from quant_toolbox.notify import Severity
from quant_toolbox.quality import QualityReport
from quant_toolbox.report._document import CalloutBlock


def quality_block(
    report: QualityReport, *, title: str = "Data quality", limit: int = 8
) -> CalloutBlock | None:
    """The findings of ``report`` as a callout, worst first, or None when it found nothing.

    The callout's level follows the worst finding: error for an error or worse, otherwise
    warning, or info. Findings past ``limit`` are counted, not listed.
    """
    if not report.findings:
        return None
    ordered = sorted(report.findings, key=lambda finding: -finding.severity)
    lines = [finding.message for finding in ordered[:limit]]
    if len(ordered) > limit:
        lines.append(f"{len(ordered) - limit} more finding(s) are in the quality report.")
    worst = report.worst or Severity.INFO
    level = (
        "error" if worst >= Severity.ERROR else "warning" if worst >= Severity.WARNING else "info"
    )
    return CalloutBlock(title, lines, level)
