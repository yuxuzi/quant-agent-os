"""Known answers for the signal building blocks (`quant_toolbox.signals`), by hand."""

import math

import numpy as np
import pytest

from quant_toolbox.signals import (
    bounded_response,
    crossover_signal,
    drift_weights,
    ewm_kernel,
    ewm_mean,
    ewm_zscore,
    hold_state,
    hysteresis,
    stochastic,
)


def column(values: list[float]) -> np.ndarray:
    return np.array(values, dtype=np.float64)[:, None]


def bools(values: list[int]) -> np.ndarray:
    return np.array(values, dtype=bool)[:, None]


# ewm_kernel and ewm_mean


def test_kernel_weights_decay_and_sum_to_one() -> None:
    # decay 2: 1, 1/2, 1/4 sum to 7/4, so 4/7, 2/7, 1/7.
    np.testing.assert_allclose(ewm_kernel(2.0, 3), [4 / 7, 2 / 7, 1 / 7], rtol=1e-12)


def test_ewm_mean_is_nan_until_a_full_window_and_weights_today_most() -> None:
    # kernel for decay 2, length 2: [2/3, 1/3], index 0 is today.
    # row 1: 2/3 * 2 + 1/3 * 1 = 5/3; row 2: 2/3 * 3 + 1/3 * 2 = 8/3.
    result = ewm_mean(column([1.0, 2.0, 3.0]), 2.0, 2)

    assert math.isnan(result[0, 0])
    np.testing.assert_allclose(result[1:, 0], [5 / 3, 8 / 3], rtol=1e-12)


def test_ewm_mean_is_nan_for_a_window_holding_a_missing_value() -> None:
    result = ewm_mean(column([1.0, math.nan, 3.0, 4.0]), 2.0, 2)

    # rows 1 and 2 hold the gap in their windows; row 3 is [3, 4].
    assert np.isnan(result[1:3, 0]).all()
    assert result[3, 0] == pytest.approx(2 / 3 * 4 + 1 / 3 * 3)


def test_ewm_mean_never_looks_ahead() -> None:
    base = np.arange(12, dtype=np.float64).reshape(6, 2)
    changed = base.copy()
    changed[4:] = 99.0

    early = ewm_mean(base, 3.0, 3)[:4]
    np.testing.assert_array_equal(early, ewm_mean(changed, 3.0, 3)[:4])


# crossover_signal


def test_crossover_is_the_difference_of_means_in_standard_errors() -> None:
    # Fast kernel [2/3, 1/3], slow kernel [4/7, 3/7]; the kernel difference is [2/21, -2/21], whose
    # reverse cumsum is [0, -2/21], norm 2/21. Row 1 difference: 2/3 * 0.5 - 4/7 * 0.5 = 1/21,
    # so the signal is (1/21) / (2/21) = 0.5 with vol 1 and 1 period a year.
    series = column([0.0, 0.5])

    result = crossover_signal(series, 2.0, 4.0, length=2, vol=1.0, periods_per_year=1.0)

    assert math.isnan(result[0, 0])
    assert result[1, 0] == pytest.approx(0.5, rel=1e-12)


def test_crossover_rejects_a_non_positive_volatility() -> None:
    with pytest.raises(ValueError, match="vol"):
        crossover_signal(column([0.0, 1.0]), 2.0, 4.0, length=2, vol=0.0)


# ewm_zscore


def test_zscore_uses_the_statistics_up_to_and_including_the_bar() -> None:
    # halflife 1: alpha 1/2. After 1: mean 1, variance 0. Then 3: mean 2, variance
    # 1/2 * (0 + 1/2 * 4) = 1, so z = (3 - 2) / 1 = 1. Then 2: mean stays 2, variance
    # 1/2 * 1 = 1/2, z = 0.
    result = ewm_zscore(column([1.0, 3.0, 2.0]), 1.0)

    assert math.isnan(result[0, 0])
    np.testing.assert_allclose(result[1:, 0], [1.0, 0.0], atol=1e-12)


def test_zscore_skips_a_missing_value_without_updating() -> None:
    # After 1: mean 1, variance 0. The gap leaves them alone. Then 3: mean 2, variance 1, z = 1.
    result = ewm_zscore(column([1.0, math.nan, 3.0]), 1.0)

    assert math.isnan(result[1, 0])
    assert result[2, 0] == pytest.approx(1.0, rel=1e-12)


# stochastic and bounded_response


def test_stochastic_places_each_value_in_its_trailing_range() -> None:
    result = stochastic(column([1.0, 3.0, 2.0, 5.0]), 2, eps=0.0)

    # windows [1,3]: (3-1)/2 = 1; [3,2]: (2-2)/1 = 0; [2,5]: (5-2)/3 = 1.
    assert math.isnan(result[0, 0])
    np.testing.assert_allclose(result[1:, 0], [1.0, 0.0, 1.0], rtol=1e-12)


def test_stochastic_is_zero_on_a_flat_window_because_of_eps() -> None:
    result = stochastic(column([2.0, 2.0]), 2)

    assert result[1, 0] == 0.0


def test_bounded_response_peaks_at_one_and_is_odd() -> None:
    peak = bounded_response(np.array([math.sqrt(2.0)]))

    assert peak[0] == pytest.approx(1.0, rel=1e-12)
    values = np.array([0.5, 1.0, 2.0])
    np.testing.assert_allclose(bounded_response(-values), -bounded_response(values), rtol=1e-12)


def test_bounded_response_at_one_and_beyond_the_clip() -> None:
    # z = 1: exp(-1/4) / (sqrt(2) exp(-1/2)) = exp(1/4) / sqrt(2).
    assert bounded_response(np.array([1.0]))[0] == pytest.approx(math.exp(0.25) / math.sqrt(2.0))
    # Beyond the clip the response is that of the clip, not zero.
    assert bounded_response(np.array([10.0]))[0] == pytest.approx(
        bounded_response(np.array([2.75]))[0]
    )


def test_bounded_response_keeps_nan() -> None:
    assert math.isnan(bounded_response(np.array([math.nan]))[0])


# hysteresis


def test_hysteresis_holds_the_state_between_the_bands() -> None:
    score = column([0.0, 1.5, 0.7, 0.2, math.nan, -1.5, -0.7, 0.0])

    state = hysteresis(score, on=1.0, off=0.5)

    assert state[:, 0].tolist() == [0.0, 1.0, 1.0, 0.0, 0.0, -1.0, -1.0, 0.0]


def test_hysteresis_initial_state_is_held_between_the_bands() -> None:
    assert hysteresis(column([0.7]), on=1.0, off=0.5, initial=1.0)[0, 0] == 1.0
    assert hysteresis(column([0.7]), on=1.0, off=0.5, initial=-1.0)[0, 0] == -1.0


def test_hysteresis_refuses_bands_out_of_order() -> None:
    with pytest.raises(ValueError, match="off"):
        hysteresis(column([0.0]), on=0.5, off=1.0)


# hold_state


def test_hold_state_keeps_a_position_until_its_minimum_hold() -> None:
    # Entry on row 0, exit signal on rows 2 and 3. With min_hold 2 the exit acts on row 2 (held 2).
    state = hold_state(
        bools([1, 0, 0, 0, 0]),
        bools([0, 0, 0, 0, 0]),
        bools([0, 0, 1, 1, 0]),
        bools([0, 0, 0, 0, 0]),
        min_hold=2,
    )

    assert state[:, 0].tolist() == [1.0, 1.0, 0.0, 0.0, 0.0]


def test_hold_state_exit_before_the_minimum_hold_is_ignored() -> None:
    state = hold_state(
        bools([1, 0, 0]),
        bools([0, 0, 0]),
        bools([0, 1, 0]),
        bools([0, 0, 0]),
        min_hold=2,
    )

    assert state[:, 0].tolist() == [1.0, 1.0, 1.0]


def test_hold_state_reenters_on_the_row_it_exits() -> None:
    state = hold_state(
        bools([1, 0, 1]),
        bools([0, 0, 0]),
        bools([0, 0, 1]),
        bools([0, 0, 0]),
        min_hold=0,
    )

    assert state[:, 0].tolist() == [1.0, 1.0, 1.0]


def test_hold_state_blocked_stops_entries_but_not_exits() -> None:
    entries = hold_state(
        bools([1, 1]),
        bools([0, 0]),
        bools([0, 0]),
        bools([0, 0]),
        min_hold=0,
        blocked=bools([1, 0]),
    )
    assert entries[:, 0].tolist() == [0.0, 1.0]

    exits = hold_state(
        bools([1, 0, 0]),
        bools([0, 0, 0]),
        bools([0, 0, 1]),
        bools([0, 0, 0]),
        min_hold=0,
        blocked=bools([0, 0, 1]),
    )
    assert exits[:, 0].tolist() == [1.0, 1.0, 0.0]


def test_hold_state_short_side_and_entries_on_both_sides_stay_flat() -> None:
    short = hold_state(
        bools([0, 0, 0]),
        bools([1, 0, 0]),
        bools([0, 0, 0]),
        bools([0, 1, 0]),
        min_hold=0,
    )
    assert short[:, 0].tolist() == [-1.0, 0.0, 0.0]

    both = hold_state(
        bools([1, 0]),
        bools([1, 0]),
        bools([0, 0]),
        bools([0, 0]),
        min_hold=0,
    )
    assert both[:, 0].tolist() == [0.0, 0.0]


# drift_weights


def test_drift_weights_one_bar_with_offsetting_returns() -> None:
    # w * r sums to zero, so the denominator is 1 and the weights move with their returns.
    result = drift_weights(np.array([[0.5, 0.5]]), np.array([[0.1, -0.1]]))

    np.testing.assert_allclose(result, [[0.55, 0.45]], rtol=1e-12)


def test_drift_weights_counts_a_missing_return_as_zero() -> None:
    # w * r = [0.1, 0]; denominator 1.1; numerator [0.5 * 1.2, 0.5 * 1.0] = [0.6, 0.5].
    result = drift_weights(np.array([[0.5, 0.5]]), np.array([[0.2, math.nan]]))

    np.testing.assert_allclose(result, [[0.6 / 1.1, 0.5 / 1.1]], rtol=1e-12)


def test_drift_weights_refuses_mismatched_shapes() -> None:
    with pytest.raises(ValueError, match="same bars by assets shape"):
        drift_weights(np.zeros((2, 2)), np.zeros((2, 3)))
