"""Known answers for `run_backtest`'s cash, financing, and holding costs (1.1 plan, B2 and B3).

Off by default, the keywords leave every result as it was: the first test pins that to 1e-14.
"""

import numpy as np
import pytest

from quant_toolbox.research import BacktestResult, run_backtest


def _panel(returns: list[list[float]]) -> np.ndarray:
    """Prices with a row 0 of ones, from one row of returns per bar."""
    return np.vstack([np.ones((1, len(returns[0]))), np.cumprod(1.0 + np.array(returns), axis=0)])


def _near(value: float, recorded: str) -> bool:
    """Whether ``value`` is the ``float.hex`` value ``recorded``, to 1e-14 relative."""
    return bool(value == pytest.approx(float.fromhex(recorded), rel=1e-14, abs=0.0))


def test_the_defaults_reproduce_the_results_before_cash_existed() -> None:
    rng = np.random.default_rng(20261221)
    returns = rng.normal(0.0004, 0.01, size=(60, 3))
    returns[10:14, 1] = np.nan
    prices = np.vstack([np.ones((1, 3)), np.cumprod(1 + np.nan_to_num(returns), axis=0)])
    prices[1:][np.isnan(returns)] = np.nan
    weights = np.zeros_like(prices)
    weights[::5] = [0.5, -0.2, 0.3]
    flags = np.zeros(prices.shape[0], dtype=bool)
    flags[::7] = True

    scalar = run_backtest(prices, weights, cost_bps=7.0, lag=0, rebalance_every=3)
    per_asset = run_backtest(
        prices, weights, cost_bps=np.array([2.0, 5.0, -1.0]), lag=1, rebalance_on=flags
    )

    # Sums of each array's values, as float.hex, recorded before cash and holding costs existed,
    # and re-recorded in 1.1.2 when the book began to drift by the net return (BA-40;
    # test_toolbox_backtest_ledger.py checks the new values against a ledger kept in money).
    # Held to 1e-14 relative, not bit for bit: the order numpy sums in differs by platform, which
    # moves the last bit (macOS and Linux disagree on scalar.gross).
    assert _near(scalar.gross.sum(), "0x1.ca6495d2e08dcp-6")
    assert _near(scalar.net.sum(), "0x1.9c8d2db031731p-6")
    assert _near(scalar.held.sum(), "0x1.cde76afce79d8p+2")
    assert _near(scalar.costs.sum(), "0x1.6ebb411578d6ap-9")
    assert _near(per_asset.gross.sum(), "-0x1.b808d1108781cp-7")
    assert _near(per_asset.net.sum(), "-0x1.c6262d8c3918ap-7")
    assert _near(per_asset.held.sum(), "0x1.45a3742efb5e7p+3")
    assert _near(per_asset.costs.sum(), "0x1.c3ab8f7632dd9p-12")
    for result in (scalar, per_asset):
        assert np.array_equal(result.cash, np.zeros(prices.shape[0]))
        assert np.array_equal(result.holding_costs, np.zeros(prices.shape[0]))


def test_a_result_built_without_the_new_fields_still_works() -> None:
    zeros = np.zeros(3)
    result = BacktestResult(
        gross=zeros, net=zeros, turnover=zeros, held=np.zeros((3, 1)), forced_exits=zeros
    )
    assert result.cash.size == 0
    assert result.holding_costs.size == 0


def test_the_unfunded_balance_earns_the_cash_return_each_bar() -> None:
    # Asset 0 returns 1% a bar and is funded; asset 1 is flat and unfunded. Weights 0.5 and 0.2
    # leave a balance of 0.5 in cash, which earns 0.1% a bar.
    prices = _panel([[0.01, 0.0]] * 4)
    weights = np.tile([0.5, 0.2], (5, 1))

    result = run_backtest(
        prices,
        weights,
        cost_bps=0.0,
        lag=0,
        cash_return=0.001,
        funded=np.array([True, False]),
    )

    assert result.cash[0] == 0.0
    np.testing.assert_allclose(result.cash[1:], 0.5 * 0.001)
    np.testing.assert_allclose(result.gross[1:], 0.5 * 0.01 + 0.0005)
    np.testing.assert_allclose(result.net[1:], result.gross[1:])  # no costs


def test_the_cash_return_may_differ_bar_by_bar() -> None:
    prices = _panel([[0.0]] * 3)
    weights = np.tile([0.4], (4, 1))
    rates = np.array([0.0, 0.001, 0.002, 0.003])

    result = run_backtest(
        prices, weights, cost_bps=0.0, lag=0, cash_return=rates, funded=np.array([True])
    )

    np.testing.assert_allclose(result.cash, 0.6 * rates)


def test_a_negative_balance_pays_the_financing_spread_as_well() -> None:
    # Weight 1.2 in a funded asset leaves a balance of -0.2: it pays 0.02% plus a 0.10% spread.
    prices = _panel([[0.01]] * 2)
    weights = np.tile([1.2], (3, 1))

    result = run_backtest(
        prices, weights, cost_bps=0.0, lag=0, cash_return=0.0002, financing_spread=0.001
    )

    assert result.cash[1] == pytest.approx(-0.2 * 0.0012)
    assert result.gross[1] == pytest.approx(1.2 * 0.01 - 0.2 * 0.0012)


def test_the_spread_is_not_paid_on_a_positive_balance() -> None:
    prices = _panel([[0.0]] * 2)
    weights = np.tile([0.5], (3, 1))

    result = run_backtest(
        prices, weights, cost_bps=0.0, lag=0, cash_return=0.001, financing_spread=0.5
    )

    assert result.cash[1] == pytest.approx(0.5 * 0.001)


def test_the_book_drifts_by_the_total_return_cash_included() -> None:
    # Hold 0.5 of asset 0 (funded) with the rest in cash at 10% a bar. Asset 0 gains 20% over the
    # first bar, so the gross return is 0.5 * 0.2 + 0.5 * 0.1 = 0.15 and the weight drifts to
    # 0.5 * 1.2 / 1.15, not 0.5 * 1.2 / 1.1 as it would without the cash.
    prices = np.array([[1.0, 1.0], [1.2, 1.0], [1.2, 1.0]])
    weights = np.tile([0.5, 0.0], (3, 1))

    with_cash = run_backtest(
        prices,
        weights,
        cost_bps=0.0,
        lag=0,
        rebalance_every=100,
        cash_return=0.1,
        funded=np.array([True, True]),
    )
    without = run_backtest(prices, weights, cost_bps=0.0, lag=0, rebalance_every=100)

    assert with_cash.held[2, 0] == pytest.approx(0.5 * 1.2 / 1.15)
    assert without.held[2, 0] == pytest.approx(0.5 * 1.2 / 1.1)


def test_holding_cost_accrues_per_bar_on_gross_notional_at_a_yearly_rate() -> None:
    # 252 bp a year on daily bars is 1 bp a bar: 0.0001 of the gross book per bar.
    prices = _panel([[0.0, 0.0]] * 3)
    weights = np.tile([0.5, -0.3], (4, 1))

    result = run_backtest(
        prices, weights, cost_bps=0.0, lag=0, holding_bps=252.0, periods_per_year=252
    )

    assert result.holding_costs[0] == 0.0
    np.testing.assert_allclose(result.holding_costs[1:], 0.8 * 0.0001)
    np.testing.assert_allclose(result.net[1:], result.gross[1:] - result.holding_costs[1:])


def test_a_year_of_holding_cost_is_the_rate_over_the_bars_of_the_year() -> None:
    # 120 bp a year, monthly bars: a fully invested book pays 0.01 a year, 1/12 of it a bar.
    prices = _panel([[0.0]] * 12)
    weights = np.tile([1.0], (13, 1))

    result = run_backtest(
        prices, weights, cost_bps=0.0, lag=0, holding_bps=120.0, periods_per_year=12
    )

    assert result.holding_costs[1:].sum() == pytest.approx(0.012)


def test_holding_rates_may_differ_by_asset() -> None:
    prices = _panel([[0.0, 0.0]] * 2)
    weights = np.tile([0.5, -0.5], (3, 1))

    result = run_backtest(
        prices,
        weights,
        cost_bps=0.0,
        lag=0,
        holding_bps=np.array([252.0, 0.0]),
        periods_per_year=252,
    )

    assert result.holding_costs[1] == pytest.approx(0.5 * 0.0001)


def test_holding_cost_fractional_periods_are_accepted_as_bars_a_year() -> None:
    prices = _panel([[0.0]] * 2)
    weights = np.tile([1.0], (3, 1))

    result = run_backtest(
        prices, weights, cost_bps=0.0, lag=0, holding_bps=50.4, periods_per_year=50.4
    )

    assert result.holding_costs[1] == pytest.approx(1.0 * 50.4 / 1e4 / 50.4)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"funded": np.array([True])}, "funded and financing_spread need cash_return"),
        ({"financing_spread": 0.001}, "funded and financing_spread need cash_return"),
        ({"cash_return": np.array([0.1, 0.1])}, "one rate, or one rate per bar"),
        ({"cash_return": 0.1, "funded": np.array([True, True])}, "one flag per asset"),
        ({"cash_return": 0.1, "financing_spread": np.nan}, "finite rates"),
        ({"holding_bps": 10.0}, "give periods_per_year"),
        ({"periods_per_year": 252}, "periods_per_year needs holding_bps"),
        ({"holding_bps": 10.0, "periods_per_year": 0}, "positive count of bars a year"),
        ({"holding_bps": np.array([1.0, 2.0, 3.0]), "periods_per_year": 12}, "one rate per asset"),
    ],
)
def test_the_new_keywords_refuse_a_configuration_they_would_ignore(
    kwargs: dict[str, object], message: str
) -> None:
    prices = _panel([[0.0]] * 2)
    weights = np.tile([1.0], (3, 1))

    with pytest.raises(ValueError, match=message):
        run_backtest(prices, weights, cost_bps=0.0, lag=0, **kwargs)  # type: ignore[arg-type]
