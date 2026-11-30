"""Known answers for what round 3's fund shapes needed: zero-curve PV and PV01, netting books, and
volatility-targeted sizing. Each expected value is computed independently of the code under test."""

from __future__ import annotations

import math
import statistics

import numpy as np
import pytest

from quant_toolbox.research import rolling_volatility, volatility_scale
from quant_toolbox.risk import BASIS_POINT, discount_factors, net_books, present_value, pv01

# Zero-curve valuation


def test_a_zero_coupon_on_a_flat_curve() -> None:
    assert present_value([5.0], [100.0], [1.0, 30.0], [0.03, 0.03]) == pytest.approx(
        100.0 * math.exp(-0.15), rel=1e-12
    )
    annual = present_value([5.0], [100.0], [1.0, 30.0], [0.03, 0.03], compounding="annual")
    assert annual == pytest.approx(100.0 / 1.03**5, rel=1e-12)


def test_an_annual_coupon_bond_at_its_coupon_rate_is_at_par() -> None:
    times = [1.0, 2.0, 3.0, 4.0, 5.0]
    flows = [5.0, 5.0, 5.0, 5.0, 105.0]

    value = present_value(times, flows, [1.0, 5.0], [0.05, 0.05], compounding="annual")

    assert value == pytest.approx(100.0, rel=1e-12)


def test_rates_interpolate_linearly_and_stay_flat_beyond_the_curve() -> None:
    factors = discount_factors([4.0, 0.5, 40.0], [10.0, 1.0], [0.04, 0.02])

    rate_at_4 = 0.02 + (4.0 - 1.0) / (10.0 - 1.0) * (0.04 - 0.02)
    assert factors == pytest.approx(
        [math.exp(-rate_at_4 * 4.0), math.exp(-0.02 * 0.5), math.exp(-0.04 * 40.0)], rel=1e-12
    )


def test_a_paid_flow_is_left_out_and_a_missing_flow_is_zero() -> None:
    value = present_value([-0.5, 0.0, 2.0, 3.0], [1e6, 1e6, 10.0, math.nan], [1.0], [0.01])

    assert value == pytest.approx(10.0 * math.exp(-0.02), rel=1e-12)


def test_pv01_is_the_value_change_for_one_basis_point_up() -> None:
    times, flows = [2.0, 10.0], [40.0, 60.0]
    tenors, rates = [1.0, 20.0], [0.03, 0.05]

    result = pv01(times, flows, tenors, rates)

    def at(t: float, shift: float) -> float:
        rate = 0.03 + (t - 1.0) / 19.0 * 0.02 + shift
        return math.exp(-rate * t)

    expected = sum(f * (at(t, BASIS_POINT) - at(t, 0.0)) for t, f in zip(times, flows, strict=True))
    assert result == pytest.approx(expected, rel=1e-9)
    assert result < 0.0  # a rate rise lowers the value of positive flows


def test_a_bad_curve_or_compounding_is_refused() -> None:
    with pytest.raises(ValueError, match="one rate per tenor"):
        present_value([1.0], [1.0], [1.0, 2.0], [0.01])
    with pytest.raises(ValueError, match="distinct"):
        present_value([1.0], [1.0], [1.0, 1.0], [0.01, 0.02])
    with pytest.raises(ValueError, match="compounding"):
        present_value([1.0], [1.0], [1.0], [0.01], compounding="semiannual")
    with pytest.raises(ValueError, match="one time per cash flow"):
        present_value([1.0, 2.0], [1.0], [1.0], [0.01])


# Netting books


def test_books_net_by_instrument() -> None:
    netted = net_books(
        {"pod A": {"X": 0.5, "Y": -0.2}, "pod B": {"X": -0.3, "Z": 0.1, "Q": math.nan}}
    )

    assert netted.weights == pytest.approx({"X": 0.2, "Y": -0.2, "Z": 0.1})
    assert list(netted.weights) == ["X", "Y", "Z"]
    assert netted.gross_of_books == pytest.approx(0.5 + 0.2 + 0.3 + 0.1)
    assert netted.gross == pytest.approx(0.2 + 0.2 + 0.1)
    assert netted.offset == pytest.approx(0.6)
    assert netted.net == pytest.approx(0.5 - 0.2 - 0.3 + 0.1)


def test_no_books_net_to_nothing() -> None:
    netted = net_books({})

    assert (netted.weights, netted.gross, netted.offset, netted.net) == ({}, 0.0, 0.0, 0.0)


# Volatility-targeted sizing


def test_the_scale_divides_the_target_by_the_trailing_sample_volatility() -> None:
    returns = np.random.default_rng(3).normal(0.0, 0.01, 40)

    scale = volatility_scale(returns, 0.10, 252, 20, cap=10.0)

    assert np.isnan(scale[:19]).all()
    for t in (19, 27, 39):
        vol = statistics.stdev(returns[t - 19 : t + 1].tolist()) * math.sqrt(252)
        assert scale[t] == pytest.approx(0.10 / vol, rel=1e-12)


def test_rolling_volatility_is_the_annualised_sample_deviation() -> None:
    returns = np.random.default_rng(4).normal(0.0, 0.02, 15)

    vol = rolling_volatility(returns, 12, 6)

    assert np.isnan(vol[:5]).all()
    assert vol[14] == pytest.approx(statistics.stdev(returns[9:15].tolist()) * math.sqrt(12))


def test_ie01_is_the_change_for_one_basis_point_down_on_the_real_curve() -> None:
    expected = 100.0 * (math.exp(-(0.01 - BASIS_POINT) * 10.0) - math.exp(-0.01 * 10.0))

    assert pv01([10.0], [100.0], [5.0], [0.01], bump=-BASIS_POINT) == pytest.approx(expected)


def test_the_scale_is_capped_and_undefined_without_variance() -> None:
    calm = np.array([0.0001, -0.0001] * 10)
    flat = np.zeros(20)

    scale = volatility_scale(np.column_stack([calm, flat]), 0.10, 252, 10, cap=2.0)

    assert scale.shape == (20, 2)
    assert np.allclose(scale[9:, 0], 2.0)
    assert np.isnan(scale[:, 1]).all()


def test_the_scale_never_looks_ahead_and_a_gap_leaves_it_undefined() -> None:
    returns = np.random.default_rng(5).normal(0.0, 0.01, 30)
    later = returns.copy()
    later[25:] = 0.5

    assert np.array_equal(
        volatility_scale(returns, 0.1, 252, 10)[:25],
        volatility_scale(later, 0.1, 252, 10)[:25],
        equal_nan=True,
    )
    gapped = returns.copy()
    gapped[12] = math.nan
    scale = volatility_scale(gapped, 0.1, 252, 10)
    assert np.isnan(scale[12:22]).all() and np.isfinite(scale[22])


def test_bad_sizing_inputs_are_refused() -> None:
    with pytest.raises(ValueError, match="window must be at least 2"):
        volatility_scale(np.zeros(5), 0.1, 252, 1)
    with pytest.raises(ValueError, match="positive"):
        volatility_scale(np.zeros(5), 0.0, 252, 2)
