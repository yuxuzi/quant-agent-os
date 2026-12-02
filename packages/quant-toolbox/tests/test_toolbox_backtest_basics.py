"""Known answers and guards for the zipline-style basics: long-short legs, caps, gross scaling,
universe masks, and calendar rebalance dates."""

import numpy as np
import pytest

from quant_toolbox.research import (
    cap_weights,
    has_history,
    long_short_weights,
    scale_gross,
    screen,
    top_n_universe,
)

NAN = np.nan


def test_long_short_takes_the_top_and_bottom_fifth_at_half_gross_each_leg() -> None:
    signal = np.array([[1.0, 2, 3, 4, 5, 6, 7, 8, 9, 10]])

    weights = long_short_weights(signal, quantiles=5)

    np.testing.assert_array_equal(weights, [[-0.25, -0.25, 0, 0, 0, 0, 0, 0, 0.25, 0.25]])
    assert weights.sum() == pytest.approx(0.0)
    assert np.abs(weights).sum() == pytest.approx(1.0)


def test_long_short_with_two_quantiles_uses_every_name() -> None:
    weights = long_short_weights(np.array([[1.0, 2, 3, 4, 5, 6]]), quantiles=2)

    np.testing.assert_allclose(weights, [[-1 / 6] * 3 + [1 / 6] * 3])


def test_long_short_breaks_ties_by_column_order_like_long_only() -> None:
    weights = long_short_weights(np.ones((1, 6)), quantiles=3)

    # A stable sort: the long leg takes the later columns, the short leg the earlier ones.
    np.testing.assert_array_equal(weights, [[-0.25, -0.25, 0, 0, 0.25, 0.25]])


def test_long_short_ignores_missing_signals_and_holds_nothing_when_legs_would_overlap() -> None:
    signal = np.array([[1.0, NAN, NAN], [NAN, 2.0, 1.0], [NAN, 2.0, NAN]])

    weights = long_short_weights(signal, quantiles=5)

    # One valid name: too few for two legs. Two valid: one name a leg, count = 1.
    np.testing.assert_array_equal(weights, [[0, 0, 0], [0, 0.5, -0.5], [0, 0, 0]])


def test_long_short_with_nan_in_the_middle_uses_only_the_valid_names() -> None:
    weights = long_short_weights(np.array([[NAN, 3.0, 1.0, 2.0]]), quantiles=2)

    np.testing.assert_array_equal(weights, [[0, 0.5, -0.5, 0]])


def test_long_short_refuses_fewer_than_two_quantiles() -> None:
    with pytest.raises(ValueError, match="quantiles must be at least 2"):
        long_short_weights(np.ones((2, 4)), quantiles=1)


def test_cap_clips_each_weight_and_keeps_its_sign() -> None:
    weights = np.array([[0.5, -0.4, 0.1, -0.05], [-0.9, 0.2, 0.0, 0.3]])

    np.testing.assert_allclose(
        cap_weights(weights, 0.3), [[0.3, -0.3, 0.1, -0.05], [-0.3, 0.2, 0.0, 0.3]]
    )


def test_cap_redistributes_nothing_so_gross_can_fall() -> None:
    capped = cap_weights(np.array([[0.5, -0.5]]), 0.3)

    np.testing.assert_array_equal(capped, [[0.3, -0.3]])
    assert np.abs(capped).sum() == pytest.approx(0.6)


@pytest.mark.parametrize("max_weight", [0.0, -0.1, NAN, np.inf])
def test_cap_refuses_a_cap_that_is_not_positive_and_finite(max_weight: float) -> None:
    with pytest.raises(ValueError, match="max_weight must be positive and finite"):
        cap_weights(np.ones((1, 2)), max_weight)


def test_cap_refuses_nan_weights_rather_than_passing_them_on() -> None:
    with pytest.raises(ValueError, match="weights hold NaN"):
        cap_weights(np.array([[0.1, NAN]]), 0.3)


def test_scale_gross_rescales_each_bar_and_leaves_an_empty_bar_zero() -> None:
    weights = np.array([[1.0, -3, 0, 0], [0, 0, 0, 0], [0.5, 0.5, 0, 0]])

    scaled = scale_gross(weights, 2.0)

    np.testing.assert_allclose(scaled, [[0.5, -1.5, 0, 0], [0, 0, 0, 0], [1.0, 1.0, 0, 0]])


def test_scale_gross_defaults_to_unit_gross_and_keeps_net_exposure() -> None:
    scaled = scale_gross(np.array([[1.0, -3.0, 1.0, -1.0]]))

    np.testing.assert_allclose(scaled, [[1 / 6, -0.5, 1 / 6, -1 / 6]])
    assert scaled.sum() == pytest.approx(-1 / 3)  # the input's net (-2), scaled by 1 / 6
    assert np.abs(scaled).sum() == pytest.approx(1.0)


@pytest.mark.parametrize("gross", [0.0, -1.0, np.inf, NAN])
def test_scale_gross_refuses_a_gross_that_is_not_positive_and_finite(gross: float) -> None:
    with pytest.raises(ValueError, match="gross must be positive and finite"):
        scale_gross(np.ones((1, 2)), gross)


def test_top_n_takes_the_largest_valid_values_with_ties_by_column_order() -> None:
    values = np.array([[5.0, NAN, 5.0, 5.0], [1.0, 2.0, NAN, 0.0], [NAN, NAN, NAN, NAN]])

    keep = top_n_universe(values, 2)

    np.testing.assert_array_equal(
        keep, [[True, False, True, False], [True, True, False, False], [False] * 4]
    )


def test_top_n_keeps_every_valid_name_when_fewer_than_n_are_valid() -> None:
    values = np.array([[1.0, 2.0, NAN, 0.0]])

    np.testing.assert_array_equal(top_n_universe(values, 5), [[True, True, False, True]])


def test_top_n_refuses_a_count_below_one() -> None:
    with pytest.raises(ValueError, match="n must be at least 1"):
        top_n_universe(np.ones((2, 3)), 0)


def test_has_history_needs_a_finite_price_on_every_bar_of_the_window() -> None:
    prices = np.array([[1.0, 1.0], [2.0, NAN], [3.0, 3.0], [4.0, 4.0]])

    np.testing.assert_array_equal(
        has_history(prices, 2),
        [[False, False], [True, False], [True, False], [True, True]],
    )


def test_has_history_of_one_bar_is_just_a_finite_price() -> None:
    prices = np.array([[1.0, 1.0], [2.0, NAN], [3.0, 3.0], [4.0, 4.0]])

    np.testing.assert_array_equal(
        has_history(prices, 1), [[True, True], [True, False], [True, True], [True, True]]
    )


def test_has_history_is_all_false_when_the_window_is_longer_than_the_panel() -> None:
    np.testing.assert_array_equal(has_history(np.ones((4, 2)), 5), np.zeros((4, 2), dtype=bool))


def test_has_history_refuses_a_window_below_one_bar() -> None:
    with pytest.raises(ValueError, match="bars must be at least 1"):
        has_history(np.ones((4, 2)), 0)


def test_screen_blanks_the_signal_outside_the_universe() -> None:
    signal = np.array([[1.0, 2.0], [3.0, 4.0]])
    universe = np.array([[True, False], [False, True]])

    np.testing.assert_array_equal(screen(signal, universe), [[1.0, NAN], [NAN, 4.0]])


def test_screen_refuses_a_universe_of_another_shape_and_names_both() -> None:
    with pytest.raises(ValueError, match=r"got \(2, 2\) and \(2, 3\)"):
        screen(np.ones((2, 2)), np.ones((2, 3), dtype=bool))


def test_a_screened_signal_is_skipped_by_the_weight_builders() -> None:
    signal = np.array([[1.0, 2, 3, 4, 5, 6, 7, 8, 9, 10]])
    universe = np.array([[False, True, True, True, True, True, True, True, True, False]])

    weights = long_short_weights(screen(signal, universe), quantiles=4)

    # Eight valid names, two per leg at 0.25 each; the excluded extremes (1 and 10) are never held.
    np.testing.assert_allclose(weights, [[0, -0.25, -0.25, 0, 0, 0, 0, 0.25, 0.25, 0]])


def test_top_n_and_history_masks_never_look_ahead() -> None:
    rng = np.random.default_rng(0)
    values = rng.lognormal(size=(80, 12))
    prices = rng.lognormal(size=(80, 12))
    prices[::7, ::3] = NAN
    later_values = values.copy()
    later_values[50:] = rng.lognormal(size=(30, 12)) * 10
    later_prices = prices.copy()
    later_prices[50:] = NAN

    np.testing.assert_array_equal(
        top_n_universe(values, 4)[:50], top_n_universe(later_values, 4)[:50]
    )
    np.testing.assert_array_equal(has_history(prices, 5)[:50], has_history(later_prices, 5)[:50])
    assert not np.array_equal(top_n_universe(values, 4)[50:], top_n_universe(later_values, 4)[50:])
