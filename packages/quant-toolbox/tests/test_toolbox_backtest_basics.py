"""Known answers and guards for the zipline-style basics: long-short legs, caps, gross scaling,
universe masks, and calendar rebalance dates."""

import datetime as dt

import numpy as np
import pytest

from quant_toolbox.data import as_calendar, business_days, random_walk_panel
from quant_toolbox.performance import bar_returns
from quant_toolbox.research import (
    cap_weights,
    has_history,
    long_short_weights,
    prices_from_returns,
    rebalance_dates,
    run_backtest,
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


@pytest.mark.parametrize("bad", [NAN, np.inf, -np.inf])
def test_cap_and_scale_refuse_weights_that_are_not_finite(bad: float) -> None:
    with pytest.raises(ValueError, match="missing or infinite"):
        cap_weights(np.array([[0.1, bad]]), 0.3)
    with pytest.raises(ValueError, match="missing or infinite"):
        scale_gross(np.array([[0.1, bad]]))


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


# 63 weekdays from Monday 2021-01-04 run to Wednesday 2021-03-31, the last session of March.
DATES = business_days(63)


def _picked(flags: np.ndarray) -> list[dt.date]:
    return [day for day, flag in zip(DATES, flags.tolist(), strict=True) if flag]


def test_monthly_rebalance_dates_are_the_last_session_of_each_month() -> None:
    flags = rebalance_dates(DATES, "M")

    assert flags.dtype == bool and flags.shape == (63,)
    assert _picked(flags) == [dt.date(2021, 1, 29), dt.date(2021, 2, 26), dt.date(2021, 3, 31)]


def test_weekly_rebalance_dates_are_each_fridays_session() -> None:
    fridays = [
        dt.date(2021, 1, 8),
        dt.date(2021, 1, 15),
        dt.date(2021, 1, 22),
        dt.date(2021, 1, 29),
        dt.date(2021, 2, 5),
        dt.date(2021, 2, 12),
        dt.date(2021, 2, 19),
        dt.date(2021, 2, 26),
        dt.date(2021, 3, 5),
        dt.date(2021, 3, 12),
        dt.date(2021, 3, 19),
        dt.date(2021, 3, 26),
    ]

    assert _picked(rebalance_dates(DATES, "W")) == fridays


def test_quarterly_and_yearly_rebalance_dates() -> None:
    assert _picked(rebalance_dates(DATES, "Q")) == [dt.date(2021, 3, 31)]
    assert _picked(rebalance_dates(DATES, "Y")) == []  # no year end inside the three months


def test_an_unfinished_last_period_gets_no_flag() -> None:
    # The dates stop on Mon 2021-03-29, before March's last session: March is not over.
    flags = rebalance_dates(DATES[:-2], "M")

    assert [day for day, flag in zip(DATES[:-2], flags.tolist(), strict=True) if flag] == [
        dt.date(2021, 1, 29),
        dt.date(2021, 2, 26),
    ]


def test_a_holiday_month_end_flags_the_last_date_the_data_has() -> None:
    # No data on Fri 2021-01-29 (a holiday): January's last date is Thu 2021-01-28.
    dates = [day for day in DATES if day != dt.date(2021, 1, 29)]

    flags = rebalance_dates(dates, "M")

    assert [day for day, flag in zip(dates, flags.tolist(), strict=True) if flag] == [
        dt.date(2021, 1, 28),
        dt.date(2021, 2, 26),
        dt.date(2021, 3, 31),
    ]


def test_monthly_data_stamped_on_calendar_month_ends_is_flagged_every_month() -> None:
    dates = [dt.date(2021, 1, 31), dt.date(2021, 2, 28), dt.date(2021, 3, 31)]  # two Sundays

    assert rebalance_dates(dates, "M").tolist() == [True, True, True]


def test_a_last_date_after_its_periods_last_session_is_flagged() -> None:
    # Sun 2021-02-28 is no session, but February's last one (Fri 2021-02-26) is behind it.
    assert rebalance_dates([dt.date(2021, 1, 31), dt.date(2021, 2, 28)], "M").tolist() == [
        True,
        True,
    ]
    # Sat 2021-03-27 comes after its week's last session, Fri 2021-03-26.
    assert rebalance_dates([dt.date(2021, 3, 25), dt.date(2021, 3, 27)], "W").tolist() == [
        False,
        True,
    ]


def test_a_calendar_decides_whether_the_last_period_is_over() -> None:
    # On a calendar closed Tue 2021-03-30 and Wed 2021-03-31, Mon 2021-03-29 ends March.
    calendar = as_calendar(
        None, dt.date(2021, 1, 1), dt.date(2021, 12, 31), holidays=["2021-03-30", "2021-03-31"]
    )

    flags = rebalance_dates(DATES[:-2], "M", calendar)

    assert flags[-1] and int(flags.sum()) == 3


def test_numpy_dates_give_the_same_flags() -> None:
    days = np.array(DATES, dtype="datetime64[D]")

    assert rebalance_dates(days, "M").tolist() == rebalance_dates(DATES, "M").tolist()
    assert rebalance_dates(days[:0], "M").shape == (0,)


def test_dates_out_of_order_are_refused() -> None:
    with pytest.raises(ValueError, match="strictly increasing"):
        rebalance_dates([DATES[1], DATES[0]], "M")


def test_no_dates_give_an_empty_flag_array() -> None:
    flags = rebalance_dates([], "M")

    assert flags.shape == (0,) and flags.dtype == bool


def test_an_unknown_frequency_is_refused() -> None:
    with pytest.raises(ValueError, match="frequency must be one of W, M, Q, Y"):
        rebalance_dates(DATES, "D")


def test_a_screened_capped_book_runs_on_calendar_month_ends() -> None:
    prices, signal = random_walk_panel(n_bars=63, n_assets=10, seed=3)
    volume = np.random.default_rng(3).uniform(1.0, 2.0, size=prices.shape)
    universe = top_n_universe(volume, 8) & has_history(prices, 5)
    weights = cap_weights(scale_gross(long_short_weights(screen(signal, universe)), 2.0), 0.3)
    mask = rebalance_dates(DATES, "M")

    result = run_backtest(prices, weights, cost_bps=5.0, lag=1, rebalance_on=mask)

    # Eight valid names give one name per leg (8 // 5 = 1), at 0.5 each; scaled to gross 2 that
    # is 1.0 each. The cap binds at 0.3, so the book's gross falls to 0.6.
    assert np.abs(weights).max() == pytest.approx(0.3)
    assert np.abs(weights).sum(axis=1).max() == pytest.approx(0.6)
    assert np.isfinite(result.net).all()
    assert np.abs(result.held).sum() > 0.0
    # With lag 1, a flag at close t trades the target at bar t + 1, which is then held. Drift
    # between rebalances may take a name past the cap, so only the rebalanced bars are checked.
    rebalanced = np.zeros(len(DATES), dtype=bool)
    rebalanced[1:] = mask[:-1]
    assert rebalanced.sum() == 2
    assert np.abs(result.held[rebalanced]).max() <= 0.3 + 1e-12


def test_prices_from_returns_prices_nothing_before_a_listing_and_bridges_a_gap() -> None:
    returns = np.array([[0.10, NAN, NAN], [NAN, NAN, NAN], [0.20, 0.50, NAN], [-0.50, 0.10, NAN]])

    prices = prices_from_returns(returns)

    assert prices.shape == (5, 3)
    np.testing.assert_allclose(prices[:, 0], [1.0, 1.1, NAN, 1.32, 0.66])  # a gap, then bridged
    np.testing.assert_allclose(prices[:, 1], [NAN, NAN, 1.0, 1.5, 1.65])  # listed on bar 2
    assert np.isnan(prices[:, 2]).all()  # never listed
    assert not has_history(prices, 2)[:3, 1].any() and has_history(prices, 2)[3, 1]


def test_prices_from_returns_refuses_a_single_series() -> None:
    with pytest.raises(ValueError, match="one row per bar and one column per asset"):
        prices_from_returns(np.array([0.1, 0.2]))


def test_a_delisting_return_per_asset_closes_each_exit_at_its_own_return() -> None:
    # Both names stop after bar 1: a future at its last settlement (0) and a cash deal (+5%).
    prices = np.array([[1.0, 1.0], [1.1, 1.2], [NAN, NAN], [NAN, NAN]])

    returns, exits = bar_returns(prices, np.array([0.0, 0.05]))
    result = run_backtest(
        prices, np.full((4, 2), 0.5), cost_bps=0.0, lag=0, delisting_return=np.array([0.0, 0.05])
    )

    np.testing.assert_allclose(returns[2], [0.0, 0.05])
    assert exits[2].all()
    # The book trades back to 0.5 each at bar 1's close, so bar 2 earns half of each exit return.
    assert result.gross[2] == pytest.approx(0.5 * 0.0 + 0.5 * 0.05)
    assert result.forced_exits[2] == 2.0


def test_an_explicit_listing_mask_identifies_a_delisting_on_the_final_row() -> None:
    prices = np.array([[1.0], [1.1], [NAN]])
    listed = np.array([[True], [True], [False]])

    returns, exits = bar_returns(prices, -0.3, listed=listed)
    result = run_backtest(
        prices,
        np.full((3, 1), 0.5),
        cost_bps=0.0,
        lag=0,
        delisting_return=-0.3,
        listed=listed,
    )

    assert returns[2, 0] == pytest.approx(-0.3)
    assert exits[2, 0]
    assert result.gross[2] == pytest.approx(-0.15)
    assert result.forced_exits[2] == 1.0


def test_an_explicit_listing_mask_refuses_prices_outside_the_listed_period() -> None:
    prices = np.array([[1.0], [1.1], [np.nan], [1.2]])
    listed = np.array([[True], [True], [False], [False]])

    with pytest.raises(ValueError, match=r"finite after delisting"):
        bar_returns(prices, listed=listed)


def test_an_explicit_listing_mask_refuses_relisting_in_the_same_asset_column() -> None:
    prices = np.array([[1.0], [1.1], [np.nan], [1.2]])
    listed = np.array([[True], [True], [False], [True]])

    with pytest.raises(ValueError, match=r"listed again.*after a delisting"):
        bar_returns(prices, listed=listed)


def test_an_explicit_listing_mask_allows_a_prelisting_reference_price() -> None:
    prices = np.array([[0.9], [1.0], [1.1], [np.nan]])
    listed = np.array([[False], [True], [True], [False]])

    returns, exits = bar_returns(prices, -0.3, listed=listed)
    result = run_backtest(
        prices,
        np.ones((4, 1)),
        cost_bps=0.0,
        lag=0,
        delisting_return=-0.3,
        listed=listed,
    )

    np.testing.assert_allclose(returns[:, 0], [0.0, 1 / 0.9 - 1, 0.1, -0.3])
    assert exits[:, 0].tolist() == [False, False, False, True]
    assert result.held[1, 0] == 0.0  # a finite reference close is not tradable before listing


def test_a_price_blank_only_on_the_last_bar_is_a_late_report_not_a_delisting() -> None:
    # Finding C-8: a late private sleeve's blank final row was charged -30% as a delisting.
    prices = np.array([[1.0, 1.0], [1.1, 1.2], [NAN, 1.3]])

    returns, exits = bar_returns(prices, -0.3)

    np.testing.assert_allclose(returns[2], [0.0, 1.3 / 1.2 - 1.0])
    assert not exits.any()


def test_a_declared_delisting_on_the_last_bar_is_written_off() -> None:
    # BA-140: the master says the first asset is gone, so its blank last bar is not a late report.
    prices = np.array([[1.0, 1.0], [1.1, 1.2], [NAN, 1.3]])

    returns, exits = bar_returns(prices, -0.3, delisted=np.array([True, False]))
    result = run_backtest(
        prices,
        np.full((3, 2), 0.5),
        cost_bps=0.0,
        lag=0,
        delisted=np.array([True, False]),
    )

    np.testing.assert_allclose(returns[2], [-0.3, 1.3 / 1.2 - 1.0])
    assert exits[2].tolist() == [True, False]
    assert result.forced_exits[2] == 1.0


def test_delisted_needs_one_flag_per_asset() -> None:
    with pytest.raises(ValueError, match="one flag per asset \\(2\\)"):
        bar_returns(np.array([[1.0, 1.0], [1.1, NAN]]), delisted=np.array([True]))


def test_a_delisting_return_of_the_wrong_shape_or_not_finite_is_refused() -> None:
    prices = np.array([[1.0, 1.0], [1.1, NAN]])
    with pytest.raises(ValueError, match="one per asset \\(2\\)"):
        bar_returns(prices, np.array([0.0, 0.0, 0.0]))
    with pytest.raises(ValueError, match="must be finite"):
        bar_returns(prices, np.array([0.0, NAN]))


def test_prices_from_returns_of_no_bars_is_one_unpriced_row() -> None:
    prices = prices_from_returns(np.empty((0, 3)))

    assert prices.shape == (1, 3) and np.isnan(prices).all()


def test_a_total_loss_returns_zero_afterwards_not_nan() -> None:
    prices = prices_from_returns(np.array([[0.1, 0.0], [-1.0, 0.0], [0.5, 0.0], [0.2, 0.0]]))

    returns, exits = bar_returns(prices)

    np.testing.assert_allclose(returns[:, 0], [0.0, 0.1, -1.0, 0.0, 0.0])
    assert not exits.any()
    result = run_backtest(prices, np.full(prices.shape, 0.5), cost_bps=0.0, lag=0)
    assert np.isfinite(result.net).all()


def test_a_calendar_known_from_inside_the_last_period_still_flags_it() -> None:
    # The calendar starts on Mon 2021-03-15, inside March, which ends on the last date.
    calendar = as_calendar(None, dt.date(2021, 3, 15), dt.date(2021, 12, 31))

    flags = rebalance_dates([dt.date(2021, 3, 16), dt.date(2021, 3, 31)], "M", calendar)

    assert flags.tolist() == [False, True]
