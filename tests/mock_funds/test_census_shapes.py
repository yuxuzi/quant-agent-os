"""examples/mock-funds/census: every census file's shape is read right, and each long copy of a
census file pivots back to its wide source.

The shapes come from the census's own spec: returns, NAV, and signal files are wide, a weights
file is wide unless its fund files weights as a column (a cross-section), and a holdings file is a
cross-section. A long copy is the same file melted to (date, id, value) rows. Offline.
"""

from __future__ import annotations

import csv
import io
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import census_build  # type: ignore[import-not-found]  # noqa: E402

pd = pytest.importorskip("pandas")

from quant_toolbox.data import percent_value  # noqa: E402
from quant_toolbox.quality import QualityError  # noqa: E402
from quant_toolbox.quality import frame as qf  # noqa: E402

SPECS = census_build.load_funds()
QUIRKS = {spec.slug: set(spec.quirks) for spec in SPECS}
HEADERS = ("date", "asset")  # the first cell of each census file's header row
# Each census file's shape, by kind of file; weights filed as a column are the exception.
EXPECTED = {"returns": "wide", "nav": "wide", "signal": "wide", "holdings": "cross_section"}


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """All 100 census funds, built once under a temporary directory."""
    root = tmp_path_factory.mktemp("census_shapes")
    census_build.build(root)
    return root


def read(path: Path) -> Any:
    """A census file as a loader reads it: title lines and the source footer are dropped, the
    dates are the index, and the values are not parsed (percent text stays text)."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = [row for row in csv.reader(handle) if any(row)]
    header = next(i for i, row in enumerate(rows) if row and row[0].strip() in HEADERS)
    width = len(rows[header])
    body = [row for row in rows[header:] if len(row) == width]
    text = io.StringIO()
    csv.writer(text).writerows(body)
    text.seek(0)
    return pd.read_csv(text, index_col=0)


def number(value: Any) -> float:
    """A census value as a fraction: percent text reads as its fraction, a number as itself."""
    if isinstance(value, str):
        fraction = percent_value(value.strip())
        return float(value) if fraction is None else fraction
    return float(value)


def _as_ns(frame: Any) -> Any:
    """The frame with its dates at nanosecond resolution, whatever pandas read them at."""
    frame = frame.copy()
    frame.index = pd.DatetimeIndex(frame.index.astype("datetime64[ns]"), name="date")
    return frame


def expected_shape(slug: str, kind: str) -> str:
    """The shape a census file of ``kind`` has, from the fund's own spec."""
    if kind == "weights":
        return "cross_section" if "weights_column" in QUIRKS[slug] else "wide"
    return EXPECTED[kind]


def files(built: Path) -> list[tuple[str, str, Path]]:
    """Every census file as (fund, kind, path)."""
    found = []
    for spec in SPECS:
        for path in sorted((built / spec.slug).glob(f"{spec.slug}_*.csv")):
            kind = path.stem.removeprefix(f"{spec.slug}_")
            if kind in {"returns", "nav", "weights", "signal", "holdings"}:
                found.append((spec.slug, kind, path))
    return found


def test_every_census_file_is_read_as_its_shape(built: Path) -> None:
    mismatches = []
    for slug, kind, path in files(built):
        reading = qf.shape(read(path))
        want = expected_shape(slug, kind)
        if reading.kind != want:
            mismatches.append(f"{path.name}: {reading.kind}, not {want} ({reading.reason})")
    assert not mismatches, "\n".join(mismatches)
    assert len(files(built)) >= 100 * 3  # returns, NAV, and weights for every fund


def test_weights_filed_as_a_column_name_the_asset_as_the_id(built: Path) -> None:
    column = [slug for slug in QUIRKS if "weights_column" in QUIRKS[slug]]
    assert column, "the census has funds that file weights as a column"
    for slug in column:
        reading = qf.shape(read(built / slug / f"{slug}_weights.csv"))
        assert (reading.kind, reading.id) == ("cross_section", "asset")


def test_each_long_copy_of_a_returns_file_pivots_back_to_its_wide_source(built: Path) -> None:
    for spec in SPECS:
        wide = read(built / spec.slug / f"{spec.slug}_returns.csv").astype(float)
        long = wide.reset_index().melt(id_vars=["date"], var_name="asset", value_name="value")
        reading = qf.shape(long)
        assert (reading.kind, reading.date, reading.id) == ("long", "date", "asset"), spec.slug
        pivoted = qf.to_wide(long, value="value")
        expected = wide.copy()
        expected.index = pd.DatetimeIndex(pd.to_datetime(wide.index), name="date")
        pd.testing.assert_frame_equal(
            pivoted.astype("float64").pipe(_as_ns),
            _as_ns(expected),
            check_names=False,
            check_freq=False,
            check_column_type=False,
        )
        assert pivoted.attrs["source_shape"] == "long"


def test_long_nav_of_percent_text_pivots_to_fractions(built: Path) -> None:
    funds = [
        slug
        for slug in QUIRKS
        if QUIRKS[slug] & {"percent_text", "paren_negatives"}
        and not QUIRKS[slug] & {"repeated_date", "restated_row"}
    ]
    assert funds, "the census has percent-text NAV files"
    for slug in funds:
        nav = read(built / slug / f"{slug}_nav.csv")
        nav = nav[nav.index != "Total"]  # drop_summary_rows removes the total, as a user would
        long = nav.reset_index().melt(id_vars=["date"], var_name="series", value_name="value")
        assert qf.shape(long).kind == "long", slug
        pivoted = qf.to_wide(long, value="value")
        expected = nav.map(number)
        assert pivoted.shape == expected.shape, slug
        assert pivoted.to_numpy() == pytest.approx(expected.to_numpy(), nan_ok=True), slug


def test_a_repeated_date_in_a_long_nav_is_refused_by_name_and_restatement_is_kept(
    built: Path,
) -> None:
    funds = [slug for slug in QUIRKS if QUIRKS[slug] & {"repeated_date", "restated_row"}]
    assert funds, "the census has NAV files that repeat a date"
    for slug in funds:
        nav = read(built / slug / f"{slug}_nav.csv")
        nav = nav[nav.index != "Total"]
        if pd.api.types.is_integer_dtype(
            nav.index
        ):  # Excel serial dates, converted as a user would
            nav.index = pd.to_datetime(nav.index, unit="D", origin="1899-12-30")
        long = nav.reset_index().melt(id_vars=["date"], var_name="series", value_name="value")
        with pytest.raises(QualityError, match="repeat"):
            qf.to_wide(long, value="value")
        last = qf.to_wide(long, value="value", duplicates="last")
        repeated = nav.index[nav.index.duplicated()][0]
        restated = number(nav.loc[repeated].iloc[-1]["fund"])  # type: ignore[index]
        assert last.loc[pd.Timestamp(repeated), "fund"] == pytest.approx(restated), slug
