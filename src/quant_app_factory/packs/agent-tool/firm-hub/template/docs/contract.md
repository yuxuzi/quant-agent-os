# Timing and accounting contract

<!-- Fill every "Desk rule" cell; where it differs from "QAOS", say who handles the difference (the
firm's runner, a finding, or a change of desk rule). The worked bars below are QAOS's own, checked by
tests/test_contract_bars.py; add the desk's hand-calculated bar and test wherever the desk rule differs. -->

| | |
| --- | --- |
| Books covered | (the first book or two; others added by amendment) |
| QAOS release | (the tag `pyproject.toml` pins) |
| Legacy reference | (the legacy system's revision each book is compared with) |
| Status | DRAFT |

| Signed off by | Role | Date |
| --- | --- | --- |
| | Head of research | |
| | Head of risk | |
| | Hub owner (engineering) | |

A change to this page after sign-off is a new version with its own sign-off. Each rule has a test; a rule without
one is not in force.

## How bars are counted

**Bar t** is the close of day t, and return row t is the move into that close. A rule deciding at bar t sees return
rows 0 to t and nothing later. QAOS's result arrays (`held`, `gross`, `net`, `costs`, `cash`) have one extra start
row, so bar t's figure is at index `t + 1`.

All worked bars use one example: two assets A and B, a target of 60% A / 40% B, a cost of 10 bp per unit of one-way
turnover, a trading lag of 1, and these returns:

| Bar | 0 | 1 | 2 | 3 | 4 |
| --- | --- | --- | --- | --- | --- |
| A | +1% | +2% | −1% | 0% | +1% |
| B | −2% | +1% | +3% | +1% | 0% |

The rule decides the target at bar 1, holds (returns None) at bar 2, and decides it again at bar 3.

---

## 1. Timestamps and lag

| | |
| --- | --- |
| QAOS | decide at the close of bar t on data to t; trade at the close of bar t + `lag`; first earn bar t + `lag` + 1. `lag=1` by default. An estimator's own lag (for example `vol_target_scale(lag=1)`) is separate from the trading lag. |
| Desk rule | |
| Test | `test_lag_first_return` |

**Worked bar.** Decided at bar 1, traded at the close of bar 2, first earned over bar 3:
0.6 × 0% + 0.4 × 1% = **0.0040** gross.

## 2. Fees

| | |
| --- | --- |
| QAOS | `cost_bps` per unit of one-way turnover, turnover = Σ\|Δw\| / 2, charged on the first bar the new book earns. `net = gross − costs − holding_costs`. |
| Desk rule | (base: notional traded or turnover? per asset class? when does it accrue?) |
| Test | `test_fee_on_first_bar` |

**Worked bar.** From cash to 60/40: turnover (0.6 + 0.4) / 2 = 0.5; cost 0.5 × 10 bp = **0.0005**; net over bar 3 =
0.0040 − 0.0005 = **0.0035**. Note: 10 bp per unit of one-way turnover is 5 bp of traded notional.

## 3. Holdings: the drifted book

| | |
| --- | --- |
| QAOS | between trades a weight drifts by its asset's return over the book's **net** growth, so fees reduce the drifted book. The rule sees it as `history.drifted`. A cost is paid from cash, so a fully invested book holds slightly more than 1 after a costly bar. |
| Desk rule | (the legacy optimiser's drift is fee-free: reconcile here) |
| Test | `test_drift_is_net_of_fees` |

**Worked bar.** At the close of bar 3:
A = 0.6 × 1.00 / 1.0035 = **0.597907**; B = 0.4 × 1.01 / 1.0035 = **0.402591**; together 1.000498.

## 4. Final bar

| | |
| --- | --- |
| QAOS | a trade due after the last bar is never executed and has no turnover or cost. The decision is kept in `result.decisions`. |
| Desk rule | (executed, reported, or dropped?) |
| Test | `test_final_bar_trade_not_executed` |

**Worked bar.** The bar-3 decision trades at the close of bar 4, the last bar, so bar 4 earns the drifted book:
0.597907 × 1% + 0.402591 × 0% = **0.005979**, turnover **0**.

## 5. Cash and financing

| | |
| --- | --- |
| QAOS | with `cash_return`, the balance not held in `funded` assets (1 − Σw) earns it each bar; a negative balance pays it plus `financing_spread`. Cash is in `gross` and reported as `cash`. A borrowed balance's base rate is financing. |
| Desk rule | (rate source, day count, spread, which assets are funded) |
| Test | `test_cash_accrual_and_borrowing` |

**Worked bar** (cash 1 bp a bar, no spread). Bars 0–2 all cash: **+0.0001** each. Bar 3 fully invested: **0**.
Bar 4: balance 1 − 1.000498 = −0.000498, so −0.000498 × 0.0001 = **−4.98e-8**.

## 6. Closed bars (holidays, halts)

| | |
| --- | --- |
| QAOS | declared with `walk_forward(closed=...)`, bars by assets; never inferred from a missing value. A closed bar's return is 0; a trade due there waits for the next open close. In a portfolio, `PortfolioLeaf.closed` is the same: one flag per bar, or one per bar and asset. |
| Desk rule | (calendar source per market) |
| Test | `test_closed_bar_delays_trade` |

**Worked bar** (bar 2 closed for both assets, its returns 0). The trade due at the close of bar 2 waits for bar 3,
so the book first earns over **bar 4**, not bar 3; turnover 0.5 is booked there.

## 7. Delistings

| | |
| --- | --- |
| QAOS | declared with `walk_forward(listed=...)`. The rule sees `history.listed` and must hold 0 from the bar after the last listed one (the contract checks it). A position in an asset whose price stops earns a delisting return of **−30% once** and is written off at no cost (`forced_exits`); `walk_forward(delisting_return=)` sets another (0.0 for an expiring future, as `sim.run.walk` does). An asset `listed` declares gone is written off even when its price stops on the run's last bar; stale post-delisting returns from the feed are ignored. |
| Desk rule | (the desk's delisting loss; if not −30%, record a QAOS finding) |
| Test | `test_delisting_writes_off_at_minus_30`, `test_delisting_on_the_last_bar_is_written_off`, `test_stale_flat_returns_after_a_delisting_are_ignored` |

**Worked bar** (B last listed at bar 3, the example extended by a bar 5 of +2% A). Over bar 4:
0.597907 × 1% + 0.402591 × (−30%) = **−0.114798**; B is forced out.

**On the last bar** (the same, with the run ending at bar 4): the write-off is the same, −0.114798 over bar 4 with B
forced out, because `listed` declares the delisting. Without `listed`, a price missing only on the last bar is a late
report: it earns 0 and nothing exits.

## 8. Bands

| | |
| --- | --- |
| QAOS | no built-in band. A rule that returns None keeps the drifted book, so a tracking-error or drift band is the rule's own test of `history.drifted` against its target, at decision time. |
| Desk rule | (band measure, width, checked at decision or execution) |
| Test | the desk's own, in `tests/known_answers/` |

## 9. Latest target versus held book

| | |
| --- | --- |
| QAOS | a served target is the registered strategy's weight at the last bar; the held book is the run's `held`. With `lag=1` they differ by one bar's trade. |
| Desk rule | (which one each report and each served tool shows) |
| Test | round D's "served equals run" test |

## 10. Returns and currency

| | |
| --- | --- |
| QAOS | `returns` are in the book's currency. In a portfolio leaf with `local_returns` and `fx_returns`, `returns = (1 + local)(1 + fx) − 1`, P&L splits into price and fx, and `fixing` names the source. |
| Desk rule | (base currency; AM or PM fixing; hedged or not) |
| Test | a known answer in `tests/known_answers/` (one FX conversion) |

---

## Differences and who handles them

| Rule | Desk differs how | Handled by (firm runner / finding id / desk change) |
| --- | --- | --- |
| | | |
