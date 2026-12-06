"""Reports: documents of tables, charts, and text; renderers; chart builders; run reports.

A section of a report returns blocks and knows nothing about formats. `render_html` draws charts
as static SVG with pygal by default, or interactively with plotly (``charts="interactive"``, the
``interactive`` extra). Optional leaves: `quant_toolbox.report.svg` (pygal),
`quant_toolbox.report.interactive` (plotly), `quant_toolbox.report.excel` (openpyxl), and
`quant_toolbox.report.pdf` (fpdf2, the ``pdf`` extra: `render_pdf` and `write_pdf`).

A `ReportOptions` says how a document is shown (its theme, contents, numbering, and page), from
code or a flat ``report.toml`` (`ReportOptions.load`). A `GroupBlock` puts blocks in columns or
tabs, and `flatten` turns groups into a sequence for a format that cannot draw them.

`tear_sheet` builds the investor one-pager of a return series from `performance.analyze`, and
`returns_table` the section of a fund, its benchmarks, and its excess over each, by period.
`factsheet` builds a fund's monthly factsheet and `risk_report` a book's risk report, each from
sections a firm can also compose itself. `write_report` writes any document as HTML, Markdown,
JSON, PDF, or Excel by its file's suffix. A `CalloutBlock` puts warnings above the numbers;
`quality_block` makes one from a `quality.QualityReport`, and a document's ``as_of`` and
``sources`` show under its title in every format.
"""

from quant_toolbox.report._charts import (
    bar_chart,
    equity_curve,
    line_chart,
    rolling_sharpe_chart,
    underwater_chart,
)
from quant_toolbox.report._document import (
    CALLOUT_LEVELS,
    CHART_MODES,
    Block,
    CalloutBlock,
    Cell,
    ChartBlock,
    Column,
    Document,
    GroupBlock,
    TableBlock,
    TextBlock,
    flatten,
    provenance,
    render_html,
    render_markdown,
    to_dict,
)
from quant_toolbox.report._factsheet import (
    FACTSHEET_SECTIONS,
    breakdown_chart,
    breakdown_table,
    calendar_year_chart,
    calendar_year_table,
    facts_table,
    factsheet,
    holdings_table,
    risk_measures_table,
    rolling_chart,
)
from quant_toolbox.report._format import METRIC_KINDS, format_metric, label, metric_kind
from quant_toolbox.report._options import ReportOptions
from quant_toolbox.report._output import REPORT_FORMATS, write_report
from quant_toolbox.report._quality import quality_block
from quant_toolbox.report._returns import RETURN_PERIODS, returns_table
from quant_toolbox.report._risk_report import (
    RISK_REPORT_SECTIONS,
    contribution_table,
    correlation_table,
    exposure_table,
    factor_table,
    group_exposure_table,
    liquidity_table,
    risk_report,
    stress_table,
    tail_risk_table,
)
from quant_toolbox.report._runs import (
    INTERPRETATION,
    comparison_document,
    comparison_markdown,
    equity_chart,
    run_calendar_years,
    run_document,
    run_markdown,
)
from quant_toolbox.report._tear_sheet import (
    HEADLINE,
    TEAR_SHEET_SECTIONS,
    annual_table,
    monthly_table,
    quarterly_table,
    tear_sheet,
)

__all__ = [
    "CALLOUT_LEVELS",
    "CHART_MODES",
    "FACTSHEET_SECTIONS",
    "HEADLINE",
    "INTERPRETATION",
    "METRIC_KINDS",
    "REPORT_FORMATS",
    "RETURN_PERIODS",
    "RISK_REPORT_SECTIONS",
    "TEAR_SHEET_SECTIONS",
    "Block",
    "CalloutBlock",
    "Cell",
    "ChartBlock",
    "Column",
    "Document",
    "GroupBlock",
    "ReportOptions",
    "TableBlock",
    "TextBlock",
    "annual_table",
    "bar_chart",
    "breakdown_chart",
    "breakdown_table",
    "calendar_year_chart",
    "calendar_year_table",
    "comparison_document",
    "comparison_markdown",
    "contribution_table",
    "correlation_table",
    "equity_chart",
    "equity_curve",
    "exposure_table",
    "factor_table",
    "facts_table",
    "factsheet",
    "flatten",
    "format_metric",
    "group_exposure_table",
    "holdings_table",
    "label",
    "line_chart",
    "liquidity_table",
    "metric_kind",
    "monthly_table",
    "provenance",
    "quality_block",
    "quarterly_table",
    "render_html",
    "render_markdown",
    "returns_table",
    "risk_measures_table",
    "risk_report",
    "rolling_chart",
    "rolling_sharpe_chart",
    "run_calendar_years",
    "run_document",
    "run_markdown",
    "stress_table",
    "tail_risk_table",
    "tear_sheet",
    "to_dict",
    "underwater_chart",
    "write_report",
]
