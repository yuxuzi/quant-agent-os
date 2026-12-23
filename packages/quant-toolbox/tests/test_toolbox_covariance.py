"""Known answers for the covariance estimators to combine (1.1 plan, B4): sample, shrink, blend."""

import warnings
from typing import get_type_hints

import numpy as np
import pytest

from quant_toolbox.risk import (
    blend_covariance,
    ewma_covariance,
    sample_covariance,
    shrink_covariance,
)


def test_sample_covariance_is_annualised_with_one_degree_of_freedom() -> None:
    # x = 1, 2, 3 and y = 2, 4, 7: var x = 1, cov = 5 / 2, var y = (12.667) / 2 = 19 / 3.
    returns = np.array([[1.0, 2.0], [2.0, 4.0], [3.0, 7.0]])

    covariance = sample_covariance(returns, 252)

    expected = 252 * np.array([[1.0, 2.5], [2.5, 19 / 3]])
    np.testing.assert_allclose(covariance, expected, rtol=1e-12)


def test_a_single_asset_gives_a_one_by_one_matrix() -> None:
    covariance = sample_covariance(np.array([[0.1], [-0.1], [0.3]]), 12)

    assert covariance.shape == (1, 1)
    assert covariance[0, 0] == pytest.approx(12 * np.var([0.1, -0.1, 0.3], ddof=1))


def test_sample_covariance_refuses_too_few_bars_and_missing_returns() -> None:
    with pytest.raises(ValueError, match="at least two bars"):
        sample_covariance(np.array([[0.1, 0.2]]), 52)
    with pytest.raises(ValueError, match="missing or infinite"):
        sample_covariance(np.array([[0.1, 0.2], [np.nan, 0.1]]), 52)
    with pytest.raises(ValueError, match="bars a year"):
        sample_covariance(np.array([[0.1], [0.2]]), 0)


def test_shrinking_to_the_diagonal_keeps_the_variances_and_drops_the_covariances() -> None:
    covariance = np.array([[1.0, 0.5], [0.5, 4.0]])

    none = shrink_covariance(covariance, "diagonal", intensity=0.0)
    half = shrink_covariance(covariance, "diagonal", intensity=0.5)
    full = shrink_covariance(covariance, "diagonal", intensity=1.0)

    np.testing.assert_array_equal(none, covariance)
    np.testing.assert_allclose(half, [[1.0, 0.25], [0.25, 4.0]])
    np.testing.assert_allclose(full, [[1.0, 0.0], [0.0, 4.0]])


def test_constant_correlation_shrinks_each_correlation_toward_their_mean() -> None:
    # Volatilities 1, 2, 3 and correlations 0.25 (assets 0 and 1), 0 and 0: their mean over the six
    # off-diagonal entries is 1 / 12, so the target has correlation 1 / 12 everywhere.
    covariance = np.array([[1.0, 0.5, 0.0], [0.5, 4.0, 0.0], [0.0, 0.0, 9.0]])

    shrunk = shrink_covariance(covariance, intensity=0.5)

    np.testing.assert_allclose(
        shrunk,
        [[1.0, 1 / 3, 0.125], [1 / 3, 4.0, 0.25], [0.125, 0.25, 9.0]],
        rtol=1e-12,
    )
    np.testing.assert_allclose(np.diag(shrunk), np.diag(covariance))  # variances are kept


def test_constant_correlation_with_two_assets_has_nothing_to_shrink() -> None:
    # With two assets the one correlation is its own mean, so the target is the matrix itself.
    covariance = np.array([[1.0, 0.2], [0.2, 4.0]])

    np.testing.assert_allclose(shrink_covariance(covariance, intensity=0.7), covariance)


def test_shrinking_refuses_a_bad_target_intensity_or_flat_asset() -> None:
    covariance = np.array([[1.0, 0.0], [0.0, 4.0]])
    with pytest.raises(ValueError, match="target must be one of"):
        shrink_covariance(covariance, "identity", intensity=0.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="from 0 to 1"):
        shrink_covariance(covariance, intensity=1.5)
    with pytest.raises(ValueError, match="variance above zero"):
        shrink_covariance(np.array([[0.0, 0.0], [0.0, 4.0]]), intensity=0.5)
    with pytest.raises(ValueError, match="square matrix"):
        shrink_covariance(np.zeros((2, 3)), intensity=0.5)
    with pytest.raises(ValueError, match="symmetric"):
        shrink_covariance(np.array([[1.0, 0.5], [0.0, 1.0]]), intensity=0.5)


def test_blending_weights_matrices_that_sum_to_one() -> None:
    identity = np.eye(2)
    triple = 3.0 * np.eye(2)

    np.testing.assert_allclose(blend_covariance([identity, triple], [0.5, 0.5]), 2.0 * np.eye(2))
    np.testing.assert_allclose(blend_covariance([identity, triple], [1.0, 0.0]), identity)


def test_a_blend_of_real_estimators_is_the_weighted_sum() -> None:
    rng = np.random.default_rng(7)
    weekly = rng.normal(0.0, 0.02, size=(60, 3))
    daily = rng.normal(0.0, 0.01, size=(300, 3))
    sample = sample_covariance(weekly, 52)
    ewma = ewma_covariance(daily, 252, halflife=63)

    blended = blend_covariance([sample, ewma], [0.6, 0.4])

    np.testing.assert_array_equal(blended, 0.6 * sample + 0.4 * ewma)


def test_blending_refuses_mismatched_or_unnormalised_inputs() -> None:
    matrix = np.eye(2)
    with pytest.raises(ValueError, match="sum to one"):
        blend_covariance([matrix, matrix], [0.5, 0.6])
    with pytest.raises(ValueError, match="one weight per matrix"):
        blend_covariance([matrix, matrix], [1.0])
    with pytest.raises(ValueError, match="same size"):
        blend_covariance([matrix, np.eye(3)], [0.5, 0.5])
    with pytest.raises(ValueError, match="at least one matrix"):
        blend_covariance([], [])
    with pytest.raises(ValueError, match="finite"):
        blend_covariance([matrix, matrix], [np.nan, 1.0])


def test_periods_per_year_is_typed_as_a_number_so_five_day_annualising_checks() -> None:
    # BA-27 of the first customer round: 252 / 5 = 50.4 bars a year is a valid annualisation, so a
    # static check must accept it without a type-ignore, as the runtime does.
    hints = get_type_hints(sample_covariance)
    ewma_hints = get_type_hints(ewma_covariance)
    periods = 252 / 5
    returns = np.array([[1.0, 2.0], [2.0, 4.0], [3.0, 7.0]])

    assert hints["periods_per_year"] is float
    assert ewma_hints["periods_per_year"] is float
    expected = 50.4 * np.cov(returns, rowvar=False)
    np.testing.assert_allclose(sample_covariance(returns, periods), expected, rtol=1e-12)


def test_ewma_names_the_missing_returns_it_reads_as_zero() -> None:
    # BA-21 of the first customer round: a NaN return was read as a zero, so a missing day became a
    # flat day in the EWMA half of a blend, with no message. The documented convention stays (a
    # missing return counts as 0), and a warning now says how many were so read.
    returns = np.array([[0.1, 0.2], [np.nan, 0.1], [0.3, -0.1]])
    filled = np.array([[0.1, 0.2], [0.0, 0.1], [0.3, -0.1]])

    with pytest.warns(UserWarning, match=r"read 1 missing or infinite return\(s\) as 0"):
        got = ewma_covariance(returns, 252, decay=0.94)
    np.testing.assert_array_equal(got, ewma_covariance(filled, 252, decay=0.94))
    with pytest.warns(UserWarning, match="read 1 missing"):
        ewma_covariance(np.array([0.1, np.inf, 0.2]), 252, decay=0.94)


def test_ewma_of_complete_returns_gives_no_warning_and_the_same_result() -> None:
    returns = np.array([[0.1, 0.2], [0.0, 0.1], [0.3, -0.1]])
    weights = 0.94 ** np.array([2.0, 1.0, 0.0])
    weights /= weights.sum()

    expected = 252 * (returns * weights[:, None]).T @ returns
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        got = ewma_covariance(returns, 252)
    np.testing.assert_allclose(got, expected, rtol=1e-12)
