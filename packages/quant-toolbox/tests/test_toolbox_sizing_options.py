"""Known answers for sizing, risk caps, and option payoffs (`quant_toolbox.risk`), by hand."""

import math
from datetime import date

import numpy as np
import pytest

from quant_toolbox.risk import (
    OptionLeg,
    cap_ex_ante_vol,
    cap_var,
    cap_var_by_group,
    ex_ante_vol,
    historical_var,
    inverse_vol_weights,
    leg_coverage,
    option_payoff,
    vol_target_scale,
)

EXPIRY = date(2027, 6, 18)


# inverse_vol_weights and ex-ante volatility


def test_inverse_vol_weights_are_normalised_inverse_volatilities() -> None:
    # vols 0.2 and 0.4: 5 and 2.5, normalised to 2/3 and 1/3.
    weights = inverse_vol_weights(np.diag([0.04, 0.16]))

    np.testing.assert_allclose(weights, [2 / 3, 1 / 3], rtol=1e-12)


def test_inverse_vol_weights_give_zero_to_a_flat_or_missing_asset() -> None:
    np.testing.assert_allclose(inverse_vol_weights(np.diag([0.0, 0.25])), [0.0, 1.0])
    np.testing.assert_allclose(inverse_vol_weights(np.diag([math.nan, 0.25])), [0.0, 1.0])
    np.testing.assert_allclose(inverse_vol_weights(np.zeros((2, 2))), [0.0, 0.0])


def test_ex_ante_vol_is_the_square_root_of_the_quadratic_form() -> None:
    # w = (1/2, 1/2), variances 0.04 each, no covariance: w' Σ w = 0.02.
    vol = ex_ante_vol(np.array([0.5, 0.5]), np.diag([0.04, 0.04]))

    assert vol == pytest.approx(math.sqrt(0.02), rel=1e-12)


def test_cap_ex_ante_vol_scales_down_only() -> None:
    weights = np.array([0.5, 0.5])
    covariance = np.diag([0.04, 0.04])  # ex-ante vol sqrt(0.02) = 0.1414...

    capped = cap_ex_ante_vol(weights, covariance, 0.1)
    np.testing.assert_allclose(capped, weights / math.sqrt(2.0), rtol=1e-12)

    unchanged = cap_ex_ante_vol(weights, covariance, 1.0)
    np.testing.assert_allclose(unchanged, weights, rtol=1e-12)


# vol_target_scale


def test_vol_target_scale_per_bar_with_a_one_bar_estimator_lag() -> None:
    returns = np.array([[0.0], [0.01], [-0.01], [0.02]])
    weights = np.ones((4, 1))

    scale = vol_target_scale(weights, returns, 0.1, window=2, periods_per_year=1, lag=1)

    # book = w[t - 1] * r[t]: NaN at row 0, then 0.01, -0.01, 0.02. Row 2's window is [0.01, -0.01]:
    # sample sd sqrt(0.0002) = 0.01414, so the scale is 0.1 / 0.01414 = 7.0711.
    assert math.isnan(scale[0]) and math.isnan(scale[1])
    assert scale[2] == pytest.approx(0.1 / math.sqrt(0.0002), rel=1e-12)
    # Row 3's window is [-0.01, 0.02]: sd sqrt(0.00045), so the scale is 4.7140.
    assert scale[3] == pytest.approx(0.1 / math.sqrt(0.00045), rel=1e-12)


def test_vol_target_scale_uses_the_weights_set_one_bar_earlier() -> None:
    returns = np.array([[0.0], [0.01], [-0.01], [0.02]])
    weights = np.array([[0.0], [1.0], [1.0], [1.0]])

    scale = vol_target_scale(weights, returns, 0.1, window=2, periods_per_year=1, lag=1)

    # book row 1 = 0 * 0.01 = 0 and row 2 = 1 * -0.01: window [0, -0.01], sd sqrt(0.00005).
    assert scale[2] == pytest.approx(0.1 / math.sqrt(0.00005), rel=1e-12)


# historical VaR and caps


def test_historical_var_is_the_interpolated_tail_quantile() -> None:
    # Sorted: -0.05, -0.01, 0, 0.02, 0.03. The 5% quantile sits at position 0.2:
    # -0.05 + 0.2 * (-0.01 + 0.05) = -0.042.
    returns = np.array([[-0.05], [0.02], [-0.01], [0.03], [0.0]])

    assert historical_var(np.array([1.0]), returns, level=0.95, window=5) == pytest.approx(-0.042)


def test_historical_var_refuses_a_missing_return_in_its_window() -> None:
    returns = np.array([[-0.05], [math.nan], [0.0]])

    with pytest.raises(ValueError, match="missing"):
        historical_var(np.array([1.0]), returns, window=3)


def test_cap_var_scales_down_to_the_limit_and_leaves_a_book_within_it() -> None:
    returns = np.array([[-0.05], [0.02], [-0.01], [0.03], [0.0]])

    capped = cap_var(np.array([1.0]), returns, -0.021, level=0.95, window=5)
    np.testing.assert_allclose(capped, [0.5], rtol=1e-12)  # VaR -0.042 halves to -0.021

    within = cap_var(np.array([1.0]), returns, -0.0625, level=0.95, window=5)
    np.testing.assert_allclose(within, [1.0], rtol=1e-12)


def test_cap_var_by_group_caps_only_the_group_with_a_limit() -> None:
    equity = np.array([-0.05, 0.02, -0.01, 0.03, 0.0])
    bond = np.zeros(5)
    returns = np.column_stack([equity, bond])

    capped = cap_var_by_group(
        np.array([1.0, 1.0]),
        returns,
        ["equity", "bond"],
        {"equity": -0.021},
        level=0.95,
        window=5,
    )

    np.testing.assert_allclose(capped, [0.5, 1.0], rtol=1e-12)


def test_cap_var_by_group_refuses_a_limit_for_an_absent_group() -> None:
    with pytest.raises(ValueError, match="commodity"):
        cap_var_by_group(
            np.array([1.0]),
            np.zeros((3, 1)),
            ["equity"],
            {"commodity": -0.02},
            window=3,
        )


# option payoffs


def test_a_long_put_and_a_short_call_known_answer() -> None:
    legs = [
        OptionLeg("put", 90.0, EXPIRY, 1.0, 100.0),
        OptionLeg("call", 110.0, EXPIRY, -1.0, 100.0),
    ]

    payoff = option_payoff(legs, np.array([80.0, 100.0, 120.0]))

    np.testing.assert_allclose(payoff, [1000.0, 0.0, -1000.0], atol=1e-9)


def test_right_and_direction_are_kept_distinct() -> None:
    short_put = OptionLeg("put", 90.0, EXPIRY, -1.0, 100.0)
    long_call = OptionLeg("call", 90.0, EXPIRY, 1.0, 100.0)

    assert option_payoff([short_put], 80.0)[()] == pytest.approx(-1000.0)
    assert option_payoff([short_put], 100.0)[()] == pytest.approx(0.0)
    assert option_payoff([long_call], 80.0)[()] == pytest.approx(0.0)
    assert option_payoff([long_call], 100.0)[()] == pytest.approx(1000.0)


def test_leg_coverage_is_the_signed_notional_while_in_the_money() -> None:
    short_put = OptionLeg("put", 90.0, EXPIRY, -1.0, 100.0)
    long_call = OptionLeg("call", 110.0, EXPIRY, 1.0, 100.0)

    assert leg_coverage(short_put, 80.0) == pytest.approx(-9000.0)
    assert leg_coverage(short_put, 100.0) == 0.0
    assert leg_coverage(long_call, 120.0) == pytest.approx(11000.0)
    assert leg_coverage(long_call, 100.0) == 0.0


def test_option_leg_refuses_an_unknown_right_and_a_non_positive_strike() -> None:
    with pytest.raises(ValueError, match="right"):
        OptionLeg("straddle", 90.0, EXPIRY, 1.0)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="strike"):
        OptionLeg("put", 0.0, EXPIRY, 1.0)


# ---- 1.3.0 additions: missing=, strike_scale, the strike check ---------------------------------


def test_inverse_vol_missing_zero_is_the_default_bit_for_bit_and_nan_poisons_the_book() -> None:
    cov = np.diag([0.04, np.nan, 0.01])
    default = inverse_vol_weights(cov)
    assert np.array_equal(default, inverse_vol_weights(cov, missing="zero"))
    assert default[1] == 0.0 and abs(default.sum() - 1.0) < 1e-15
    assert np.isnan(inverse_vol_weights(cov, missing="nan")).all()
    known = np.diag([0.04, 0.0, 0.01])  # a zero variance is weight 0 either way
    assert np.array_equal(inverse_vol_weights(known, missing="nan"), inverse_vol_weights(known))
    assert np.allclose(inverse_vol_weights(np.diag([0.04, 0.01]), missing="nan"), [1 / 3, 2 / 3])
    with pytest.raises(ValueError, match="'zero' or 'nan'"):
        inverse_vol_weights(cov, missing="drop")  # type: ignore[arg-type]


def test_strike_scale_converts_the_strike_and_the_default_keeps_the_payoff() -> None:
    plain = OptionLeg("put", 90.0, date(2026, 3, 20), 2.0, 10.0)
    assert plain.strike_scale == 1.0
    assert option_payoff([plain], 80.0) == pytest.approx(200.0)
    scaled = OptionLeg("put", 9000.0, date(2026, 3, 20), 2.0, 10.0, strike_scale=0.01)
    assert option_payoff([scaled], 80.0) == pytest.approx(200.0)
    assert leg_coverage(scaled, 80.0) == leg_coverage(plain, 80.0) == 2.0 * 10.0 * 90.0
    assert leg_coverage(scaled, 95.0) == 0.0
    with pytest.raises(ValueError, match="strike_scale is a positive factor"):
        OptionLeg("put", 90.0, date(2026, 3, 20), 1.0, strike_scale=0.0)


def test_a_strike_in_other_units_than_the_spot_is_refused_naming_the_leg() -> None:
    near = OptionLeg("call", 100.0, date(2026, 3, 20), 1.0)
    far = OptionLeg("put", 9000.0, date(2026, 3, 20), 1.0)
    with pytest.raises(ValueError, match=r"leg 2 \(put struck 9000, scale 1\).*strike_scale"):
        option_payoff([near, far], 90.0)
    assert np.isfinite(option_payoff([near], 90.0))
    # at the limit (20x) is allowed; an array is judged at its median spot
    edge = OptionLeg("call", 1800.0, date(2026, 3, 20), 1.0)
    assert option_payoff([edge], 90.0) == 0.0
    with pytest.raises(ValueError):
        option_payoff([far], np.array([80.0, 90.0, 100.0]))
    assert option_payoff([near], np.array([np.nan, 110.0])).shape == (2,)
