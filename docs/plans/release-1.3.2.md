# Release 1.3.2

A patch release. The owner delegated its scope and release (2026-12-27).

## Goal

A firm that adopts the platform hits no limit it has to work around. Brackwater's adoption is the measure, as it was
for 1.3.1. The third round ([round 3](../../examples/mock-funds/brackwater/adoption/round-3.md)) left three limits open.
1.3.2 closes the two that fit in a patch, and makes a portfolio leaf run exactly as its strategy's walk runs alone.

## Scope

| Id | Change | Measure |
| --- | --- | --- |
| BA-140 | `walk_forward(listed=)` writes off a declared delisting on the run's last bar (toolbox `bar_returns(delisted=)`, `run_backtest(delisted=)`) | the contract's rule 7 worked bar, ending on the delisting bar: -0.114798, B forced out |
| BA-141 | `PortfolioLeaf.closed` per bar and asset; the leaf is closed to its parent only when every asset is | a leaf with one market shut and one bar all shut runs; a nonzero closed return is refused |
| BA-142 | `PortfolioLeaf.delisting_return`, and NaN returns where a leaf's instrument is not listed | a leaf's NAV equals `Store.walk`'s with the same masks and delistings: 0.0 |
| BA-143 | Firm-hub template: `[connection] session_sql` in `config/warehouse.toml`; the portfolio passes the walk's masks | connecting Oracle edits only config; each example leaf equals its walk |

## Not in 1.3.2

- **A holiday's FX move.** A closed bar's return is 0 (decision 0046's one zero rule), so a non-USD instrument's FX
  move on its own market's holiday cannot be declared closed. Carried closes without holidays reproduce the legacy
  model exactly (measured in round 3). Changing the zero rule changes a decision and every result that relies on it,
  so it waits for 1.4 and its own decision record.

## Gate

The same gate as 1.3.1, on the release candidate:

- the local suite, lint, format, and types; the full CI matrix (`full-ci`);
- Brackwater round 4: the hub upgraded with `qaos hub upgrade` (its first real run from a git pin), all checks, and the
  `eq_rp` parity unchanged;
- the census of 125 mock funds over 20 seeds with no unclassified verdict, and Brackwater's parity checks over 20
  seeds;
- `pack_lifecycle.py` and `qualify_release.py` against the pushed candidate.

Then: version 1.3.2 in lockstep, packs bumped where they differ, tag, release, mirrors, one hub PR.
