# 1.0.8: compare two tables, and a data-quality pack

Status: accepted on 2026-12-13, with the owner's two decisions below. The owner decided on 2026-12-12 that the [comparison plan](quant-toolbox-compare.md)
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
| Compare, C1 to C4 | `qf.shape`, `qf.to_wide`, `qf.compare` and `Comparison`, `qf.ids`, the six cause tests, `normalize=True`, `[compare]` in `qf.Rules`, a tutorial chapter | Done: #194, #197, #198, #199; the fix round after the census round, #207 |
| Census vendors, C5 | A `vendor_pair` habit for ten census funds, and a census round at it | Done: 125 funds, 35 vendor pairs (#201); the round (#204) met the bar after #207 and #208: 72 of 72 causes, 175 of 175 breaks, no other break |
| The pack, K1 to K5 | `quant-data` 1.0.0 with the profile `data-quality` (experimental), registered as a built-in template in `quant_app_factory` | Done: #195, #196, #200, #203; census findings fixed in #208 (P-3 deferred to 1.1) |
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
| 7 | C5 and K5: the census grows to 125 funds (decision 2); the `vendor_pair` habit at the 25 new funds and ten existing ones; then one census round that adopts the pack at those 35 funds and compares their vendor pairs | fund-round agents | Every planted systematic difference named as its cause, all five real breaks found, no other break; each correction a user makes recorded as a finding, each `bug` fixed or listed here as deferred |
| 8 | Release candidate on `release/1.0.8`: Quant Toolbox from main; the pack and its registration; 1.0.8 in lockstep for qaos, Quant Toolbox, and every served tool; packs whose files changed bump their versions; `quant-data` at 1.0.0; changelogs dated | me, `full-ci` | The full matrix passes; every generated profile, `data-quality` included, passes its lifecycle |
| 9 | The owner's tag; then the release workflow, an install in a clean home folder, `pack check --lifecycle`, mirrors (`quant-data` a new public repository), one hub pull request, and the merge back into main | owner, then me | As for 1.0.7; creating the repository and the listing waits for the owner's go-ahead |

## Versions, and a merge back without conflicts

`release/1.0.8` takes Quant Toolbox whole from main, so main's toolbox must hold nothing that is not 1.0.8; and
the merge-backs of 1.0.6 and 1.0.7 conflicted in the same files each time (the changelogs, the tool lock, the
version numbers, `uv.lock`). These rules keep both clean.

1. **Main's Quant Toolbox carries only 1.0.8 work until the release candidate.** A 1.1-only toolbox change waits
   on its branch until step 8 has synced the toolbox. At step 8, `git diff v1.0.7 main -- packages/quant-toolbox`
   lists only #189, #191, and C1 to C4; anything else is taken out or the owner is asked.
2. **Version numbers change only on `release/1.0.8`, at step 8, never on main.** Main stays at 1.0.7 until the
   merge back. The places that carry the version are: `pyproject.toml` and `packages/quant-toolbox/pyproject.toml`;
   `.claude-plugin/plugin.json`; `scripts/tool-versions.lock` and `docs/tools-changelog.md`; the install pins in
   `README.md`, `docs/getting-started.md`, `docs/first-result.md`, `docs/products/quant-app-factory.md`,
   `docs/products/quant-toolbox.md`, `docs/tutorials/toolbox/README.md`, and `packages/quant-toolbox/README.md`;
   each pack's `questions.yml` default source (`@v1.0.7` in `agent-tool`, `quant-apps`, `quant-baseline`, and
   `quant-data` from K1); and `uv.lock`. At step 8 a search for `1.0.7` outside the changelogs and census
   findings must find nothing.
3. **Packs.** `quant-data` is 1.0.0 from K1 and stays there through 1.0.8. The other packs bump a patch version
   at step 8 only because their default source moves to `v1.0.8`, each compared against its published mirror.
4. **Changelogs.** On main, each step's entry goes under Unreleased: in Quant Toolbox's changelog, whose
   Unreleased is then all 1.0.8 by rule 1; in the root changelog, only the `quant-data` template name. At step 8,
   the release branch dates them as `[1.0.8]`. The merge back takes the release side for `packages/quant-toolbox`
   (code identical but for the version), adds the root `[1.0.8]` section below Unreleased, and removes the
   `quant-data` line from Unreleased, so no entry appears twice.
5. **Generated files are regenerated, never merged by hand.** After resolving the merge back:
   `uv run python scripts/tool_lock.py --update` (every served tool at 1.0.8 with main's schemas, decision 0039),
   `uv lock`, and `uv run python scripts/client_bundles.py` if a skill changed. Then the full checks.

## Dependency check (step 0), 2026-12-13

Wheels only, `uv pip compile --only-binary :all:` for the generated project's set (`numpy`, `pandas>=2.2`,
`pygal`, `plotly>=7,<8`, `openpyxl`, `pandera>=0.30,<1`, `pyarrow`, `typer`, `jupyterlab`, `ipykernel`,
`jupytext`): it resolves on Python 3.11, 3.12, 3.13, 3.14, and 3.15 on Linux x86_64, macOS arm64, and Windows
x86_64, with no conflict and no source build. Resolved: pandas 3.1.2, numpy 2.5.5 (2.4.6 on 3.11), pandera
0.36.0, pyarrow 26.0.1, plotly 7.2.0, jupyterlab 4.6.7. No dependency moves to an optional group. Our own lock
tests with pandas 3.0.6, so the run on real input is what shows pandas 3.1 works.

On real input (two tutorial return files, Python 3.11 and 3.15, pandas 3.1.2): `load_csv`, `qf.check` (with a
pandera schema too), `qf.fix`, a Parquet round trip (equal values; the index unit becomes milliseconds), and a
plotly and a pygal chart all pass, with no warning from Quant Toolbox code. `jupytext --execute` on a percent
script fails until the environment has a kernel registered, so K2 registers the project's own kernel (or runs
the notebooks' tests without one) and says how in the project's README.

## Exit criteria

- The full matrix passes on the release candidate, and every census test that passed at 1.0.7 still passes.
- Quant Toolbox's API lock changes only by added names, each with a changelog entry.
- The generated `data-quality` project passes its lifecycle (sync, ruff, format, strict mypy, pytest) on every
  supported Python, offline, and carries no copy of Quant Toolbox.
- Step 7's census round has no open `bug`.

## Decisions (taken by the owner on 2026-12-13)

1. **If the pack is not ready, ship compare alone** (as recommended). If step 7 leaves an open `bug` in the pack,
   1.0.8 ships the comparison and the toolbox fixes, and the pack moves to 1.0.9.
2. **Grow the census to 125 funds for step 7** (against the recommendation). Step 7 first adds 25 funds, each
   with a vendor file of its own in the `vendor_pair` habit, alongside the ten existing funds that gain one. The
   round adopts the pack at the 25 new funds and the ten, and every census test that passed at 100 funds still
   passes at 125.

## Out of scope

Everything in the [1.1 plan](release-1.1.md): studies and the gate, the run ledger, the mapping as a promise, the
schema enums, the legacy loop, `qaos connect claude-desktop`, the platform reading `Successor`, and the applications
at 1.1. The comparison plan's "Later" items stay later.
