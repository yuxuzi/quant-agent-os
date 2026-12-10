"""One call to write a `Document` in the format its file name asks for."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from collections.abc import Callable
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
# Characters of a chart's title in its file name; the NN- prefix keeps the names unique.
CHART_FILE_SLUG = 60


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
    ``<stem>_<suffix>_files``, so ``fund.md`` and ``fund.qmd`` each have their own. A ``.qmd`` whose
    theme differs from the default also gets a ``_brand.yml`` inside that folder, which its front
    matter names, with the logo copied beside it. A report with no chart and no brand has no folder;
    a stale one is removed.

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
        target.write_text(render_html(document, charts=charts, options=options), encoding="utf-8")
    elif quarto or (options is not None and options.markdown_charts == "files"):
        text, assets = _text_with_files(document, target, options or ReportOptions(), quarto=quarto)
        _publish(target, text, assets)
    elif suffix == ".md":
        _publish(target, render_markdown(document, options=options), None)  # no chart files
    else:
        target.write_text(json.dumps(to_dict(document), indent=2) + "\n", encoding="utf-8")
    return target


def _text_with_files(
    document: Document, target: Path, options: ReportOptions, *, quarto: bool
) -> tuple[str, Callable[[Path], None] | None]:
    """The Markdown or Quarto text, with each chart written beside it as
    ``<stem>_<suffix>_files/NN-<slug>.svg`` and linked by a relative path, and a function that
    writes the folder's files (None when there is no chart and no brand, so no folder). Everything
    is checked and drawn before any file is written, so a missing charts extra or logo refuses the
    report with nothing written."""
    from quant_toolbox.report.svg import chart_svg

    brand = quarto and _differs_from_default(options)
    if brand and options.logo:
        logo_data_uri(options.logo)  # refused now, with nothing written
    charts = _charts_in_order(document)
    names = [
        f"{number:02d}-{_file_slug(chart.title) or 'chart'}.svg"
        for number, chart in enumerate(charts, 1)
    ]
    svgs = [chart_svg(chart, standalone=True, theme=options) for chart in charts]
    folder = _asset_folder(target)
    urls = [quote(f"{folder}/{name}", safe="/") for name in names]
    brand_file = f"{folder}/_brand.yml" if brand else None
    if quarto:
        text = _quarto_text(document, options, urls, brand=brand_file)
    else:
        text = _markdown(document, options, urls)

    def write(staging: Path) -> None:
        for name, svg in zip(names, svgs, strict=True):
            (staging / name).write_text(svg, encoding="utf-8")
        if brand:
            _write_brand(staging, options)

    return text, (write if charts or brand else None)


def _publish(target: Path, text: str, write_assets: Callable[[Path], None] | None) -> None:
    """Write a text file and its asset folder as one update. The text goes to a temporary file
    beside the target, and the new folder is built in a fresh sibling folder. The old folder is
    moved aside, the new one takes its name, and the text replaces the target last, so the old pair
    survives any failure before that. A failure puts the old folder back. With no ``write_assets``
    the folder is removed, so a stale chart does not stay behind."""
    parent = target.parent
    folder = _asset_folder(target)
    final = parent / folder
    text_file = _temp_text(parent, target.name, text)
    staging: Path | None = None
    backup: Path | None = None
    try:
        if write_assets is not None:
            staging = parent / f".{folder}.{uuid.uuid4().hex}"
            staging.mkdir(0o777)  # as a plain mkdir would: the umask sets who may read it
            write_assets(staging)
        if final.exists():
            backup = parent / f".{folder}.old-{uuid.uuid4().hex}"
            final.rename(backup)
        if staging is not None:
            staging.rename(final)
    except BaseException:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
        if backup is not None and not final.exists():
            backup.rename(final)
        text_file.unlink(missing_ok=True)
        raise
    try:
        os.replace(text_file, target)
    except BaseException:
        if staging is not None:
            shutil.rmtree(final, ignore_errors=True)
        if backup is not None:
            backup.rename(final)
        text_file.unlink(missing_ok=True)
        raise
    if backup is not None:
        shutil.rmtree(backup, ignore_errors=True)


def _temp_text(parent: Path, name: str, text: str) -> Path:
    """``text`` in a new temporary file beside the target, created as a plain write would create it,
    so the umask, not this code, sets who may read it."""
    path = parent / f".{name}.{uuid.uuid4().hex}"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags, 0o666), "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def _asset_folder(target: Path) -> str:
    """The folder beside a text file that holds its charts: ``fund_md_files`` for ``fund.md``, so
    a ``.md`` and a ``.qmd`` never share one, and Quarto's own ``fund_files`` is left alone. The
    suffix keeps its case, so ``fund.MD`` gets ``fund_MD_files``, not ``fund.md``'s folder."""
    return f"{target.stem}_{target.suffix.lstrip('.')}_files"


def _file_slug(title: str) -> str:
    """A chart's title as part of its file name: at most `CHART_FILE_SLUG` characters, with no
    hyphen left hanging where the cut fell."""
    return _slug(title)[:CHART_FILE_SLUG].rstrip("-")


def _differs_from_default(options: ReportOptions) -> bool:
    """Whether the theme is other than the default, so a `_brand.yml` says something new."""
    return (
        tuple(options.colours) != COLOURS
        or options.accent != DEFAULT_ACCENT
        or options.font != DEFAULT_FONT
        or bool(options.logo)
    )


def _write_brand(folder: Path, options: ReportOptions) -> None:
    """Write ``_brand.yml`` into the chart folder, in Quarto's brand schema: a palette of the
    colours as ``c1``, ``c2``, and so on, the accent as the primary colour, the first font family
    as the base typeface, and the logo. The logo is copied into the same folder, so the brand file
    names it as ``logo.svg``, a path beside it."""
    lines = ["color:", "  palette:"]
    lines += [
        f"    c{number}: {json.dumps(colour)}" for number, colour in enumerate(options.colours, 1)
    ]
    lines.append(f"  primary: {json.dumps(options.accent)}")
    family = options.font.split(",")[0].strip().strip("'\"")
    lines += ["typography:", "  base:", f"    family: {json.dumps(family)}"]
    if options.logo:
        source = Path(options.logo)
        logo = f"logo{source.suffix.lower()}"
        (folder / logo).write_bytes(source.read_bytes())
        lines += ["logo:", f"  small: {json.dumps(logo)}", f"  medium: {json.dumps(logo)}"]
    (folder / "_brand.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")
