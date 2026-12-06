"""The Quarto flavour: a ``.qmd`` (or ``flavour="quarto"``) is the Markdown renderer with YAML
front matter, callouts, column divs, tab sets, numbered cross-references, and chart files beside
it. The text is golden (``golden/reports/quarto*.qmd``), compared exactly. No Quarto program runs
here; the opt-in smoke test renders the text with ``quarto``."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from quant_toolbox.report import (
    CalloutBlock,
    Column,
    Document,
    GroupBlock,
    TableBlock,
    TextBlock,
    bar_chart,
    line_chart,
    write_report,
)
from quant_toolbox.report._document import _quarto_text
from quant_toolbox.report._options import COLOURS, ReportOptions

GOLDEN = Path(__file__).parent / "golden" / "reports"
LOGO = GOLDEN / "logo.svg"
DATES = [dt.date(2024, 1, 31), dt.date(2024, 2, 29), dt.date(2024, 3, 29), dt.date(2024, 4, 30)]
# The four charts in reading order, as write_report names their files.
LINKS = [
    "fund_qmd_files/01-growth-of-1.svg",
    "fund_qmd_files/02-calendar-years.svg",
    "fund_qmd_files/03-side-by-side-drawdown.svg",
    "fund_qmd_files/04-views-growth-of-1.svg",
]


def quarto_fixture() -> Document:
    """Every block type, a columns group, a tabs group, tiles, and the three callout levels."""
    headline = TableBlock(
        "Headline",
        [Column("Return"), Column("Volatility")],
        [[0.1234, 0.08], [0.02, -0.01]],
        display="tiles",
    )
    returns = TableBlock(
        "Returns by horizon",
        [Column("Period", "text"), Column("Fund"), Column("Index")],
        [["1 month", 0.0123, -0.0045], ["1 year", 0.1234, None], ["Since start", -0.02, 0.0567]],
        note="Net of fees. Index is the benchmark.",
        shade=True,
    )
    growth = line_chart(
        "Growth of 1",
        DATES,
        {"Fund": [1.0, 1.02, float("nan"), 1.05], "Index": [1.0, 1.01, 1.03, 1.04]},
        note="Monthly, compounded.",
    )
    years = bar_chart("Calendar years", ["2022", "2023"], {"Fund": [0.1, -0.02]}, percent=True)
    drawdown = line_chart("Drawdown", DATES, {"Fund": [0.0, -0.01, -0.03, -0.02]})
    side = GroupBlock(
        "Side by side", [TextBlock("Notes", ["Two statements."]), drawdown], columns=2
    )
    tabs = GroupBlock(
        "Views",
        [
            TextBlock("Commentary", ["Long only."]),
            line_chart("Growth of 1", DATES, {"Fund": [1.0, 1.02, 1.01, 1.05]}),
            TableBlock(
                "Metrics",
                [Column("Metric", "text"), Column("Fund", "number")],
                [["Sharpe ratio", 1.2345], ["Trades", 1234.0]],
                row_kinds=["ratio", "number"],
            ),
        ],
        arrange="tabs",
    )
    return Document(
        "Golden fund",
        subtitle="A fixture for the Quarto text",
        blocks=[
            headline,
            returns,
            growth,
            years,
            side,
            tabs,
            TextBlock("Observations", ["First statement.", "Second | with a pipe."]),
            CalloutBlock("About", ["Figures are net of fees."], level="info"),
            CalloutBlock("Data", ["Two days are missing from the index."], level="warning"),
            CalloutBlock('Breach "limit"', ["Limit exceeded in March."], level="error"),
        ],
        footer="Past performance is not a guide.",
        as_of=dt.date(2024, 4, 30),
        sources=("fund administrator", "index provider"),
        author="Research desk",
    )


def _text(document: Document, **options: object) -> str:
    return _quarto_text(document, ReportOptions(**options), LINKS)  # type: ignore[arg-type]


def test_the_quarto_report_is_golden() -> None:
    text = _text(quarto_fixture(), numbered=True, toc=True)

    assert text == (GOLDEN / "quarto.qmd").read_text(encoding="utf-8")


def test_the_quarto_deck_is_golden_with_tables_continued() -> None:
    text = _text(quarto_fixture(), layout="slides", numbered=True, slide_rows=2)

    assert text == (GOLDEN / "quarto.slides.qmd").read_text(encoding="utf-8")


def test_the_front_matter_quotes_a_title_with_a_colon_and_quotes() -> None:
    document = Document('Fund: "Q1" report', subtitle="Net: after fees")
    front = _text(document).split("\n---\n", 1)[0].splitlines()

    assert front[:3] == ["---", 'title: "Fund: \\"Q1\\" report"', 'subtitle: "Net: after fees"']
    assert front[-1] == "format: html"


def test_a_deck_has_the_revealjs_format_and_no_contents() -> None:
    text = _text(quarto_fixture(), layout="slides", toc=True)

    assert "format: revealjs" in text and "toc" not in text.split("---", 2)[1]
    assert text.count("\n## ") >= 8


def test_the_contents_option_is_in_the_front_matter_for_a_report() -> None:
    text = _text(quarto_fixture(), toc=True)

    assert "format:\n  html:\n    toc: true\n---" in text


def test_an_unnumbered_report_has_headings_and_no_cross_reference_labels() -> None:
    text = _text(quarto_fixture())

    assert "{#tbl-" not in text and "{#fig-" not in text
    assert "## Returns by horizon" in text and "fig-alt=" in text


def test_a_numbered_table_and_chart_take_their_titles_as_labelled_captions() -> None:
    text = _text(quarto_fixture(), numbered=True)

    assert ": Returns by horizon {#tbl-returns-by-horizon}" in text
    assert "![Growth of 1](fund_qmd_files/01-growth-of-1.svg){#fig-growth-of-1}" in text
    assert "## Returns by horizon" not in text  # the caption is the title


def test_a_tab_keeps_its_heading_even_when_numbered() -> None:
    text = _text(quarto_fixture(), numbered=True)

    assert "### Table 2. Metrics" in text
    assert "::: {.panel-tabset}" in text


def test_a_callout_takes_its_title_and_its_level_maps_to_a_quarto_callout() -> None:
    text = _text(quarto_fixture())

    assert '::: {.callout-note title="About"}' in text
    assert '::: {.callout-warning title="Data"}' in text
    assert "::: {.callout-important title=\"Breach 'limit'\"}" in text  # a quote becomes '
    assert "- Limit exceeded in March." in text


def test_columns_are_divs_with_their_widths() -> None:
    text = _text(quarto_fixture())

    assert ":::: {.columns}" in text
    assert text.count('::: {.column width="50%"}') == 2


def test_a_chart_in_a_numbered_report_is_linked_with_its_file_only() -> None:
    text = _text(quarto_fixture(), numbered=True)

    assert "](fund_qmd_files/" in text and "plotly" not in text and "<svg" not in text
    assert "```{python}" not in text  # no executable cell


@pytest.mark.parametrize("charts", ["interactive", "interactive-cdn"])
def test_interactive_charts_are_refused_for_a_qmd_and_the_message_names_html(
    tmp_path: Path, charts: str
) -> None:
    with pytest.raises(ValueError, match=r"Write\s+\.html for interactive charts"):
        write_report(quarto_fixture(), tmp_path / "f.qmd", charts=charts)
    assert not (tmp_path / "f.qmd").exists()


def test_write_report_writes_the_qmd_and_its_chart_files(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    path = write_report(
        quarto_fixture(), tmp_path / "fund.qmd", options=ReportOptions(numbered=True)
    )

    assert path.read_text(encoding="utf-8").startswith('---\ntitle: "Golden fund"')
    names = sorted(item.name for item in (tmp_path / "fund_qmd_files").iterdir())
    assert names == [
        "01-growth-of-1.svg",
        "02-calendar-years.svg",
        "03-side-by-side-drawdown.svg",
        "04-views-growth-of-1.svg",
    ]
    assert not (tmp_path / "fund_qmd_files" / "_brand.yml").exists()  # no brand file by default
    assert "brand:" not in path.read_text(encoding="utf-8")  # and no brand key


def test_a_qmd_with_the_flavour_quarto_on_md_is_quarto_text(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    path = write_report(
        quarto_fixture(), tmp_path / "fund.md", options=ReportOptions(flavour="quarto")
    )

    assert path.read_text(encoding="utf-8").startswith("---\n")
    assert (tmp_path / "fund_md_files" / "01-growth-of-1.svg").is_file()


def test_a_theme_other_than_the_default_writes_brand_yml_in_the_chart_folder(
    tmp_path: Path,
) -> None:
    pytest.importorskip("pygal")
    options = ReportOptions(
        accent="#0b3d91",
        colours=("#0b3d91", "#c8102e", "#6b7280"),
        font="Georgia, serif",
        logo=str(LOGO),
    )
    path = write_report(quarto_fixture(), tmp_path / "fund.qmd", options=options)

    folder = tmp_path / "fund_qmd_files"
    assert (folder / "_brand.yml").read_text(encoding="utf-8") == (
        GOLDEN / "quarto.brand.yml"
    ).read_text(encoding="utf-8")
    assert (folder / "logo.svg").read_bytes() == LOGO.read_bytes()
    assert not (tmp_path / "_brand.yml").exists()  # never at the directory level
    assert 'brand: "fund_qmd_files/_brand.yml"\n---' in path.read_text(encoding="utf-8")


def test_the_default_palette_is_not_a_theme() -> None:
    from quant_toolbox.report._output import _differs_from_default

    assert not _differs_from_default(ReportOptions(colours=COLOURS))
    assert _differs_from_default(ReportOptions(font="Georgia, serif"))
    assert _differs_from_default(ReportOptions(logo=str(LOGO)))


def test_a_deck_is_written_as_a_qmd(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    path = write_report(
        quarto_fixture(), tmp_path / "deck.qmd", options=ReportOptions(layout="slides")
    )

    assert "format: revealjs" in path.read_text(encoding="utf-8")


def test_render_markdown_refuses_quarto_text_because_it_writes_no_chart_files() -> None:
    from quant_toolbox.report import render_markdown

    with pytest.raises(ValueError, match="use write_report"):
        render_markdown(quarto_fixture(), options=ReportOptions(flavour="quarto"))


def test_a_markdown_file_with_the_quarto_flavour_may_be_a_deck(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    path = write_report(
        quarto_fixture(),
        tmp_path / "deck.md",
        options=ReportOptions(flavour="quarto", layout="slides"),
    )

    assert "format: revealjs" in path.read_text(encoding="utf-8")


def test_markup_in_a_title_line_cell_or_source_is_escaped_in_markdown_and_quarto() -> None:
    import re

    from quant_toolbox.report import render_markdown

    hostile = "<b>x</b> & y"
    document = Document(
        hostile,
        subtitle=hostile,
        blocks=[
            TextBlock(hostile, [hostile]),
            CalloutBlock("Callout <i>only</i> & y", [hostile], level="warning"),
            TableBlock(hostile, [Column("Name", "text"), Column("Fund")], [[hostile, 0.1]]),
            GroupBlock(hostile, [TextBlock(hostile, [hostile])], arrange="tabs"),
        ],
        footer=hostile,
        sources=(hostile,),
        author=hostile,
    )
    for text in (render_markdown(document), _text(document)):
        assert "<b>" not in text and "</b>" not in text
        assert not re.search(r"(?<!\\)[<&]", text)  # no raw tag or entity, only escaped ones
    assert r"\<b\>x\</b\> \& y" in render_markdown(document)
    # A callout title with markup is the body's first heading, not a title attribute: Quarto reads
    # an attribute as raw HTML.
    qmd = _text(document)
    start = qmd.index("::: {.callout-warning}")
    heading = qmd.index("## Callout " + r"\<i\>only\</i\> \& y")
    assert start < heading < qmd.index(":::", start + len("::: {.callout-warning}"))
    assert "title=" not in qmd
    plain = Document("Plain", blocks=[CalloutBlock("Plain title", ["One."])])
    assert '{.callout-warning title="Plain title"}' in _text(plain)


def test_a_missing_logo_refuses_the_report_and_leaves_the_folder_alone(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    stale = tmp_path / "fund_qmd_files"
    stale.mkdir()
    (stale / "old.svg").write_text("<svg/>", encoding="utf-8")
    options = ReportOptions(logo=str(tmp_path / "missing.svg"))

    with pytest.raises(ValueError, match="is not a file"):
        write_report(quarto_fixture(), tmp_path / "fund.qmd", options=options)
    assert not (tmp_path / "fund.qmd").exists()
    assert (stale / "old.svg").is_file()  # checked before anything was removed or written


def test_a_qmd_with_no_chart_and_no_brand_has_no_folder(tmp_path: Path) -> None:
    stale = tmp_path / "t_qmd_files"
    stale.mkdir()
    write_report(Document("Text", blocks=[TextBlock("Notes", ["One."])]), tmp_path / "t.qmd")

    assert not stale.exists()
    assert (tmp_path / "t.qmd").is_file()


def test_a_deck_puts_its_sources_on_the_last_slide_not_on_an_untitled_one() -> None:
    text = _text(quarto_fixture(), layout="slides")
    front_end = text.index("\n---\n", 4) + len("\n---\n")

    assert text[front_end : text.index("## ")].strip() == ""  # nothing before the first slide
    assert text.rindex("\n## ") < text.index("_Sources:") < text.index("Past performance")


def test_a_deck_with_no_blocks_still_shows_its_sources_and_footer() -> None:
    document = Document("Empty deck", footer="Past performance.", sources=("administrator",))
    text = _text(document, layout="slides")
    front_end = text.index("\n---\n", 4) + len("\n---\n")

    assert "## " not in text
    assert text[front_end:].split() == ["_Sources:", "administrator._", "Past", "performance."]


def test_links_images_and_backslashes_in_text_are_literal_in_markdown_and_quarto() -> None:
    from quant_toolbox.report import render_markdown

    hostile = r"[x](javascript:alert(1)) ![a](http://evil/x.png) C:\data"
    document = Document(
        hostile,
        subtitle=hostile,
        blocks=[
            TextBlock(hostile, [hostile]),
            CalloutBlock(hostile, [hostile], level="warning"),
            TableBlock(hostile, [Column("Name", "text"), Column("Fund")], [[hostile, 0.1]]),
        ],
        footer=hostile,
        sources=(hostile,),
        author=hostile,
    )
    escaped = r"\[x\](javascript:alert(1)) !\[a\](http://evil/x.png) C:\\data"
    for text in (render_markdown(document), _text(document)):
        assert escaped in text
        assert "[x](javascript" not in text and "![a](http" not in text


def test_a_deck_is_written_as_a_md_only_with_the_quarto_flavour(tmp_path: Path) -> None:
    pytest.importorskip("pygal")
    path = write_report(
        quarto_fixture(),
        tmp_path / "deck.md",
        options=ReportOptions(layout="slides", flavour="quarto"),
    )
    assert "format: revealjs" in path.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match=r"\.md is not one"):  # a plain .md is no deck
        write_report(
            quarto_fixture(), tmp_path / "plain.md", options=ReportOptions(layout="slides")
        )
