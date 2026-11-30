"""Ostley Pension Investments' LDI tools: plain Python over pandas and numpy, no platform imports.

`ostley_server.py` registers these as they are. Each takes curves, cash flows, and positions as
frames (the platform passes them by dataset reference) and states its convention.

Conventions (shared with the generator's known answers; see facility/warehouse/build_ostley.py):
- Curves are continuously compounded zero rates by tenor, columns ``1y``, ``2y``, ... ``50y``, one
  row per month-end. Rates are linearly interpolated in tenor and flat beyond the ends.
- A discount factor is exp(-r t), t in years of 365.25 days from the as-of date.
- Fixed amounts are discounted on the nominal curve; inflation-linked amounts are real and are
  indexed by breakeven (nominal minus real) to nominal, which is the same as discounting them on
  the real curve.
- PV01 is both curves up 1 bp. IE01 is the real curve down 1 bp with nominal fixed (breakeven up 1
  bp), and it is a PV increase. Liability PV01 is negative: liabilities fall when rates rise.
- A receiver swap is worth N * (K * A - (1 - DF_T)), annual fixed leg, A = sum of DF_k for k=1..T.
- Amounts are GBP millions. A date or a name that is not a row of its frame is refused.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel

from quant_toolbox.risk import discount_factors, present_value, pv01

BP = 1e-4
DAYS_PER_YEAR = 365.25


class ToolInputError(ValueError):
    """Raised when a request cannot be answered, with what to change."""


class LiabilityRisk(BaseModel):
    """The scheme's liabilities at a date: present value and sensitivities, GBP m."""

    as_of: str
    pv: float
    pv01: float
    ie01: float
    flows_used: int
    flows_excluded_on_or_before_as_of: int


class HedgeRatios(BaseModel):
    """Hedge sensitivities over liability sensitivities, with the parts that make them up."""

    as_of: str
    liability_pv01: float
    liability_ie01: float
    gilt_pv01: float
    gilt_ie01: float
    swap_pv01: float
    swap_mtm: float
    interest_rate_hedge_ratio: float
    inflation_hedge_ratio: float


class FundedPoint(BaseModel):
    """Assets, liabilities, and the funded ratio at one valuation date."""

    valuation_date: str
    assets: float
    liabilities: float
    funded_ratio: float


class FundedStatus(BaseModel):
    """The funded ratio over time, on the valuation basis, as the dataset holds it."""

    points: list[FundedPoint]
    latest_funded_ratio: float


class SwapShock(BaseModel):
    """One swap's value before and after the shock."""

    swap_id: str
    base_mtm: float
    shocked_mtm: float
    change: float


class CollateralHeadroom(BaseModel):
    """Cash collateral against the receiver book's loss under a parallel rate rise."""

    as_of: str
    shock_bp: float
    swap_mtm: float
    shocked_swap_mtm: float
    loss: float
    cash_held: float
    headroom: float
    swaps: list[SwapShock]


class MatchYear(BaseModel):
    """Liability and asset cash flows in one calendar year, with the surplus."""

    year: int
    liability: float
    assets: float
    surplus: float
    cumulative_surplus: float


class CashflowMatch(BaseModel):
    """Assets against liabilities by calendar year, nominal GBP m."""

    as_of: str
    years: list[MatchYear]
    first_shortfall_year: int | None


def _row(frame: pd.DataFrame, as_of: str, name: str) -> pd.Series:
    stamp = pd.Timestamp(as_of)
    if stamp not in frame.index:
        raise ToolInputError(
            f"{as_of} is not a row of {name} (it runs {frame.index[0].date()} to "
            f"{frame.index[-1].date()}); pass a month-end in that range."
        )
    row = frame.loc[stamp]
    assert isinstance(row, pd.Series)
    return row


def _tenors(curve: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Return the tenors in years and the rates of one curve row, sorted by tenor."""
    tenors = np.array([float(str(c).rstrip("y")) for c in curve.index])
    rates = curve.to_numpy(dtype=float)
    order = np.argsort(tenors)
    return tenors[order], rates[order]


def _years(index: pd.DatetimeIndex, as_of: str) -> np.ndarray:
    return np.asarray((index - pd.Timestamp(as_of)).days, dtype=float) / DAYS_PER_YEAR


def _amounts(flows: pd.DataFrame, leg: str, t: np.ndarray) -> np.ndarray:
    return flows[leg].to_numpy(dtype=float) if leg in flows else np.zeros(len(t))


def _flows(cashflows: pd.DataFrame, as_of: str) -> tuple[pd.DataFrame, int]:
    """Return the cash flows dated after ``as_of``, and how many on or before it were dropped."""
    later = cashflows.index > pd.Timestamp(as_of)
    return cashflows.loc[later].fillna(0.0), int((~later).sum())


def _swap_mtm(notional: float, rate: float, years: int, nominal: pd.Series, shift: float) -> float:
    k = np.arange(1, years + 1, dtype=float)
    tenors, rates = _tenors(nominal)
    dfs = discount_factors(k, tenors, rates, shift=shift)
    return float(notional * (rate * dfs.sum() - (1.0 - dfs[-1])))


def liability_risk(
    cashflows: pd.DataFrame, nominal: pd.DataFrame, real: pd.DataFrame, as_of: str
) -> LiabilityRisk:
    """Present value, PV01, and IE01 of the scheme's liabilities at ``as_of``.

    Args:
        cashflows: Liability cash flows dated by payment (columns ``fixed`` and ``linked``, the
            latter in real terms). Flows on or before ``as_of`` are not liabilities any more.
        nominal: Nominal zero curve, one row per month-end.
        real: Real zero curve, one row per month-end.
        as_of: The valuation date, a row of both curves.
    """
    nom, rea = _row(nominal, as_of, "curve_nominal"), _row(real, as_of, "curve_real")
    flows, dropped = _flows(cashflows, as_of)
    if flows.empty:
        raise ToolInputError(f"No liability cash flows after {as_of}.")
    t = _years(flows.index, as_of)
    fixed, linked = _amounts(flows, "fixed", t), _amounts(flows, "linked", t)
    n_tenors, n_rates = _tenors(nom)
    r_tenors, r_rates = _tenors(rea)
    base = present_value(t, fixed, n_tenors, n_rates) + present_value(t, linked, r_tenors, r_rates)
    # PV01 bumps both curves up 1 bp; IE01 bumps only the real curve down 1 bp (nominal fixed).
    sensitivity = pv01(t, fixed, n_tenors, n_rates) + pv01(t, linked, r_tenors, r_rates)
    real_down = present_value(t, linked, r_tenors, r_rates, shift=-BP)
    return LiabilityRisk(
        as_of=as_of,
        pv=base,
        pv01=sensitivity,
        ie01=real_down - present_value(t, linked, r_tenors, r_rates),
        flows_used=len(flows),
        flows_excluded_on_or_before_as_of=dropped,
    )


def _gilt_legs(
    gilt_cf: pd.DataFrame, positions: pd.DataFrame, as_of: str
) -> tuple[pd.DataFrame, pd.Series]:
    """Return the gilt cash flows dated after ``as_of``, and a boolean series of linked names."""
    later = gilt_cf.loc[gilt_cf.index > pd.Timestamp(as_of)].fillna(0.0)
    if later.empty:
        raise ToolInputError(f"No gilt cash flows after {as_of}.")
    linked = positions["linked"].astype(bool).reindex(later.columns)
    if linked.isna().any():
        missing = ", ".join(str(c) for c in linked.index[linked.isna()])
        raise ToolInputError(f"The gilt cash flows name {missing}, which gilt_positions lacks.")
    return later, linked


def _gilt_values(
    gilt_cf: pd.DataFrame,
    positions: pd.DataFrame,
    as_of: str,
    nominal: pd.Series,
    real: pd.Series,
    n_shift: float,
    r_shift: float,
) -> float:
    later, linked = _gilt_legs(gilt_cf, positions, as_of)
    t = _years(later.index, as_of)
    n_tenors, n_rates = _tenors(nominal)
    r_tenors, r_rates = _tenors(real)
    total = 0.0
    for name in later.columns:
        if bool(linked[name]):
            total += present_value(
                t, later[name].to_numpy(dtype=float), r_tenors, r_rates, shift=r_shift
            )
        else:
            total += present_value(
                t, later[name].to_numpy(dtype=float), n_tenors, n_rates, shift=n_shift
            )
    return total


def _swap_book(swaps: pd.DataFrame, nominal: pd.Series, shift: float) -> dict[str, float]:
    return {
        str(name): _swap_mtm(
            float(row["notional"]),
            float(row["fixed_rate"]),
            int(row["maturity_years"]),
            nominal,
            shift,
        )
        for name, row in swaps.iterrows()
    }


def hedge_ratios(
    cashflows: pd.DataFrame,
    gilt_cf: pd.DataFrame,
    gilt_positions: pd.DataFrame,
    swap_positions: pd.DataFrame,
    nominal: pd.DataFrame,
    real: pd.DataFrame,
    as_of: str,
) -> HedgeRatios:
    """Interest-rate and inflation hedge ratios: hedge sensitivity over liability sensitivity.

    The interest-rate ratio is (gilt PV01 + swap PV01) over liability PV01; the inflation ratio is
    the index-linked gilts' IE01 over the liabilities' IE01. Swap PV01 is the receiver book's
    change in value for both curves up 1 bp, and its MTM is the book's value at ``as_of``.
    """
    liab = liability_risk(cashflows, nominal, real, as_of)
    nom, rea = _row(nominal, as_of, "curve_nominal"), _row(real, as_of, "curve_real")
    gilt_base = _gilt_values(gilt_cf, gilt_positions, as_of, nom, rea, 0.0, 0.0)
    gilt_pv01 = _gilt_values(gilt_cf, gilt_positions, as_of, nom, rea, BP, BP) - gilt_base
    gilt_ie01 = _gilt_values(gilt_cf, gilt_positions, as_of, nom, rea, 0.0, -BP) - gilt_base
    book = _swap_book(swap_positions, nom, 0.0)
    swap_mtm = sum(book.values())
    swap_pv01 = sum(_swap_book(swap_positions, nom, BP).values()) - swap_mtm
    if liab.pv01 == 0.0 or liab.ie01 == 0.0:
        raise ToolInputError("The liabilities have no rate or inflation sensitivity to hedge.")
    return HedgeRatios(
        as_of=as_of,
        liability_pv01=liab.pv01,
        liability_ie01=liab.ie01,
        gilt_pv01=gilt_pv01,
        gilt_ie01=gilt_ie01,
        swap_pv01=swap_pv01,
        swap_mtm=swap_mtm,
        interest_rate_hedge_ratio=(gilt_pv01 + swap_pv01) / liab.pv01,
        inflation_hedge_ratio=gilt_ie01 / liab.ie01,
    )


def funded_status(valuations: pd.DataFrame) -> FundedStatus:
    """The funded ratio at each valuation date: assets over liabilities, on the valuation basis.

    Args:
        valuations: Columns ``assets`` and ``liabilities`` (GBP m), one row per valuation date. Pass
            the dataset with the vintage the caller means (``valuations_latest`` or
            ``valuations_first``); a restated figure appears only in the vintage that holds it.
    """
    missing = [c for c in ("assets", "liabilities") if c not in valuations.columns]
    if missing:
        raise ToolInputError(f"valuations has no column {', '.join(missing)}.")
    frame = valuations[["assets", "liabilities"]].dropna()
    if frame.empty:
        raise ToolInputError("No valuation has both assets and liabilities.")
    points = [
        FundedPoint(
            valuation_date=pd.Timestamp(str(stamp)).date().isoformat(),
            assets=float(row["assets"]),
            liabilities=float(row["liabilities"]),
            funded_ratio=float(row["assets"] / row["liabilities"]),
        )
        for stamp, row in frame.iterrows()
    ]
    return FundedStatus(points=points, latest_funded_ratio=points[-1].funded_ratio)


def collateral_headroom(
    swap_positions: pd.DataFrame,
    nominal: pd.DataFrame,
    collateral: pd.DataFrame,
    as_of: str,
    shock_bp: float = 100.0,
) -> CollateralHeadroom:
    """Headroom of the cash collateral under a parallel rise in the nominal curve.

    The receiver book's value is revalued with the curve shifted up ``shock_bp`` (a rise is a loss
    for a receiver). Headroom is the cash held plus the book's net change, so a negative change
    uses cash. The margin the committee sets is not applied here.

    Args:
        swap_positions: Swaps by id, with ``notional``, ``fixed_rate``, and ``maturity_years``.
        nominal: Nominal zero curve, one row per month-end.
        collateral: Cash held by account, with the column ``cash`` (GBP m).
        as_of: The date, a row of the curve.
        shock_bp: The parallel rise in basis points, 0 to 1000.
    """
    if not 0.0 <= shock_bp <= 1000.0:
        raise ToolInputError("shock_bp must be between 0 and 1000.")
    nom = _row(nominal, as_of, "curve_nominal")
    base = _swap_book(swap_positions, nom, 0.0)
    shocked = _swap_book(swap_positions, nom, shock_bp * BP)
    if "cash" not in collateral.columns:
        raise ToolInputError("collateral has no column cash.")
    cash = float(collateral["cash"].sum())
    swaps = [
        SwapShock(
            swap_id=name,
            base_mtm=base[name],
            shocked_mtm=shocked[name],
            change=shocked[name] - base[name],
        )
        for name in base
    ]
    change = sum(s.change for s in swaps)
    return CollateralHeadroom(
        as_of=as_of,
        shock_bp=shock_bp,
        swap_mtm=sum(base.values()),
        shocked_swap_mtm=sum(shocked.values()),
        loss=max(0.0, -change),
        cash_held=cash,
        headroom=cash + change,
        swaps=swaps,
    )


def cashflow_match(
    cashflows: pd.DataFrame,
    gilt_cf: pd.DataFrame,
    gilt_positions: pd.DataFrame,
    nominal: pd.DataFrame,
    real: pd.DataFrame,
    as_of: str,
) -> CashflowMatch:
    """Gilt cash flows against liability cash flows, by calendar year, nominal GBP m.

    Linked amounts (liabilities and index-linked gilts) are indexed by breakeven to their payment
    date, so both sides are nominal. The surplus is assets less liabilities in the year; the
    cumulative surplus is the running sum, and the first shortfall is the first year it is negative.
    """
    nom, rea = _row(nominal, as_of, "curve_nominal"), _row(real, as_of, "curve_real")
    flows, _ = _flows(cashflows, as_of)
    liab = _nominal_by_year(flows, nom, rea, as_of, ["fixed", "linked"])
    later, linked = _gilt_legs(gilt_cf, gilt_positions, as_of)
    assets: dict[int, float] = {}
    for name in later.columns:
        leg = "linked" if bool(linked[name]) else "fixed"
        column = later[[name]].rename(columns={name: leg})
        for year, value in _nominal_by_year(column, nom, rea, as_of, [leg]).items():
            assets[year] = assets.get(year, 0.0) + value
    years: list[MatchYear] = []
    running = 0.0
    for year in sorted(set(liab) | set(assets)):
        surplus = assets.get(year, 0.0) - liab.get(year, 0.0)
        running += surplus
        years.append(
            MatchYear(
                year=year,
                liability=liab.get(year, 0.0),
                assets=assets.get(year, 0.0),
                surplus=surplus,
                cumulative_surplus=running,
            )
        )
    short = next((y.year for y in years if y.surplus < 0), None)
    return CashflowMatch(as_of=as_of, years=years, first_shortfall_year=short)


def _nominal_by_year(
    flows: pd.DataFrame, nom: pd.Series, rea: pd.Series, as_of: str, legs: list[str]
) -> dict[int, float]:
    totals: dict[int, float] = {}
    if flows.empty:
        return totals
    t = _years(flows.index, as_of)
    # exp((r_nominal - r_real) t) is the real discount factor over the nominal one, so the
    # indexation to the payment date is the ratio of the two curves' discount factors.
    n_tenors, n_rates = _tenors(nom)
    r_tenors, r_rates = _tenors(rea)
    indexation = discount_factors(t, r_tenors, r_rates) / discount_factors(t, n_tenors, n_rates)
    for leg in legs:
        if leg not in flows.columns:
            continue
        amounts = flows[leg].to_numpy(dtype=float)
        factor = indexation if leg == "linked" else np.ones(len(t))
        for stamp, value in zip(flows.index, amounts * factor, strict=True):
            year = int(pd.Timestamp(stamp).year)
            totals[year] = totals.get(year, 0.0) + float(value)
    return totals


__all__ = [
    "BP",
    "CashflowMatch",
    "CollateralHeadroom",
    "FundedStatus",
    "HedgeRatios",
    "LiabilityRisk",
    "ToolInputError",
    "cashflow_match",
    "collateral_headroom",
    "funded_status",
    "hedge_ratios",
    "liability_risk",
]
