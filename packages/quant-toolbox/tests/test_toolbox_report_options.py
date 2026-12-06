"""Report options: refused values, a TOML file that round-trips, the theme in every renderer, and
golden files for the themed, numbered, and contents-listed reports.

The golden files are in ``tests/golden/reports/`` and are compared exactly. The chart UUIDs are
normalised as in ``test_toolbox_report_golden``.
"""

from __future__ import annotations

import datetime as dt
import re
import zlib
from pathlib import Path

import pytest
from test_toolbox_report_golden import _normalise, fixture

from quant_toolbox.data import dump_config
from quant_toolbox.report import (
    ChartBlock,
    Column,
    Document,
    TableBlock,
    TextBlock,
    bar_chart,
    line_chart,
    render_html,
    render_markdown,
    write_report,
)
from quant_toolbox.report._options import COLOURS, ReportOptions
from quant_toolbox.report.svg import chart_svg

GOLDEN = Path(__file__).parent / "golden" / "reports"
LOGO = GOLDEN / "logo.svg"
DATES = [dt.date(2024, 1, 31), dt.date(2024, 2, 29), dt.date(2024, 3, 29)]


def themed() -> ReportOptions:
    """The options the golden files were drawn with: a firm's theme, a logo, contents, numbers."""
    return ReportOptions(
        accent="#0b3d91",
        colours=("#0b3d91", "#c8102e", "#6b7280"),
        font="Georgia, serif",
        logo=str(LOGO),
        css=".note { color: #111; }",
        toc=True,
        numbered=True,
    )


def _line() -> ChartBlock:
    return line_chart("Growth", DATES, {"Fund": [1.0, 1.1, 1.2], "Index": [1.0, 1.05, 1.1]})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"layout": "deck"}, "Unknown layout 'deck'"),
        ({"markdown_charts": "svg"}, "Unknown markdown_charts 'svg'"),
        ({"flavour": "pandoc"}, "Unknown flavour 'pandoc'"),
        ({"page": "a3"}, "Unknown page 'a3'"),
        ({"slide_rows": 0}, "slide_rows must be"),
        ({"slide_rows": True}, "slide_rows must be"),
        ({"slide_rows": 1.5}, "slide_rows must be"),
        ({"colours": ()}, "at least one hex colour"),
        ({"colours": ("red",)}, "hex code"),
        ({"accent": "#12345"}, "hex code"),
        ({"font": "Arial; color: red"}, "font must be"),
        ({"css": "</style><script>"}, "must not contain"),
    ],
)
def test_a_value_that_is_not_built_or_not_known_is_refused_by_name(
    change: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        ReportOptions(**change)  # type: ignore[arg-type]


def test_slides_are_a_layout_the_options_accept() -> None:
    assert ReportOptions(layout="slides").layout == "slides"
    assert ReportOptions(layout="slides", slide_rows=3, page="letter").slide_rows == 3


def test_the_defaults_are_the_options_of_today() -> None:
    options = ReportOptions()

    assert options.colours == COLOURS
    assert (options.layout, options.markdown_charts, options.flavour) == (
        "report",
        "none",
        "markdown",
    )
    assert (options.toc, options.numbered, options.page, options.slide_rows) == (
        False,
        False,
        "a4",
        12,
    )


def test_default_options_change_no_output() -> None:
    pytest.importorskip("pygal")  # a chart is drawn by pygal, the charts extra
    document = fixture()

    assert _normalise(render_html(document, options=ReportOptions())) == _normalise(
        render_html(document)
    )
    assert render_markdown(document, options=ReportOptions()) == render_markdown(document)
    assert _normalise(render_html(document, charts="interactive-cdn", options=ReportOptions())) == (
        _normalise(render_html(document, charts="interactive-cdn"))
    )
    assert _normalise(chart_svg(_line(), theme=ReportOptions())) == _normalise(chart_svg(_line()))


def test_the_theme_reaches_the_page_style_and_is_appended_css_last(tmp_path: Path) -> None:
    pytest.importorskip("pygal")  # a chart is drawn by pygal, the charts extra
    html = render_html(fixture(), options=themed())
    style = html[html.index("<style>") : html.index("</style>")]

    assert "#0b3d91" in style and "Georgia, serif" in style
    assert "#2563eb" not in style  # the default accent is replaced, not added beside it
    assert style.rstrip().endswith(".note { color: #111; }")
    assert '<img class="logo" alt="" src="data:image/svg+xml;base64,' in html
    assert html.index('<img class="logo"') < html.index("<h1>")


def test_the_theme_reaches_pygal_and_plotly_but_not_the_defaults() -> None:
    pytest.importorskip("pygal")
    svg = chart_svg(_line(), theme=ReportOptions(colours=("#0b3d91", "#c8102e"), font="Georgia"))

    assert "#0b3d91" in svg and "#c8102e" in svg and "Georgia" in svg
    assert "#2563eb" not in svg


def test_the_theme_reaches_plotly_traces_and_font() -> None:
    pytest.importorskip("plotly")
    from quant_toolbox.report.interactive import figure

    chart = figure(_line(), theme=ReportOptions(colours=("#0b3d91", "#c8102e"), font="Georgia"))

    assert [trace.line.color for trace in chart.data] == ["#0b3d91", "#c8102e"]
    assert chart.layout.font.family == "Georgia"
    default = figure(_line())
    assert default.layout.font.family is None


def test_a_missing_logo_is_named_when_a_renderer_embeds_it(tmp_path: Path) -> None:
    missing = tmp_path / "nowhere" / "logo.svg"

    with pytest.raises(ValueError, match="nowhere"):
        render_html(fixture(), options=ReportOptions(logo=str(missing)))


def test_a_logo_must_be_an_image(tmp_path: Path) -> None:
    text = tmp_path / "logo.txt"
    text.write_text("not an image")

    with pytest.raises(ValueError, match="must be an image"):
        render_html(fixture(), options=ReportOptions(logo=str(text)))


def test_report_toml_resolves_a_relative_logo_and_round_trips(tmp_path: Path) -> None:
    brand = tmp_path / "brand"
    brand.mkdir()
    (brand / "logo.svg").write_text(LOGO.read_text(encoding="utf-8"), encoding="utf-8")
    path = tmp_path / "report.toml"
    path.write_text(
        'accent = "#0b3d91"\n'
        'colours = ["#0b3d91", "#c8102e", "#6b7280"]\n'
        'logo = "brand/logo.svg"\n'
        "numbered = true\n",
        encoding="utf-8",
    )

    options = ReportOptions.load(path)

    assert options.logo == str(brand / "logo.svg")
    assert options.colours == ("#0b3d91", "#c8102e", "#6b7280")
    assert options.numbered and not options.toc
    again = tmp_path / "again.toml"
    again.write_text(dump_config(options, "written"), encoding="utf-8")
    assert ReportOptions.load(again) == options


def test_report_toml_refuses_a_missing_logo_and_a_wrong_type(tmp_path: Path) -> None:
    path = tmp_path / "report.toml"
    path.write_text('logo = "gone/logo.svg"\n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"gone[/\\]logo\.svg"):
        ReportOptions.load(path)

    path.write_text("numbered = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="numbered must be"):
        ReportOptions.load(path)

    path.write_text("numbred = true\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown keys numbred"):
        ReportOptions.load(path)


def test_numbering_and_contents_in_markdown() -> None:
    text = render_markdown(fixture(), options=ReportOptions(numbered=True, toc=True))

    assert "## Contents" in text
    assert "- [Table 1. Returns by horizon](#table-1-returns-by-horizon)" in text
    assert "## Table 2. Metrics" in text
    assert "## Figure 1. Growth of 1" in text
    assert "## Figure 2. Calendar years" in text
    assert "## Data" in text  # a callout is not numbered


def test_contents_in_html_always_and_numbered_figures() -> None:
    pytest.importorskip("pygal")  # a chart is drawn by pygal, the charts extra
    html = render_html(_small(), options=ReportOptions(toc=True, numbered=True))

    assert '<nav class="toc"' in html
    assert '<a href="#s1">Table 1. Returns</a>' in html
    assert "<h2>Figure 1. Growth</h2>" in html


def test_an_html_page_with_few_blocks_has_no_contents_unless_asked() -> None:
    pytest.importorskip("pygal")  # a chart is drawn by pygal, the charts extra
    assert '<nav class="toc"' not in render_html(_small())
    assert '<nav class="toc"' in render_html(_small(), options=ReportOptions(toc=True))


def _pdf_text(data: bytes) -> str:
    """The text of a PDF's content streams, which fpdf2 compresses."""
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL)
    return "\n".join(zlib.decompress(stream).decode("latin-1") for stream in streams)


def test_pdf_numbers_its_titles_lists_contents_and_takes_the_page_size(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    from quant_toolbox.report.pdf import render_pdf

    options = ReportOptions(numbered=True, toc=True, page="letter")
    data = render_pdf(fixture(), options=options)

    assert data.startswith(b"%PDF")
    assert b"/MediaBox [0 0 612 792]" in data  # US Letter
    text = _pdf_text(data)
    assert "Table 1. Returns by horizon" in text
    assert "Figure 1. Growth of 1" in text
    assert "Contents" in text
    plain = _pdf_text(render_pdf(fixture()))
    assert "Table 1." not in plain
    assert b"/MediaBox [0 0 595.28 841.89]" in render_pdf(fixture())  # A4 by default


def test_pdf_draws_a_logo_from_the_theme(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    from quant_toolbox.report.pdf import render_pdf

    with_logo = render_pdf(fixture(), options=ReportOptions(logo=str(LOGO)))

    assert with_logo.startswith(b"%PDF") and with_logo != render_pdf(fixture())


def test_write_report_passes_options_to_html_and_markdown_and_ignores_them_for_json(
    tmp_path: Path,
) -> None:
    pytest.importorskip("pygal")  # a chart is drawn by pygal, the charts extra
    document = fixture()
    options = ReportOptions(toc=True, numbered=True)

    html = write_report(document, tmp_path / "f.html", options=options).read_text("utf-8")
    markdown = write_report(document, tmp_path / "f.md", options=options).read_text("utf-8")
    plain = write_report(document, tmp_path / "p.json", options=options).read_text("utf-8")

    assert "Table 1." in html and "## Contents" in markdown
    assert plain == write_report(document, tmp_path / "q.json").read_text("utf-8")


def _small() -> Document:
    return Document(
        "Small",
        blocks=[
            TableBlock("Returns", [Column("Period", "text"), Column("Fund")], [["1Y", 0.1]]),
            bar_chart("Growth", ["2023"], {"Fund": [0.1]}),
            TextBlock("Notes", ["One."]),
        ],
    )


@pytest.mark.parametrize(
    ("charts", "name"),
    [("static", "options.static.html"), ("interactive-cdn", "options.cdn.html")],
)
def test_themed_html_is_unchanged(charts: str, name: str) -> None:
    if charts == "static":
        pytest.importorskip("pygal")
    else:
        pytest.importorskip("plotly")
    text = render_html(fixture(), charts=charts, options=themed())

    assert _normalise(text) == (GOLDEN / name).read_text(encoding="utf-8")


def test_themed_markdown_is_unchanged() -> None:
    assert render_markdown(fixture(), options=themed()) == (GOLDEN / "options.md").read_text(
        encoding="utf-8"
    )


def test_the_golden_logo_is_a_small_svg() -> None:
    assert LOGO.stat().st_size < 1024


def test_the_example_writes_the_report_and_its_options(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "report_options_example", Path(__file__).parents[1] / "examples" / "report_options.py"
    )
    assert spec is not None and spec.loader is not None
    example = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(example)

    html = example.main(tmp_path).read_text(encoding="utf-8")

    assert '<nav class="toc"' in html and 'class="cols"' in html and 'class="tabs"' in html
    assert "Table 1. Monthly returns</label>" in html  # numbered, as a tab's label
    assert (tmp_path / "report.toml").read_text(encoding="utf-8").startswith("# Report options")
    deck = (tmp_path / "deck.html").read_text(encoding="utf-8")
    assert '<section class="slide title-slide"' in deck and "@page { size: 13.333in" in deck
    assert "<footer>Synthetic data for an example" in deck  # the footer, on the last slide
    qmd = (tmp_path / "report.qmd").read_text(encoding="utf-8")
    assert qmd.startswith('---\ntitle: "Synthetic fund: report options"') and "format:" in qmd
    assert "{.panel-tabset}" in qmd and ":::: {.columns}" in qmd  # the example's two groups
    assert len(list((tmp_path / "report_qmd_files").glob("*.svg"))) == 3  # one per chart
    brand = tmp_path / "report_qmd_files" / "_brand.yml"
    assert brand.is_file()  # the example's theme is not the default
