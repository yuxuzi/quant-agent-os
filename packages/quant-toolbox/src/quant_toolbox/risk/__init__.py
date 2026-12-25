"""Risk: tail measures, exposures, concentration, liquidity, Euler contributions, factors, stress.

Value at risk and expected shortfall come from `quant_toolbox.performance` and are re-exported
here. Every decomposition is an exact identity, checked by known-answer tests: contributions sum
to volatility, risk shares to one, and factor plus specific variance shares to one.

Also here: liquidity by Form PF bucket, historical scenario windows, risk under a vendor's factor
model (`factor_risk`), returns-based style regression with HAC t-statistics, correlation
summaries, expected-shortfall contributions, and EWMA covariance for `euler_contributions`.

Covariance estimators to combine: `sample_covariance`, `shrink_covariance` toward a constant-
correlation or diagonal target, and `blend_covariance` of several matrices.

`net_books` sums several books' weights by instrument and reports the gross that netting removes.
`present_value`, `pv01`, and `discount_factors` value cash flows on a zero curve.

Sizing and caps: `inverse_vol_weights`, `vol_target_scale` (a scale per bar, with the estimator lag
stated apart from any trading lag), `ex_ante_vol` and `cap_ex_ante_vol`, `historical_var`, and
`cap_var` and `cap_var_by_group`, which scale weights down only. Option payoffs: `OptionLeg`,
`option_payoff` at expiry, and `leg_coverage`, the notional a leg protects.
"""

from quant_toolbox.performance import expected_shortfall, value_at_risk
from quant_toolbox.risk._book import (
    UNGROUPED,
    Exposures,
    NettedBooks,
    exposures,
    group_exposures,
    net_books,
    risk_shares,
    simulated_returns,
    stress_return,
)
from quant_toolbox.risk._conventions import CONVENTIONS, FACTOR_CONVENTIONS, MEASURE_CONVENTIONS
from quant_toolbox.risk._covariance import blend_covariance, sample_covariance, shrink_covariance
from quant_toolbox.risk._decomposition import (
    FLAT,
    Contribution,
    FactorBreakdown,
    VolatilityBreakdown,
    euler_contributions,
    factor_exposures,
    volatility_contributions,
)
from quant_toolbox.risk._factor_model import FactorRisk, factor_risk
from quant_toolbox.risk._liquidity import LIQUIDITY_BUCKETS, NO_ADV, Liquidity, liquidity
from quant_toolbox.risk._options import OptionLeg, leg_coverage, option_payoff
from quant_toolbox.risk._portfolio import (
    EWMA_DECAY,
    CorrelationSummary,
    correlation_summary,
    ewma_covariance,
    expected_shortfall_contributions,
)
from quant_toolbox.risk._rates import (
    BASIS_POINT,
    COMPOUNDING,
    discount_factors,
    present_value,
    pv01,
)
from quant_toolbox.risk._scenarios import (
    MAX_GAP_DAYS,
    SCENARIOS,
    historical_stress,
    scenario_shocks,
)
from quant_toolbox.risk._sizing import (
    cap_ex_ante_vol,
    cap_var,
    cap_var_by_group,
    ex_ante_vol,
    historical_var,
    inverse_vol_weights,
    vol_target_scale,
)
from quant_toolbox.risk._style import StyleRegression, style_regression

__all__ = [
    "BASIS_POINT",
    "COMPOUNDING",
    "CONVENTIONS",
    "EWMA_DECAY",
    "FACTOR_CONVENTIONS",
    "FLAT",
    "LIQUIDITY_BUCKETS",
    "MAX_GAP_DAYS",
    "MEASURE_CONVENTIONS",
    "NO_ADV",
    "SCENARIOS",
    "UNGROUPED",
    "Contribution",
    "CorrelationSummary",
    "Exposures",
    "FactorBreakdown",
    "FactorRisk",
    "Liquidity",
    "NettedBooks",
    "OptionLeg",
    "StyleRegression",
    "VolatilityBreakdown",
    "blend_covariance",
    "cap_ex_ante_vol",
    "cap_var",
    "cap_var_by_group",
    "correlation_summary",
    "discount_factors",
    "euler_contributions",
    "ewma_covariance",
    "ex_ante_vol",
    "expected_shortfall",
    "expected_shortfall_contributions",
    "exposures",
    "factor_exposures",
    "factor_risk",
    "group_exposures",
    "historical_stress",
    "historical_var",
    "inverse_vol_weights",
    "leg_coverage",
    "liquidity",
    "net_books",
    "option_payoff",
    "present_value",
    "pv01",
    "risk_shares",
    "sample_covariance",
    "scenario_shocks",
    "shrink_covariance",
    "simulated_returns",
    "stress_return",
    "style_regression",
    "value_at_risk",
    "vol_target_scale",
    "volatility_contributions",
]
