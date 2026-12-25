# The second Brackwater round: Oracle data and three more families (1.2.0)

The same fictional firm, Brackwater, brought the rest of its quant work to its hub (`quant-hub`, renamed from `quanthub`; local and never
pushed): its market data in an Oracle database instead of files, and three more families of strategy beside the
multi-asset book of [the first round](README.md). This time qaos changed during the round, as the owner asked:
each gap that every firm would hit went into [release 1.2.0](../../../../docs/plans/release-1.2.md), and the firm's
code moved onto it. Findings BA-70 to BA-118 continue the first round's numbering.

## What was built

| Family or part | What | Parity with the frozen legacy |
| --- | --- | --- |
| Oracle warehouse | the vendor files loaded into an Oracle-shaped database (upper-case schema `BW_MKT`, `DATE` and `NUMBER` columns, empty text as NULL), mocked with SQLite and read through `quant_toolbox.data.sql`; the warehouse path and the files path give the same market, field by field | simulation outputs byte-identical |
| Multi-speed trend | `trend.mst`, `trend.macro`, `trend.carry_raw`, `trend.spreads`, and `trend.pure` (the combination and four risk layers, each emitted), on 1,300 rows | all stages at 1e-12 |
| Positioning commodity trend | `positioning.tier1`, `tier12`, `tier123`, `tier12u`: a stochastic of published positioning, a long/short/flat state with a minimum hold, vol-scaled tiers, holiday drift | tier 1: 4.2e-17 on targets, 8.7e-19 on P&L |
| Hedged equity | protective-put ladders, collars, and a shadow-account pair, replayed from holdings, not traded: no approved rule selects or sizes a hedge, so nothing is registered | exact, except where the desk's own netting is wrong (BA-103) |

## What qaos 1.2.0 took from it

| Finding | In 1.2.0 |
| --- | --- |
| The common maths of the families was firm code in every hub | `quant_toolbox.signals` (crossover in analytic standard errors, bounded response, weighted z-score, stochastic, hysteresis, hold state, drift); risk caps (inverse-vol weights, vol targeting, ex-ante vol, historical VaR, per group); option payoffs; `research.zscore_by_group` (BA-114) |
| Builders saw only prices, so inputs were read outside the contract (BA-30, BA-86) | `BuilderInput` and `Store(series=...)`: the contract perturbs the inputs after each cut |
| A store's series bound every strategy in it to their rows (BA-110) | only strategies whose builder reads series are held to them |
| A simulation could run settings the store does not serve (BA-58 of the first round) | `Store.check` and `walk_forward(..., store=)` |
| Oracle's session state (schema, NLS formats) had no hook (BA-76) | `connect(..., session_sql=[...])` |
| `SqlDataset` could not be read from TOML (BA-77) | `read_sql_datasets` |
| A refused repeated pair did not name its rows (BA-74) | the refusal names the result rows |
| A hub took seven commands and hand edits | `qaos app new agent-tool/firm-hub` |
| A "firm tools" example to copy beside qaos | removed: a firm's code lives in its hub |

## What stays the firm's

The desk's own rules (transition matrix, drawdown control, smoothing, the trade-aware carry optimiser, costs), the
option repricer, and the Oracle column types. An Oracle `NUMBER(18,8)` rounds closes by up to 5e-9 (BA-78), so 1e-12
parity holds only on `BINARY_DOUBLE` columns or at a stated tolerance. Two open items for a later release: a contract
check that reads a store's own series from the command line (BA-96), and a standard FX fixings table (BA-12).
