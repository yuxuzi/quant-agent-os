"""One call to write a `Document` in the format its file name asks for."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from quant_toolbox.report._document import (
    Document,
    _charts_in_order,
    _markdown,
    _refuse_deck,
    _slug,
    render_html,
    render_markdown,
    to_dict,
)
from quant_toolbox.report._options import ReportOptions

REPORT_FORMATS = (".html", ".md", ".json", ".pdf", ".xlsx")


def write_report(
    document: Document,
    path: str | Path,
    *,
    charts: str = "static",
    options: ReportOptions | None = None,
) -> Path:
    """Write ``document`` to ``path`` by its suffix, creating folders, and return the path.

    ``.html`` (``charts`` as in `render_html`), ``.md``, ``.json``, ``.pdf`` (the ``pdf`` extra),
    or ``.xlsx`` (the ``excel`` extra). ``charts`` other than static applies to HTML only.
    ``options`` (a `ReportOptions`) applies as its docstring's table says: JSON and Excel ignore it.
    ``layout="slides"`` makes a deck, so it is written as ``.html`` or ``.pdf``; any other suffix
    is refused, since it would otherwise be a report without the slides the caller asked for.
    """
    target = Path(path)
    suffix = target.suffix.lower()
    if suffix not in REPORT_FORMATS:
        raise ValueError(f"Write a report as {', '.join(REPORT_FORMATS)}, not {target.name!r}.")
    if charts != "static" and suffix != ".html":
        raise ValueError(f"charts={charts!r} applies to an HTML report, not {suffix}.")
    if suffix not in (".html", ".pdf"):
        _refuse_deck(options, suffix)
    target.parent.mkdir(parents=True, exist_ok=True)
    if suffix == ".pdf":
        from quant_toolbox.report.pdf import write_pdf

        return write_pdf(document, target, options=options)
    if suffix == ".xlsx":
        from quant_toolbox.report.excel import write_workbook

        return write_workbook(document, target)
    if suffix == ".html":
        text = render_html(document, charts=charts, options=options)
    elif suffix == ".md":
        if options is not None and options.markdown_charts == "files":
            text = _markdown_with_files(document, target, options)
        else:
            text = render_markdown(document, options=options)
    else:
        text = json.dumps(to_dict(document), indent=2) + "\n"
    target.write_text(text, encoding="utf-8")
    return target


def _markdown_with_files(document: Document, target: Path, options: ReportOptions) -> str:
    """The Markdown text, with each chart written beside it as ``<stem>_files/NN-<slug>.svg`` and
    linked by a relative path. Every chart is drawn before any file is written, so a missing
    charts extra refuses the report without leaving a partial folder."""
    from quant_toolbox.report.svg import chart_svg

    charts = _charts_in_order(document)
    names = [
        f"{number:02d}-{_slug(chart.title) or 'chart'}.svg"
        for number, chart in enumerate(charts, 1)
    ]
    svgs = [chart_svg(chart, standalone=True, theme=options) for chart in charts]
    folder = f"{target.stem}_files"
    urls = [quote(f"{folder}/{name}", safe="/") for name in names]
    text = _markdown(document, options, urls)
    if charts:
        (target.parent / folder).mkdir(exist_ok=True)
    for name, svg in zip(names, svgs, strict=True):
        (target.parent / folder / name).write_text(svg, encoding="utf-8")
    return text
