"""examples/mock-funds/census: each vendor pair's second file is long, parses, and differs from its
fund's own returns only where its known answers say it does: the planted causes, the five real
breaks, and nothing else. Offline.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import census_build  # type: ignore[import-not-found]  # noqa: E402

PAIRS = [spec for spec in census_build.load_funds() if "vendor_pair" in spec.quirks]
PLAN = census_build.vendor_plan()
TOLERANCE = 1e-7  # written to eight decimals; the known answers round the same way


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """All 125 census funds, built once under a temporary directory."""
    root = tmp_path_factory.mktemp("census_vendor")
    census_build.build(root)
    return root


def _rows(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


def _answers(root: Path, slug: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((root / slug / "known_answers.json").read_text())
    return loaded["vendor_pair"]


def _ours(root: Path, slug: str) -> tuple[list[str], list[str], dict[tuple[str, str], str]]:
    """The fund's own returns file: its dates in order, its assets, and each cell's text."""
    rows = _rows(root / slug / f"{slug}_returns.csv")
    assets = rows[0][1:]
    dates = [row[0] for row in rows[1:]]
    cells = {(row[0], asset): row[i + 1] for row in rows[1:] for i, asset in enumerate(assets)}
    return dates, assets, cells


def _asset(vendor_id: str, style: str) -> str:
    """The fund's own id for one of the vendor's renamed ids."""
    return vendor_id.removesuffix(" US Equity") if style == "suffix" else vendor_id[1:]


def _stamp_to_source(dates: list[str], planted: list[str]) -> dict[str, str]:
    """Each vendor date (as the vendor stamps it) mapped to the fund's own date it carries."""
    mapping: dict[str, str] = {}
    for index, date in enumerate(dates):
        if "one_day_lag" in planted:
            if index + 1 < len(dates):
                mapping[dates[index + 1]] = date
        elif "month_start_dates" in planted:
            mapping[f"{date[:7]}-01"] = date
        else:
            mapping[date] = date
    return mapping


def test_there_are_35_vendor_pairs_each_with_five_breaks(built: Path) -> None:
    assert len(PAIRS) == 35
    assert sorted(PLAN) == sorted(spec.slug for spec in PAIRS)
    for spec in PAIRS:
        answers = _answers(built, spec.slug)
        assert len(answers["breaks"]) == census_build.VENDOR_BREAKS, spec.slug
        assert (built / spec.slug / answers["file"]).is_file()
        assert answers["planted"] == list(PLAN[spec.slug]), spec.slug


def test_each_vendor_file_is_long_and_parses(built: Path) -> None:
    for spec in PAIRS:
        rows = _rows(built / spec.slug / f"{spec.slug}_vendor_returns.csv")
        assert rows[0] == ["date", "id", "value"], spec.slug
        body = rows[1:]
        assert body and all(len(row) == 3 for row in body), spec.slug
        for row in body:
            if row[2]:
                float(row[2])  # a blank, or a number
        dates, assets, _ = _ours(built, spec.slug)
        lag = 1 if _answers(built, spec.slug).get("one_day_lag") else 0
        ids = {row[1] for row in body}
        assert len(ids) == len(assets), spec.slug
        assert ids.isdisjoint(assets), f"{spec.slug}: the ids were not renamed"
        assert len(body) >= (len(dates) - lag) * len(assets), f"{spec.slug}: not long"


def test_each_break_is_a_real_cell_of_both_files_with_the_planted_size(built: Path) -> None:
    for spec in PAIRS:
        answers = _answers(built, spec.slug)
        _, _, ours = _ours(built, spec.slug)
        body = _rows(built / spec.slug / answers["file"])[1:]
        vendor = {(row[0], row[1]): row[2] for row in body}
        scale = census_build.VENDOR_SCALE if "percent_units" in answers["planted"] else 1.0
        cells = set()
        for hit in answers["breaks"]:
            key = (hit["date"], hit["asset"])
            assert key not in cells, f"{spec.slug}: a break cell is planted twice"
            cells.add(key)
            assert float(ours[key]) == pytest.approx(hit["ours"], abs=TOLERANCE), spec.slug
            written = float(vendor[(hit["vendor_date"], hit["vendor_id"])])
            assert written == pytest.approx(hit["vendor"], abs=TOLERANCE), spec.slug
            assert written - hit["ours"] * scale == pytest.approx(
                hit["delta"] * scale, abs=TOLERANCE * 10
            ), spec.slug
            assert abs(hit["delta"]) >= 0.05, spec.slug


def test_every_systematic_difference_is_planted_at_several_pairs(built: Path) -> None:
    for cause in census_build.VENDOR_CAUSES:
        pairs = [s.slug for s in PAIRS if cause in _answers(built, s.slug)["planted"]]
        assert len(pairs) >= 5, (cause, pairs)


def test_every_cell_differs_from_the_fund_only_as_planted(built: Path) -> None:
    """The census round's ground truth: outside the planted causes and breaks, the files agree."""
    for spec in PAIRS:
        answers = _answers(built, spec.slug)
        planted = answers["planted"]
        dates, _, ours = _ours(built, spec.slug)
        scale = census_build.VENDOR_SCALE if "percent_units" in planted else 1.0
        stamp_source = _stamp_to_source(dates, planted)
        breaks = {(hit["vendor_date"], hit["vendor_id"]) for hit in answers["breaks"]}
        restated = answers["restated_date"]["date"] if "restated_date" in planted else None
        zeros = "zeros_for_blanks" in planted
        style = answers["renames"]["style"]
        for date, vendor_id, text in _rows(built / spec.slug / answers["file"])[1:]:
            if (date, vendor_id) in breaks or date == restated:
                continue
            asset = _asset(vendor_id, style)
            assert date in stamp_source, (spec.slug, date)
            ours_text = ours[(stamp_source[date], asset)]
            if ours_text == "":
                assert text == ("0.00000000" if zeros else ""), (spec.slug, date, vendor_id)
            else:
                assert text != "", (spec.slug, date, vendor_id)
                assert float(text) == pytest.approx(float(ours_text) * scale, abs=TOLERANCE), (
                    spec.slug,
                    date,
                    vendor_id,
                )


def test_restated_dates_are_posted_twice_and_the_restatement_comes_last(built: Path) -> None:
    restated = [s for s in PAIRS if "restated_date" in _answers(built, s.slug)["planted"]]
    assert restated
    for spec in restated:
        answers = _answers(built, spec.slug)
        planted = answers["planted"]
        scale = census_build.VENDOR_SCALE if "percent_units" in planted else 1.0
        dates, _, ours = _ours(built, spec.slug)
        stamp_source = _stamp_to_source(dates, planted)
        style = answers["renames"]["style"]
        postings: dict[str, list[str]] = {}
        for date, vendor_id, text in _rows(built / spec.slug / answers["file"])[1:]:
            if date == answers["restated_date"]["date"]:
                postings.setdefault(vendor_id, []).append(text)
        assert postings, spec.slug
        for vendor_id, texts in postings.items():
            assert len(texts) == 2, (spec.slug, vendor_id)
            first, last = texts
            # A blank in the fund's file has no return to restate; it is written as it always is.
            if ours[(stamp_source[answers["restated_date"]["date"]], _asset(vendor_id, style))]:
                offset = answers["restated_date"]["first_posting_offset"] * scale
                assert float(first) - float(last) == pytest.approx(offset, abs=TOLERANCE)


def test_month_start_dates_only_where_the_fund_is_monthly(built: Path) -> None:
    for spec in PAIRS:
        answers = _answers(built, spec.slug)
        dates = {row[0] for row in _rows(built / spec.slug / answers["file"])[1:]}
        if "month_start_dates" in answers["planted"]:
            assert spec.frequency == "M", spec.slug
            assert all(date.endswith("-01") for date in dates), spec.slug
        elif spec.frequency == "M":
            assert not all(date.endswith("-01") for date in dates), spec.slug


def test_a_one_day_lag_only_where_the_fund_is_daily(built: Path) -> None:
    for spec in PAIRS:
        answers = _answers(built, spec.slug)
        if "one_day_lag" in answers["planted"]:
            assert spec.frequency in ("D", "D365"), spec.slug
            ours_dates, _, _ = _ours(built, spec.slug)
            stamps = sorted({row[0] for row in _rows(built / spec.slug / answers["file"])[1:]})
            assert stamps[0] == ours_dates[1], spec.slug
