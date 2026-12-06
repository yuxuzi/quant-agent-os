"""Choosing a built-in report's sections by name: the default is every section in today's order,
a chosen list is drawn in the order given, an unknown or repeated name is refused, and the tiles
section is an optional tile table of numbers the section code already computed."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from quant_toolbox.data import demo_book, demo_returns
from quant_toolbox.report import Document, TableBlock, render_markdown, to_dict
from quant_toolbox.report._factsheet import FACTSHEET_SECTIONS, FACTSHEET_TILES, factsheet
from quant_toolbox.report._risk_report import RISK_REPORT_SECTIONS, risk_report
from quant_toolbox.report._tear_sheet import TEAR_SHEET_SECTIONS, tear_sheet

GOLDEN = Path(__file__).parent / "golden" / "reports"


def _fund() -> tuple[list[dt.date], list[float], list[float]]:
    table = demo_returns()
    return table.dates, table.column("Macro"), table.column("Index")


def _titles(document: Document) -> list[str]:
    return [block.title for block in document.blocks]


def _dump(document: Document) -> str:
    return json.dumps(to_dict(document), sort_keys=True)


def test_the_default_is_every_section_in_order() -> None:
    dates, fund, index = _fund()
    default = tear_sheet(dates, fund, 252, name="Macro", benchmark=index)
    listed = tear_sheet(
        dates, fund, 252, name="Macro", benchmark=index, sections=TEAR_SHEET_SECTIONS
    )

    assert _dump(default) == _dump(listed)
    assert _titles(default)[:3] == ["Headline metrics", "Returns by horizon", "Against Benchmark"]
    assert _titles(default)[-1] == "Data notes and conventions"


def test_a_chosen_list_is_drawn_in_the_order_given() -> None:
    dates, fund, index = _fund()
    document = tear_sheet(
        dates, fund, 252, name="Macro", benchmark=index, sections=("equity", "headline")
    )

    assert _titles(document) == ["Growth of 1", "Headline metrics"]


def test_a_section_with_no_data_is_left_out() -> None:
    dates, fund, _ = _fund()
    document = tear_sheet(dates, fund, 252, name="Macro", sections=("benchmark", "headline"))

    assert _titles(document) == ["Headline metrics"]


def test_tiles_are_an_optional_tile_table_of_the_headline_numbers() -> None:
    dates, fund, index = _fund()
    document = tear_sheet(
        dates, fund, 252, name="Macro", benchmark=index, sections=("tiles", "headline")
    )

    tiles, headline = document.blocks
    assert isinstance(tiles, TableBlock) and tiles.display == "tiles"
    assert len(tiles.columns) == 4 and len(tiles.rows) == 1
    headline_values = {row[0]: row[1] for row in headline.rows}  # type: ignore[attr-defined]
    for column, value in zip(tiles.columns, tiles.rows[0], strict=True):
        assert headline_values[column.name] == value
    assert "tiles" not in TEAR_SHEET_SECTIONS  # the default has no tiles


def test_an_unknown_section_is_refused_and_the_message_lists_the_valid_ones() -> None:
    dates, fund, _ = _fund()

    with pytest.raises(ValueError) as refused:
        tear_sheet(dates, fund, 252, sections=("headline", "rollng"))

    message = str(refused.value)
    assert "'rollng'" in message and "rolling" in message and "tiles" in message


def test_a_string_or_a_repeated_section_is_refused() -> None:
    dates, fund, _ = _fund()

    with pytest.raises(ValueError, match="not the string 'headline'"):
        tear_sheet(dates, fund, 252, sections="headline")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="repeated: headline"):
        tear_sheet(dates, fund, 252, sections=("headline", "headline"))


def test_the_factsheet_sections_and_their_tiles() -> None:
    dates, fund, index = _fund()
    default = factsheet(dates, fund, 252, name="Macro", benchmark=index)
    listed = factsheet(dates, fund, 252, name="Macro", benchmark=index, sections=FACTSHEET_SECTIONS)

    assert _dump(default) == _dump(listed)
    with pytest.raises(ValueError, match=r"use one or more of .*tiles"):
        factsheet(dates, fund, 252, sections=("returns", "bogus"))
    tiled = factsheet(dates, fund, 252, name="Macro", sections=("tiles", "returns"))
    tiles, returns = tiled.blocks
    assert isinstance(tiles, TableBlock) and tiles.display == "tiles"
    assert isinstance(returns, TableBlock)
    present = [column.name for column in returns.columns]
    assert [column.name for column in tiles.columns] == [
        name for name in FACTSHEET_TILES if name in present
    ]


def _book_inputs() -> dict[str, object]:
    positions, prices, groups = demo_book(count=300)
    returns = prices.values[1:] / prices.values[:-1] - 1.0
    index = {name: column for column, name in enumerate(prices.columns)}
    return {
        "weights": {
            name: float(positions.values[-1, column])
            for column, name in enumerate(positions.columns)
        },
        "dates": prices.dates[1:],
        "asset_returns": {name: returns[:, index[name]] for name in positions.columns},
        "periods_per_year": 252,
        "groups": groups,
    }


def test_the_risk_report_sections_are_chosen_by_name() -> None:
    inputs = _book_inputs()
    default = risk_report(**inputs)  # type: ignore[arg-type]
    listed = risk_report(**inputs, sections=RISK_REPORT_SECTIONS)  # type: ignore[arg-type]
    chosen = risk_report(**inputs, sections=("stress", "exposure"))  # type: ignore[arg-type]

    assert _dump(default) == _dump(listed)
    assert _titles(chosen) == [_titles(default)[i] for i in (4, 0)]  # stress, then exposure
    with pytest.raises(ValueError, match="Unknown risk report section"):
        risk_report(**inputs, sections=("nope",))  # type: ignore[arg-type]


def test_a_tear_sheet_with_chosen_sections_is_unchanged() -> None:
    dates, fund, index = _fund()
    document = tear_sheet(
        dates,
        fund,
        252,
        name="Macro",
        benchmark=index,
        sections=("tiles", "headline", "drawdowns"),
        backend="numpy",  # the footer names the backend, so the golden fixes it
    )

    assert render_markdown(document) == (GOLDEN / "sections.md").read_text("utf-8")
