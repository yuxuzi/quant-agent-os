# The fourth Brackwater round: upgrading the hub to 1.3.2

Round 4 upgraded the hub that [round 3](round-3.md) built on 1.3.1, on Brackwater's warehouse (`BW_MKT`, mocked with
SQLite). It was the first `qaos hub upgrade` from a git pin. 1.3.2 closed two of the limits round 3 left open and made a
portfolio leaf run exactly as its strategy's walk runs alone. Findings BA-140 to BA-144 continue the numbering.

## The upgrade, as run

| Step | Command | Measured |
| --- | --- | --- |
| Upgrade | `qaos hub upgrade <candidate commit>` | the pin moved from `v1.3.1` on both lines and relocked; sync, ruff, format, and mypy passed; pytest: 1 failed, 34 passed |
| The one failure | `tests/test_contract_bars.py::test_delisting_on_the_last_bar_is_not_written_off` | the tripwire round 3 wrote for this change, failing as it was meant to |
| Migrate | copy the template's `tests/test_contract_bars.py`, `docs/contract.md`, and `bw/sim/portfolio.py` (rendered) | 35 passed, 3 skipped; ruff, format, and mypy clean; `eq_rp` parity unchanged |
| Portfolio against its walks | each leaf of `config/portfolios/example.toml` against `bw.sim.run.walk` | final NAV equal (difference 0.0) for both leaves |

On Brackwater's data the 1.3.1 portfolio already matched its walks, because no example position was held into a
delisting and no rebalance fell on a full holiday. On the template's demo warehouse, which delists one instrument,
1.3.1's leaves were 1.1e-5 (trend) and 1.4e-5 (carry) below their walks; 1.3.2's equal them to 1.6e-16.

## What 1.3.2 took from the rounds

| Finding | What the round hit | In 1.3.2 |
| --- | --- | --- |
| BA-140 | With `listed=` declaring an instrument gone, a price that stops only on the run's last bar was read as a late report: it earned 0 and was not forced out (round 3's tripwire) | written off at `delisting_return` on that bar; without `listed` it is still a late report |
| BA-141 | A portfolio leaf's `closed` was one flag per bar, so instruments on different calendars needed their own leaves | a leaf takes `closed` per bar and instrument, and is closed to its parent only when every instrument is |
| BA-142 | A leaf needed finite returns, so the template filled an unlisted bar with 0 and the leaf paid to leave a delisted instrument that its walk wrote off for free | `PortfolioLeaf.delisting_return`, and NaN where not listed: a leaf runs exactly as `Store.walk` |
| BA-143 | Connecting Oracle meant editing `Warehouse.engine` to add `session_sql` | `[connection] session_sql` in `config/warehouse.toml`; an unknown key is refused |
| BA-144 | `qaos hub upgrade` to a commit printed a release-notes link that does not exist | a commit pin links the commit |

## Still open

- **A holiday's FX move.** A closed bar's return must be 0 (decision 0046), so a non-USD instrument's FX move on its
  own market's holiday cannot be declared closed. Round 3's carried closes without holidays still reproduce the legacy
  model exactly. Changing the zero rule waits for 1.4 and its own decision record.
