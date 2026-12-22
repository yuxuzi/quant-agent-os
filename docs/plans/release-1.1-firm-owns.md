# 1.1: what a firm owns survives an upgrade

Status: accepted on 2026-12-21. The owner took [decision 0044](../decisions/0044-what-a-firm-owns.md) for
1.1.1, then moved it into 1.1.0 the same day, since 1.1.0 was not yet tagged. These steps join
[1.1's plan](release-1.1.md), and its release candidate is redone after them. Work starts on the owner's decisions
below as recommended; the owner may change them before the steps they touch. This plan does not authorize a
release; the tag waits for the owner's word.

Done on 2026-12-22 for 1.1.0 (see [1.1's plan](release-1.1.md#where-11-stands-2026-12-19)).

## Why

qaos is deployed in a firm's own facilities, and the firm changes what it was given. Decision 0044 draws the
line that lets it upgrade without a merge: the firm owns content (its functions, strategies, rules, data
adapters, settings, tests, and the list of what it serves), and the platform owns behaviour. Today three things
cross that line:

- the `quant-strategies` pack generates about 330 lines of the platform's behaviour (`server.py` and
  `backtest.py`), which no qaos fix can reach once a store is generated;
- generated code registers tools three ways (`FirmApp.expose`, `@tool` with hand-written models, and a
  `ToolRegistry`), so a firm with two projects learns two styles;
- nothing generates a firm's server; a firm copies `examples/firm-tools`.

## When

Before the 1.1.0 tag, on main. 1.1's release candidate (#244) stands for everything else; it is redone at step
8 with these changes. Packs whose 1.1.0 version has not shipped take the major version here instead: the
`quant-strategies` 1.1.0 and `agent-tool` 1.1.9 of the candidate become 2.0.0, without an extra release
between.

## What changes

| Piece | Today | 1.1.0 |
| --- | --- | --- |
| Store behaviour | `backtest.py` in each generated store | `quant_strategies`, a new product: a `Store` of strategies and builders, with `weights` and `backtest` that refuse an unknown name with the known ones, check rebalance codes, warn on missing values, and summarise |
| Store serving | `server.py`, 95 generated lines | `quant_strategies.strategy_store(store) -> FirmApp`, serving `list_strategies`, `strategy_weights`, and `strategy_backtest` with the same results; the strategy named by a string |
| Generated store | `store.py`, `backtest.py`, `server.py`, `cli.py` | `store.py` builds the `Store`; `server.py` is three lines; `cli.py` calls the `Store`; no `backtest.py` (`quant-strategies` 2.0.0) |
| Registration in packs | `FirmApp`, `@tool`, `ToolRegistry` | `FirmApp` only; every serving project exports `app` from `<package>/server.py` |
| A firm's server | copied from an example | the `firm-server` profile in the `agent-tool` pack |
| The changelog | one log | a **For firms** section in each release |

## Steps

Work lands on main, one pull request per step, CI on Python 3.12 only; the release candidate gets `full-ci`.

| # | Step | Who | Done when |
| --- | --- | --- | --- |
| 0 | Decision 0044, the amendment to 0035, and this plan | me, owner | Merged |
| 1 | The Quant Strategies product, `src/quant_strategies`, with `Store` (the behaviour of the pack's `backtest.py`, moved) and the strategy protocol, its examples, and `assert_strategy_contract` (moved from Quant Toolbox, which keeps a frozen deprecated copy until 2.0); the import rules and the promised modules gain it | worker | On the pack's sample returns, the five example strategies give the same weights and backtest totals as a 1.1.0 store to 1e-12; an unknown name and a bad rebalance code are refused naming the valid ones; Quant Toolbox's API lock unchanged; public API lock gains `quant_strategies` |
| 2 | `quant_strategies.strategy_store`: builds a `FirmApp` from a `Store` | worker (after 1) | `check_app` passes on it; a test holds its three tools' schemas, the same for any store; `strategy_backtest` is noted for the ledger and windowed by a study as step 5c's tools are; public API lock and changelog; the `quant-strategy` skill names the three tools; client bundles regenerated; agent-efficiency delta reported |
| 3 | `quant-strategies` 2.0.0: the store as a `Store`, `server.py` in three lines, no `backtest.py`; `STRATEGIES.md`, `AGENTS.md`, and `LIMITATIONS.md` say what is the firm's and what is the platform's | worker (after 2) | The generated project passes its lifecycle offline on every supported Python; `tests/factory/test_quant_strategies.py` renders and runs it; the pack changelog shows how a 1.x store moves, in two file replacements |
| 4 | One registration style: `agent-tool` 2.0.0 and the `agent-tools` components of `quant-apps` and `quant-baseline` generate `FirmApp`, each project exporting `app` from `<package>/server.py`; data by reference where a function takes a series or a frame | worker (in parallel with 1) | Each generated profile passes its lifecycle offline; `check_app` passes on each `app`; `tests/factory` covers every profile with the component |
| 5 | The `firm-server` profile: `server.py` listing the firm's apps, a `DatasetStore` to fill in, settings, the Dockerfile from `deploy/Dockerfile.firm`, a smoke test that serves the listed apps and calls each once | worker (after 4) | The generated server, listing a generated store and a generated risk monitor, starts offline and answers `tools/list` with both apps' tools; its lifecycle passes |
| 6 | Docs: `docs/agent-products.md`, the App Factory product page, `docs/deployment.md`, and the strategies diagram in `docs/architecture.md` teach one way to register and the line between content and behaviour; the changelog gains **For firms** | me | `tests/contract/test_docs.py` passes |
| 7 | Upgrade drill at 25 of the census funds that adopted the store in 1.0.9: each generates its projects at 1.0.9, the last tag, changes them in its own habit (a strategy of its own, a limit, an extra tool on the app), then bumps the pin to the candidate | fund-round agents | Every fund's tests pass on the candidate with no file changed; a fund that moves its store to 2.0.0 does it in the two replacements the changelog names; each correction a fund needs recorded as a finding, each `bug` fixed or deferred |
| 8 | 1.1's release candidate (its step 9) redone: still 1.1.0 in lockstep ([decision 0039](../decisions/0039-tool-versions-follow-the-release.md)), the changelogs with these changes, packs bumped by their own rule | me, `full-ci` | The full matrix passes; every generated profile passes its lifecycle |
| 9 | The owner's 1.1.0 tag; then the release workflow, a clean-home install, `pack check --lifecycle`, mirrors (`quant-strategies`, `agent-tool`, `quant-apps`, `quant-baseline`), one hub pull request | owner, then me | As for 1.0.9 |

## Exit criteria

- A project generated at 1.0.9 and changed by its firm passes its own tests on 1.1.0 with no file changed.
- The platform's tool lock is unchanged; the public API lock and Quant Toolbox's API lock change only by added
  names, each with a changelog entry.
- No pack generates behaviour: the generated store has no `backtest.py`, and its `server.py` is wiring only.
- Every generated profile passes its lifecycle offline on every supported Python and carries no copy of Quant
  Toolbox.
- The agent-efficiency delta of the skill change is reported, and the rebaseline is for that change alone.

## Decisions for the owner

1. **The store is a product, Quant Strategies** (the owner's ruling of 2026-12-21: Quant Toolbox holds only
   building blocks). A store depends on `quant-agent-os` even when it is not served, and says so.
2. **The strategy named by a string, refused with the known names** (recommended), so the three tools' schemas
   are the same for every firm and qaos can hold them and name them in a skill. The alternative keeps today's
   `Literal` of the firm's names, visible in the schema but different for every firm.
3. **The `firm-server` profile in the `agent-tool` pack** (recommended): it is the pack for a firm's served
   tools. The alternative is a new pack, one more repository and hub listing.
4. **The upgrade drill at 25 funds** (recommended): the funds that adopted the store in 1.0.9, which have
   changed projects to upgrade. The alternative is all 125, at about five times the cost.
5. **Ship without the `firm-server` profile if step 5 or 7 leaves a `bug` in it** (recommended), as for the
   pack in 1.0.9: the rest of these steps do not depend on it.

## Out of scope

- A command that regenerates a project and shows the difference ([decision 0025](../decisions/0025-templates-are-starting-points.md)
  still holds: no project is updated); only if a firm asks.
- A `FirmApp` builder for kinds other than strategies (report sections, risk limits); each waits for a case
  where the platform must treat that kind differently.
