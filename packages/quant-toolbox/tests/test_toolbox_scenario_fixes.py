"""Refusals and notes that the 1.0.4 toolbox scenarios found missing.

The scenarios are in examples/mock-funds/toolbox-scenarios.
"""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pytest

from quant_toolbox import cleaning, notify, performance, research, risk
from quant_toolbox.data import TableError, check_frequency
from quant_toolbox.data.model import to_wide

RETURNS = np.random.default_rng(4).normal(0.0005, 0.01, 300)


def test_unequal_series_name_their_lengths() -> None:
    with pytest.raises(ValueError, match="got 300 and 299"):
        performance.beta(RETURNS, RETURNS[:-1])
    with pytest.raises(ValueError, match="got 300 and 299"):
        performance.rolling_beta(RETURNS, RETURNS[:-1], 20)


def test_a_nan_sharpe_benchmark_is_undefined_not_zero() -> None:
    assert math.isnan(performance.probabilistic_sharpe_ratio(RETURNS, 252, math.nan))


def test_periods_per_year_that_is_not_a_number_is_named() -> None:
    dates = [dt.date(2024, 1, 5) + dt.timedelta(weeks=i) for i in range(10)]
    with pytest.raises(TypeError, match="periods_per_year must be a count"):
        check_frequency(dates, "fortnightly")  # type: ignore[arg-type]
    check_frequency(dates, np.int64(52))  # type: ignore[arg-type]  # numpy counts still pass


@pytest.mark.parametrize("cutoff", [0.0, 1.0, 1.5, 5.0])
def test_tail_cutoff_outside_zero_to_one_is_refused(cutoff: float) -> None:
    for call in (
        lambda: performance.value_at_risk(RETURNS, cutoff),
        lambda: performance.expected_shortfall(RETURNS, cutoff),
        lambda: risk.expected_shortfall_contributions(np.ones(1), RETURNS[:, None], cutoff),
    ):
        with pytest.raises(ValueError, match="cutoff must be between 0 and 1"):
            call()


def test_ewma_refuses_halflife_with_decay() -> None:
    panel = RETURNS.reshape(100, 3)
    with pytest.raises(ValueError, match="not both"):
        risk.ewma_covariance(panel, 252, halflife=20, decay=0.5)
    assert risk.ewma_covariance(panel, 252, halflife=20).shape == (3, 3)


def test_stress_needs_one_shock_per_weight() -> None:
    with pytest.raises(ValueError, match="4 weights and 3 shocks"):
        risk.stress_return(np.full(4, 0.25), np.array([-0.1, -0.2, 0.05]))


def test_annual_rate_at_or_below_minus_one_is_refused() -> None:
    with pytest.raises(ValueError, match="in percent"):
        risk.discount_factors([1.0], [1.0, 2.0], [-2.0, -2.0], compounding="annual")


def test_factor_returns_must_cover_the_asset_periods() -> None:
    rng = np.random.default_rng(2)
    assets = {"A": rng.normal(size=60).tolist()}
    with pytest.raises(ValueError, match="57 periods and the asset returns 60"):
        risk.factor_exposures({"A": 1.0}, assets, {"MKT": rng.normal(size=57).tolist()})


def test_purged_kfold_refuses_an_empty_training_fold() -> None:
    with pytest.raises(ValueError, match="no training bars"):
        research.purged_kfold_splits(100, 4, embargo=200)


def test_fix_refuses_an_unknown_step_by_name() -> None:
    raw = cleaning.load({"date": ["2024-01-02"], "nav": ["1.0"]})
    with pytest.raises(cleaning.CleaningError, match="Unknown step 'explode'"):
        cleaning.fix(raw, [cleaning.Fix("explode", "nav")])


def test_to_wide_duplicates_raise_table_error_pointing_at_as_of() -> None:
    columns = {"entity": ["A", "A"], "date": ["2024-01-01"] * 2, "value": [1.0, 2.0]}
    with pytest.raises(TableError, match="as_of"):
        to_wide(columns)


def test_notice_refuses_a_severity_that_is_not_one() -> None:
    with pytest.raises(notify.NoticeError, match="Severity"):
        notify.Notice("Bad", severity="urgent")  # type: ignore[arg-type]
