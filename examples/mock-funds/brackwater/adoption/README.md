# 1.1.0's first customer: what the Brackwater round found

A fictional firm, Brackwater Multi-Asset, adopted qaos 1.1.0 the way a customer would, following
[the adoption plan](../../../../docs/plans/adoption-1.1-brackwater.md): it installed only the `v1.1.0` tag,
generated its projects with `qaos app new`, kept its code in its own repository (`quanthub`, now `quant-hub`; local and never
pushed), and rebuilt its legacy multi-asset model step by step against that model's saved runs. qaos did not
change during the round. Each gap became a finding, worked around in the firm's code and counted. All 47
findings are in [FINDINGS.md](FINDINGS.md), BA-01 to BA-60 (the numbering skips between phases). The second
round (Oracle data and three more families, 1.2.0) is [round-2.md](round-2.md), and the third (deploying on
the fund's own server with less work, 1.3.1) is [round-3.md](round-3.md); the fourth (upgrading it to 1.3.2) is
[round-4.md](round-4.md); the fifth (migrating it to 1.4's published snapshot) is [round-5.md](round-5.md).

## What was built

| Project | What | Tests |
| --- | --- | --- |
| legacy oracle | 1,186 lines: configuration-driven pipeline, strategies as `eval` expressions, two nesting levels, AM/PM fixings, two vendors with precedence and corrections, fees, a tracking-error band, linked attribution, Excel and a trading worksheet | 18 |
| `qh-data` | the delivery mapped to the standard tables; quality rules; the firm's cross-file checks | 72 |
| `qh-core` | the firm's shared code (621 lines): loading, conventions, signals, covariance, risk, attribution | 64 |
| `qh-strategies` | four strategies replacing the legacy expressions, in one store | 68, 3 xfail |
| `qh-sim` | the portfolio file, sleeves on `walk_forward`, parents, look-through, the pipeline, the legacy outputs | 75, 13 xfail |
| reports | performance (two audiences) and risk, reading the simulation | 57 and 25 |
| `qh-server` | the strategy store and a read-only `msp` app, four tools | 15, 1 xfail |

A fresh clone passes every project. Each expected failure is strict and names its finding and measured size. A
tutorial for the firm's developers and analysts (seven chapters for developers, and five steps for analysts, three of them their own chapters) is in the firm's
repository.

## How close the rebuild is

- **Shared code**: every function equals the legacy model's to 3e-17 (loading, conventions, signals, covariance,
  risk, attribution).
- **Strategies**: target weights equal the legacy targets at every decision date (0.0); the trend sleeve trades
  on exactly the legacy model's 290 days.
- **Simulation without fees**: NAV, books, P&L by source, and all 3,140 trades equal the legacy engine's to 4e-15.
- **With fees**: NAVs within 9e-6 over two years. `walk_forward` drifts a book between trades without deducting
  that day's fees (BA-40); the zero-fee run proves it is the only difference.
- **Claude Code over the firm's server** answered the desk's three questions from served tools alone, and found a
  bug no test had: the simulation ran a strategy with a parameter the store did not hold, so the served target
  disagreed with the held book (BA-58).

## Firm code that works around qaos

About 400 marked lines. Most of it is one reader: Quant Toolbox reads only wide tables, and vendor files are long
(BA-23, 153 lines). The rest is the mapping's missing join (BA-10), the store's builders that see only prices
(BA-30, 41 lines), a usable-asset mask for delistings (BA-33), and small blocks elsewhere.

## Recommended next

**1.1.1, fixes without new public names** (decision 0035):

| Finding | Fix |
| --- | --- |
| BA-31 | `assert_strategy_contract` accepts a rule that returns `None` to keep its book (a 1.1.0 feature its own contract refuses) |
| BA-21 | `ewma_covariance` refuses or names a missing return instead of reading it as zero |
| BA-24, BA-16 | `align_to_calendar(fill="each")` and `missing_values` say when a gap at a series' start or end is left |
| BA-20 | `period_ends(..., "W")` counts a last session that falls on a Friday |
| BA-27 | `periods_per_year` annotated as a float where the metrics accept 252 / 5 |
| BA-01, BA-03, BA-19, BA-35 | the packs: quant-apps 3.0.1 bundled; the hub's strategy store gets `serve` by default, as the bundled one does; generated projects give `mypy` its targets |
| BA-02 | the factory asks for, or refuses, the placeholder author |

**1.2, new names or changed results**, each to be decided:

| Finding | Proposal |
| --- | --- |
| BA-40 | fees reduce the drifted book (changes results with costs; opt-in or a minor's documented change) |
| BA-23, BA-10, BA-11, BA-18 | a long-table reader; a mapping join from vendor ids; `as_of` on `prices`; more `securities` columns |
| BA-12 | an FX fixings standard table (BW-19, plan item C1) |
| BA-30, BA-34 | store builders that receive the market, not only prices; a strategy run on its own returns table |
| BA-58 | a warning when a strategy is walked with parameters other than the store's |
| BA-59, BA-60 | `qaos keys list` and `revoke`; generated workspace members that inherit the root's pins |
| BA-14, BA-15 | quality rules across two sources, and against an instrument master |

The firm-owned findings (BA-25, BA-26, BA-51, BA-53 to BA-55) are about the legacy model or the firm's own
setup and need nothing from qaos.
