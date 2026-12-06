"""One call to write a `Document` in the format its file name asks for."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from quant_toolbox.report._document import (
    Document,
    _charts_in_order,
    _markdown,
    _quarto_text,
    _refuse_deck,
    _slug,
    render_html,
    render_markdown,
    to_dict,
)
from quant_toolbox.report._options import (
    COLOURS,
    DEFAULT_ACCENT,
    DEFAULT_FONT,
    ReportOptions,
    logo_data_uri,
)

REPORT_FORMATS = (".html", ".md", ".json", ".pdf", ".xlsx", ".qmd")


def write_report(
    document: Document,
    path: str | Path,
    *,
    charts: str = "static",
    options: ReportOptions | None = None,
) -> Path:
    """Write ``document`` to ``path`` by its suffix, creating folders, and return the path.

    ``.html`` (``charts`` as in `render_html`), ``.md``, ``.qmd`` (Quarto Markdown, for
    ``quarto render``), ``.json``, ``.pdf`` (the ``pdf`` extra), or ``.xlsx`` (the ``excel`` extra).
    ``charts`` other than static applies to HTML only; a ``.qmd`` refuses it, since plotly's HTML
    is not kept by every Quarto format. ``options`` (a `ReportOptions`) applies as its docstring's
    table says: JSON and Excel ignore it.

    Markdown charts are written as SVG files beside the text: always for a ``.qmd``, and for a
    ``.md`` when ``markdown_charts="files"`` (or ``flavour="quarto"``) is set. Their folder is
    ``<stem>_files``. A ``.qmd`` whose theme differs from the default also gets a ``_brand.yml``
    beside it, and a logo is copied into the folder.

    ``layout="slides"`` makes a deck, so it is written as ``.html``, ``.pdf``, or ``.qmd`` (a
    reveal.js deck); any other suffix is refused, since it would otherwise be a report without the
    slides the caller asked for.
    """
    target = Path(path)
    suffix = target.suffix.lower()
    if suffix not in REPORT_FORMATS:
        raise ValueError(f"Write a report as {', '.join(REPORT_FORMATS)}, not {target.name!r}.")
    if charts != "static" and suffix == ".qmd":
        raise ValueError(
            f"charts={charts!r} is not written to a .qmd: plotly's HTML is kept only by Quarto's "
            "HTML formats, and Typst, pptx, and docx would drop the charts without a word. Write "
            ".html for interactive charts, or leave charts at 'static'."
        )
    if charts != "static" and suffix != ".html":
        raise ValueError(f"charts={charts!r} applies to an HTML report, not {suffix}.")
    quarto = suffix == ".qmd" or (
        suffix == ".md" and options is not None and options.flavour == "quarto"
    )
    if suffix not in (".html", ".pdf") and not quarto:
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
    elif quarto or (options is not None and options.markdown_charts == "files"):
        text = _text_with_files(document, target, options or ReportOptions(), quarto=quarto)
    elif suffix == ".md":
        text = render_markdown(document, options=options)
    else:
        text = json.dumps(to_dict(document), indent=2) + "\n"
    target.write_text(text, encoding="utf-8")
    return target


def _text_with_files(
    document: Document, target: Path, options: ReportOptions, *, quarto: bool
) -> str:
    """The Markdown or Quarto text, with each chart written beside it as
    ``<stem>_files/NN-<slug>.svg`` and linked by a relative path. Every chart is drawn before any
    file is written, so a missing charts extra refuses the report without a partial folder."""
    from quant_toolbox.report.svg import chart_svg

    charts = _charts_in_order(document)
    names = [
        f"{number:02d}-{_slug(chart.title) or 'chart'}.svg"
        for number, chart in enumerate(charts, 1)
    ]
    svgs = [chart_svg(chart, standalone=True, theme=options) for chart in charts]
    folder = f"{target.stem}_files"
    urls = [quote(f"{folder}/{name}", safe="/") for name in names]
    text = _quarto_text(document, options, urls) if quarto else _markdown(document, options, urls)
    if charts:
        (target.parent / folder).mkdir(exist_ok=True)
    for name, svg in zip(names, svgs, strict=True):
        (target.parent / folder / name).write_text(svg, encoding="utf-8")
    if quarto and _differs_from_default(options):
        _write_brand(target.parent, options, folder)
    return text


def _differs_from_default(options: ReportOptions) -> bool:
    """Whether the theme is other than the default, so a `_brand.yml` says something new."""
    return (
        tuple(options.colours) != COLOURS
        or options.accent != DEFAULT_ACCENT
        or options.font != DEFAULT_FONT
        or bool(options.logo)
    )


def _write_brand(folder: Path, options: ReportOptions, files: str) -> None:
    """Write ``_brand.yml`` beside the ``.qmd``, in Quarto's brand schema: a palette of the
    colours as ``c1``, ``c2``, and so on, the accent as the primary colour, the first font family
    as the base typeface, and the logo. The logo is copied into the ``files`` folder, so the brand
    file refers to a path beside it."""
    lines = ["color:", "  palette:"]
    lines += [
        f"    c{number}: {json.dumps(colour)}" for number, colour in enumerate(options.colours, 1)
    ]
    lines.append(f"  primary: {json.dumps(options.accent)}")
    family = options.font.split(",")[0].strip().strip("'\"")
    lines += ["typography:", "  base:", f"    family: {json.dumps(family)}"]
    if options.logo:
        logo_data_uri(options.logo)  # refused when the file is missing or not an image
        source = Path(options.logo)
        logo = f"{files}/logo{source.suffix.lower()}"
        (folder / logo).parent.mkdir(exist_ok=True)
        (folder / logo).write_bytes(source.read_bytes())
        lines += ["logo:", f"  small: {json.dumps(logo)}", f"  medium: {json.dumps(logo)}"]
    (folder / "_brand.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")
