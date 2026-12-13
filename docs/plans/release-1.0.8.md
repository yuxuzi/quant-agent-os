# 1.0.8: compare two tables, and a data-quality pack

Status: proposed on 2026-12-13. The owner decided on 2026-12-12 that the [comparison plan](quant-toolbox-compare.md)
and the [data-quality pack](data-quality-pack.md) ship in 1.0.8, and asked for 1.0.8 before 1.1. This plan does not
authorize a release; the tag waits for the owner's word.

## Why a 1.0.x before 1.1

1.1 still needs its platform steps (the loaders and risk reading `Successor`, the applications at 1.1) and the
owner's part (the sealed seeds, the written decision that the mapping holds), so it is weeks away. What 1.0.8
carries changes only Quant Toolbox and adds a pack: no platform public name, no served tool, no permission. It can
ship from 1.0.7 the way 1.0.5 to 1.0.7 shipped, and a firm gets the comparison and a working data-quality project
now instead of after the milestone.

As for 1.0.7, `release/1.0.8` is cut from the tag `v1.0.7`, so main's unreleased 1.1 work (studies, the run ledger,
the schema enums, the mapping as a promise, the legacy loop) does not ship early. Since `v1.0.7`, main changed
Quant Toolbox only by the code-review fixes below, and `src/quant_app_factory/packs` not at all, so both carry over
without 1.1 code.

## What 1.0.8 carries

| Part | What | Where it is today |
| --- | --- | --- |
| Quant Toolbox fixes | `cleaning` plans bound to their table, malformed plans refused by name, a refused `fix` writes nothing, a CSV row's physical line (#189); `Notifier` redacts secrets from every field, one missing-return convention in risk shares (#191) | On main, Unreleased |
| Compare, C1 to C4 | `qf.shape`, `qf.to_wide`, `qf.compare` and `Comparison`, `qf.ids`, the six cause tests, `normalize=True`, `[compare]` in `qf.Rules`, a tutorial chapter | Not started |
| Census vendors, C5 | A `vendor_pair` habit for ten census funds, and a census round at it | Not started |
| The pack, K1 to K5 | `quant-data` 1.0.0 with the profile `data-quality` (experimental), registered as a built-in template in `quant_app_factory` | Not started |
| Publishing, K6 | The `quant-data` mirror repository and its hub listing | Waits for the owner at release |

`qaos app create` gains one template name, `quant-data`. That is the only change outside Quant Toolbox and the
packs; it is listed in the changelog under Added.

## Steps

Work lands on main first, one pull request per step, CI on Python 3.12 only, then moves to `release/1.0.8`: Quant
Toolbox as a whole (as 1.0.7 did), the pack and its registration by cherry-pick.

| # | Step | Who | Done when |
| --- | --- | --- | --- |
| 0 | Dependency check (pack decision 3): `jupyterlab`, `ipykernel`, `jupytext`, `pyarrow`, and the toolbox's `pandera` and `interactive` extras tried on real input, wheels checked for Python 3.11 to 3.15 | me | A table in the pack plan; any dependency without a 3.15 wheel moved to an optional group and the owner told |
| 1 | C1 shapes | worker | The comparison plan's C1 criteria |
| 2 | K1 the pack and profile, without notebooks and compare (in parallel with 1 to 3) | worker | Rendered offline, the project passes its lifecycle on every supported Python; `tests/factory` renders and runs it |
| 3 | C2 compare | worker | Known answers on planted frames; 2,000 dates by 500 ids under one second |
| 4 | C3 causes | worker | Each cause found on a planted pair, none on noise inside the tolerance |
| 5 | K2 notebooks, K4 `run` and the reports | worker | Each notebook runs on the sample; exit codes and `summary.json` match on the clean, planted, and broken samples |
| 6 | C4 integration, K3 the `compare` component | worker | `source_mismatch` unchanged on every `quality.scenarios` case; the chapter runs; `test_compare` passes; API lock and changelog |
| 7 | C5 and K5: the `vendor_pair` habit, then one census round that adopts the pack at ten funds and compares their vendor pairs | fund-round agents | Every planted systematic difference named as its cause, all five real breaks found, no other break; each correction a user makes recorded as a finding, each `bug` fixed or listed here as deferred |
| 8 | Release candidate on `release/1.0.8`: Quant Toolbox from main; the pack and its registration; 1.0.8 in lockstep for qaos, Quant Toolbox, and every served tool; packs whose files changed bump their versions; `quant-data` at 1.0.0; changelogs dated | me, `full-ci` | The full matrix passes; every generated profile, `data-quality` included, passes its lifecycle |
| 9 | The owner's tag; then the release workflow, an install in a clean home folder, `pack check --lifecycle`, mirrors (`quant-data` a new public repository), one hub pull request, and the merge back into main | owner, then me | As for 1.0.7; creating the repository and the listing waits for the owner's go-ahead |

## Exit criteria

- The full matrix passes on the release candidate, and every census test that passed at 1.0.7 still passes.
- Quant Toolbox's API lock changes only by added names, each with a changelog entry.
- The generated `data-quality` project passes its lifecycle (sync, ruff, format, strict mypy, pytest) on every
  supported Python, offline, and carries no copy of Quant Toolbox.
- Step 7's census round has no open `bug`.

## Decisions for the owner

1. **If the pack is not ready, ship compare alone.** Recommend: if step 7 leaves an open `bug` in the pack, 1.0.8
   ships the comparison and the toolbox fixes, and the pack moves to 1.0.9. The alternative is to hold 1.0.8 for
   the pack.
2. **Grow the census for step 7.** Recommend not: the `vendor_pair` habit uses ten of the 100 funds. The
   alternative is 25 more funds (125) with vendor files of their own.

## Out of scope

Everything in the [1.1 plan](release-1.1.md): studies and the gate, the run ledger, the mapping as a promise, the
schema enums, the legacy loop, `qaos connect claude-desktop`, the platform reading `Successor`, and the applications
at 1.1. The comparison plan's "Later" items stay later.
