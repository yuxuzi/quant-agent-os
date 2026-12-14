"""`quality.frame.compare` causes (compare plan step C3): each cause found on a planted pair, a near
miss per cause that must not be named, none on noise inside the tolerance, normalize=True applying
only the scale, sign, and lag causes that explain at least 95% of a column's cells, and probable
renames named and never applied.

The tests that need pandas skip without it, as the other frame tests do.
"""

from __future__ import annotations

import numpy as np
import pytest

from quant_toolbox.quality import frame as qf
from quant_toolbox.quality.frame import Cause


def pandas() -> object:
    """pandas, or a skip when the test environment has none."""
    return pytest.importorskip("pandas")


def base(pd: object, rng: np.random.Generator, rows: int = 60, columns: int = 3) -> object:
    """A wide frame of normal values, one column per asset, over business days."""
    index = pd.bdate_range("2026-01-05", periods=rows)  # type: ignore[attr-defined]
    names = [f"S{i}" for i in range(columns)]
    return pd.DataFrame(  # type: ignore[attr-defined]
        rng.normal(0.0, 1.0, size=(rows, columns)), index=index, columns=names
    )


def named(c: object, kind: str) -> list[Cause]:
    """The causes of one kind on a comparison."""
    return [cause for cause in c.causes if cause.kind == kind]  # type: ignore[attr-defined]


def test_scale_percent_against_fractions_is_named_and_normalize_applies() -> None:
    pd = pandas()
    rng = np.random.default_rng(1)
    left = base(pd, rng)
    right = left * 100.0
    c = qf.compare(left, right)
    found = named(c, "scale")
    assert sorted(cause.column for cause in found) == ["S0", "S1", "S2"]
    assert all(cause.text == "right is left x 100: percent against fractions" for cause in found)
    assert all(cause.share == pytest.approx(1.0) and not cause.applied for cause in found)
    normal = qf.compare(left, right, normalize=True)
    assert set(normal.kinds.to_numpy().ravel()) == {"equal"}
    assert all(cause.applied for cause in named(normal, "scale"))
    # One cause in three columns is one cause: the headline counts kinds of difference.
    assert normal.headline() == "180 of 180 cells agree; 1 cause; 0 breaks in 0 columns"


@pytest.mark.parametrize(
    ("factor", "text"),
    [
        (0.01, "right is left x 0.01: fractions against percent"),
        (10000.0, "right is left x 10000: a scale difference"),
    ],
)
def test_other_scale_factors_are_named(factor: float, text: str) -> None:
    pd = pandas()
    left = base(pd, np.random.default_rng(2), columns=1)
    c = qf.compare(left, left * factor, normalize=True)
    found = named(c, "scale")
    assert [cause.text for cause in found] == [text]
    assert found[0].applied
    assert set(c.kinds.to_numpy().ravel()) == {"equal"}


def test_sign_flip_is_named_and_normalize_applies() -> None:
    pd = pandas()
    left = base(pd, np.random.default_rng(3))
    right = -left
    c = qf.compare(left, right)
    found = named(c, "sign")
    assert len(found) == 3
    assert found[0].text == "right is left with the sign flipped"
    normal = qf.compare(left, right, normalize=True)
    assert set(normal.kinds.to_numpy().ravel()) == {"equal"}


def test_lag_right_one_period_behind_is_named() -> None:
    pd = pandas()
    left = base(pd, np.random.default_rng(4), columns=1)
    right = left.shift(1)  # right on each date is left's value from the date before
    c = qf.compare(left, right, normalize=True)
    found = named(c, "lag")
    assert len(found) == 1
    assert found[0].text.startswith("right lags left by 1 period")
    assert found[0].applied
    # The first date has no value on the right, so it stays missing. The last has no next value
    # to move in (normalize reads the right side one date later), so it is left out, with a note;
    # the rest agree.
    assert set(c.kinds.iloc[1:].to_numpy().ravel()) == {"equal"}
    assert c.kinds.index[-1] == left.index[-2]
    assert any(note.startswith("left out: ") for note in c.structure.notes)


def test_lead_right_one_period_ahead_is_named() -> None:
    pd = pandas()
    left = base(pd, np.random.default_rng(5), columns=1)
    right = left.shift(-1)
    c = qf.compare(left, right)
    found = named(c, "lag")
    assert len(found) == 1
    assert found[0].text == "right leads left by 1 period"


def test_offset_is_named_with_its_size_and_is_never_applied() -> None:
    pd = pandas()
    left = base(pd, np.random.default_rng(6))
    right = left + 0.0013
    c = qf.compare(left, right, normalize=True)
    found = named(c, "offset")
    assert len(found) == 3
    assert found[0].text == "right is left + 0.0013: a fee, a spread, or a different basis"
    assert not any(cause.applied for cause in found)
    assert set(c.kinds.to_numpy().ravel()) == {"differ"}


def test_levels_against_returns_is_named_and_never_applied() -> None:
    pd = pandas()
    rng = np.random.default_rng(7)
    index = pd.bdate_range("2026-01-05", periods=60)  # type: ignore[attr-defined]
    levels = np.exp(np.cumsum(rng.normal(0.0, 0.01, size=60)))
    left = pd.DataFrame({"P": levels}, index=index)  # type: ignore[attr-defined]
    right = pd.DataFrame({"P": left["P"].pct_change()}, index=index)  # type: ignore[attr-defined]
    c = qf.compare(left, right, normalize=True)
    found = named(c, "levels")
    assert [cause.text for cause in found] == ["left holds levels, right holds returns"]
    assert not found[0].applied


def test_a_restated_date_is_named_once_for_every_column() -> None:
    pd = pandas()
    rng = np.random.default_rng(8)
    left = base(pd, rng, rows=60, columns=3)
    right = left.copy()
    right.iloc[30] = right.iloc[30] + 1.0  # every column restated on one date
    c = qf.compare(left, right, normalize=True)
    found = named(c, "restatement")
    assert len(found) == 1
    assert found[0].column is None and found[0].share == pytest.approx(1.0)
    assert str(left.index[30])[:10] in found[0].text
    assert "a restated date" in found[0].text
    assert not found[0].applied
    assert c.headline().startswith("177 of 180 cells agree; 1 cause; 3 breaks in 3 columns")


def test_noise_inside_the_tolerance_names_no_cause() -> None:
    pd = pandas()
    rng = np.random.default_rng(9)
    left = base(pd, rng)
    right = left + rng.normal(0.0, 1e-10, size=left.shape)
    c = qf.compare(left, right)
    assert c.causes == ()
    assert c.headline() == "180 of 180 cells agree; 0 breaks in 0 columns"
    assert c.cause_lines() == []


def test_normalize_applies_only_a_cause_that_explains_95_percent() -> None:
    pd = pandas()
    rng = np.random.default_rng(10)
    left = base(pd, rng, rows=100, columns=1)
    right = left.copy()
    scaled = np.arange(100) < 80  # 80% of the dates are in percent, the rest agree
    right.loc[scaled, "S0"] = left.loc[scaled, "S0"] * 100.0
    c = qf.compare(left, right, normalize=True)
    found = named(c, "scale")
    assert len(found) == 1
    assert found[0].share == pytest.approx(0.8)
    assert not found[0].applied
    assert int((c.kinds.to_numpy() != "equal").sum()) == 80


def test_a_scale_near_miss_is_not_named() -> None:
    pd = pandas()
    rng = np.random.default_rng(11)
    left = base(pd, rng, columns=1)
    # Right is 100 times left, but 5% noisy: the median ratio is 100, the values do not scale.
    noisy = left * 100.0 * (1.0 + rng.normal(0.0, 0.05, size=(60, 1)))
    assert named(qf.compare(left, noisy), "scale") == []
    # Right is 103 times left: the median ratio is outside 1% of 100.
    assert named(qf.compare(left, left * 103.0), "scale") == []


def test_a_sign_near_miss_is_not_named() -> None:
    pd = pandas()
    left = base(pd, np.random.default_rng(12), columns=1)
    assert named(qf.compare(left, -0.9 * left), "sign") == []
    assert named(qf.compare(left, -left + 0.01), "sign") == []


def test_a_lag_near_miss_is_not_named() -> None:
    pd = pandas()
    rng = np.random.default_rng(13)
    left = base(pd, rng, columns=1)
    right = left.shift(1)
    redo = rng.random(60) < 0.6  # only 40% of the dates follow the lag
    right.loc[redo, "S0"] = rng.normal(0.0, 1.0, size=int(redo.sum()))
    assert named(qf.compare(left, right), "lag") == []


def test_an_offset_near_miss_is_not_named() -> None:
    pd = pandas()
    rng = np.random.default_rng(14)
    left = base(pd, rng, rows=100, columns=1)
    right = left + 0.001
    off = np.arange(100) >= 90  # 90% of the dates share the offset, the rest do not
    right.loc[off, "S0"] = left.loc[off, "S0"] + rng.normal(0.0, 1.0, size=int(off.sum()))
    assert named(qf.compare(left, right), "offset") == []


def test_a_levels_near_miss_is_not_named() -> None:
    pd = pandas()
    rng = np.random.default_rng(15)
    index = pd.bdate_range("2026-01-05", periods=60)  # type: ignore[attr-defined]
    left = pd.DataFrame(  # type: ignore[attr-defined]
        {"P": np.exp(np.cumsum(rng.normal(0.0, 0.01, size=60)))}, index=index
    )
    right = pd.DataFrame(  # type: ignore[attr-defined]
        {"P": np.exp(np.cumsum(rng.normal(0.0, 0.01, size=60))) * 1.01}, index=index
    )
    assert named(qf.compare(left, right), "levels") == []


def test_a_restatement_near_miss_is_not_named() -> None:
    pd = pandas()
    rng = np.random.default_rng(16)
    left = base(pd, rng, rows=60, columns=3)
    two_of_three = left.copy()
    two_of_three.iloc[30, :2] += 1.0  # the third column does not restate
    assert named(qf.compare(left, two_of_three), "restatement") == []
    every_day = left + 1.0  # every column differs on every date: not a few dates
    assert named(qf.compare(left, every_day), "restatement") == []


def test_probable_renames_are_named_and_never_applied() -> None:
    pd = pandas()
    rng = np.random.default_rng(17)
    left = base(pd, rng, columns=2)
    right = left.rename(columns={"S0": "AAA.O", "S1": "BBB.O"})
    right = right.copy()
    right["ZZZ"] = rng.normal(0.0, 1.0, size=60)  # right only, unrelated to any left column
    c = qf.compare(left, right, normalize=True)
    assert c.structure.renames == (
        ("S0", "AAA.O", 1.0, 60),
        ("S1", "BBB.O", 1.0, 60),
    )
    assert any("probable rename: 'S0' looks like 'AAA.O'" in line for line in c.structure.lines())
    # The renames change nothing: both sides' columns are still only on one side.
    assert c.structure.columns_both == ()
    assert not any(cause.applied for cause in c.causes)


def test_an_unrelated_column_is_not_a_probable_rename() -> None:
    pd = pandas()
    rng = np.random.default_rng(18)
    left = base(pd, rng, columns=1)
    right = pd.DataFrame(  # type: ignore[attr-defined]
        {"OTHER": rng.normal(0.0, 1.0, size=60)}, index=left.index
    )
    assert qf.compare(left, right).structure.renames == ()


def test_causes_are_named_on_the_frame_and_read_back_in_display() -> None:
    pd = pandas()
    left = base(pd, np.random.default_rng(19), columns=1)
    c = qf.compare(left, -left)
    text = repr(c)
    assert "Causes:" in text and "right is left with the sign flipped" in text
    assert "(100% explained; named; normalize=True applies it)" in text
    page = c._repr_html_()
    assert "right is left with the sign flipped" in page


def test_two_unrelated_constant_columns_are_not_a_probable_rename() -> None:
    pd = pandas()
    index = pd.bdate_range("2026-01-05", periods=5)  # type: ignore[attr-defined]
    left = pd.DataFrame({"C": [1.0] * 5}, index=index)  # type: ignore[attr-defined]
    right = pd.DataFrame({"D": [1.0] * 5}, index=index)  # type: ignore[attr-defined]
    assert qf.compare(left, right).structure.renames == ()
