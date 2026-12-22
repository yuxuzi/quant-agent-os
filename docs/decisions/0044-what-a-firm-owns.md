# 0044: What a firm owns, and how its code survives an upgrade

- Status: accepted by the owner on 2026-12-21, for 1.1.0 ([plan](../plans/release-1.1-firm-owns.md)), from the
  owner's question of the same day: the platform is deployed in a firm's own facilities, the firm changes what
  it was given, and the next release of qaos must not cost it a merge; builds on [0020](0020-a-firms-own-server.md), [0022](0022-one-application-per-stage.md),
  [0024](0024-registering-a-firms-functions.md), [0025](0025-templates-are-starting-points.md),
  [0026](0026-quant-toolbox.md), [0035](0035-what-1.0-promises.md), and [0043](0043-a-strategy-protocol.md)
- Date: 2026-12-21

## Context

A firm brings four kinds of its own code to the platform: its data, its analytical functions, its strategies,
and its rules (quality, access, limits). It runs them in its own server, inside its own facilities, and changes
them freely. Then qaos ships a release, and the firm has to know what it must do.

The platform already answers half of this. Decision 0035 promises a firm's Python surface
(`quant_platform`, `quant_agent_os.registration`, `testing`, `tools`, `data`) and Quant Toolbox's API, with a
deprecation rule. Decision 0025 makes a generated project the firm's from its first commit, and no command
upgrades it. Decision 0026 settled the same problem once already: half of each generated application was library
code no firm should edit, so it moved into Quant Toolbox, and fixes reached every project through an upgrade.

The other half is unanswered, because generated code still carries the platform's behaviour:

| Where | What it generates | The problem |
| --- | --- | --- |
| `quant-strategies`, `serve` component | `server.py` (95 lines) and `backtest.py` (235 lines): the store's tools, name checks, rebalance codes, missing-value warnings, summaries, and the walk-forward call | The platform's logic in the firm's files. A fix in qaos never reaches a store already generated, and a store the firm edited cannot take it without a merge |
| `quant-apps`, `agent-tools` component | hand-written `@tool` models that read the application's files through its `config.toml` | A second way to register; data does not travel by reference ([0024](0024-registering-a-firms-functions.md)) |
| `agent-tool` pack | `@tool` and `ToolRegistry` | A third style beside `FirmApp.expose` |
| A firm's server | nothing: `examples/firm-tools/firm_server.py` is an example to copy | Every firm writes the composition, the Dockerfile, and the settings by hand |

So a firm meets three ways to register a function, one pack that hands it platform code to maintain, and no
generated home for the server that joins its projects together.

### How other platforms draw the line

Every extensible platform that survives its own upgrades draws the same line: the user's repository holds the
user's content and one explicit list of it, and the platform's behaviour is an installed, versioned dependency
the user never edits. A Django project lists its installed applications in its own settings; a dbt project owns
its models and installs packages at a pinned version; a Dagster code location builds one `Definitions` object
from the assets it names. The platform changes behind a stable registration API, and an upgrade is a version bump
and a test run. Where these platforms instead generate their behaviour into the user's tree, or discover plugins at
run time, upgrades become merges or surprises; decisions 0020 and 0025 already rejected both here.

## Decision

**The firm owns content; the platform owns behaviour.** Content is what the firm is meant to change: its
functions, strategies, data adapters, rules, settings, tests, and the list of what its server serves. Behaviour
is what qaos must keep able to fix: registration, serving, walking a strategy forward, summaries, refusals,
provenance, and the ledger. Content lives in the firm's repositories and is generated once. Behaviour lives in
the installed package, behind the surfaces decision 0035 promises, and reaches the firm through an upgrade.

1. **A pack generates content and thin wiring, never behaviour.** A generated file is either one the firm is
   meant to change, or wiring of a few lines that names the firm's content and hands it to a platform function.
   Code that a qaos fix would need to reach is a platform function, as metrics became in decision 0026.

2. **When serving a kind of content needs the platform's behaviour, qaos ships a function that builds a
   `FirmApp` from the firm's list.** The first is `strategy_store`, in a new product, Quant Strategies
   (`quant_strategies`):

   ```python
   from quant_strategies import strategy_store

   from .store import STORE  # a quant_strategies.Store of the firm's strategies and builders

   app = strategy_store(STORE)
   ```

   It serves `list_strategies`, `strategy_weights`, and `strategy_backtest`, the tools the `serve` component
   generates today, with the same results. `strategy_backtest` returns a `StrategyResult`, so the ledger counts
   it as step 5c of 1.1 already does for any `FirmApp` tool. The strategy is named by a string and an unknown
   name is refused with the names the store holds, as an unknown dataset is, so the tools' schemas are the same
   for every firm: qaos holds them with a test, and the `quant-strategy` skill can name them. The returned app is
   an ordinary `FirmApp`: the firm can `expose` more on it, and it joins a server like any other app.

   A function returning a `FirmApp` is the pattern for the next kind too (a firm's report sections, its risk
   limits), and only when the platform has to treat that kind differently. A plain function needs nothing
   beyond `FirmApp.expose`.

3. **Generated code registers one way: `FirmApp`.** `expose` for a function, `call_service` for a service,
   `include` for a ready-made tool. The `agent-tool` pack and the `agent-tools` components move to it in their
   next major version, and read data by reference where the function takes a series or a frame. `@tool` and
   `ToolRegistry` stay promised for a firm that writes its own models; the packs stop teaching them.

4. **Every project that serves exports one `app: FirmApp` from `<package>/server.py`, and a firm's server lists
   them.** Each project still belongs to the people who own its stage ([0022](0022-one-application-per-stage.md)),
   and can serve itself alone for development. The firm's server is the one place that names everything served,
   in the firm's own code ([0020](0020-a-firms-own-server.md)):

   ```python
   serve_apps([risk_monitor.app, strategies.app, desk_tools.app], datasets=FirmStore(...))
   ```

   A new `firm-server` profile in the `agent-tool` pack generates that server once: the list of apps, the data
   store, the settings, the Dockerfile from `deploy/Dockerfile.firm`, and a smoke test. It replaces copying
   `examples/firm-tools`.

5. **An upgrade is a version bump and a test run.** Each firm project pins `quant-agent-os` in its `uv.lock`. To
   upgrade, the firm bumps the pin, runs each project's tests (`check_app`, `assert_strategy_contract`, its known
   answers), and rolls its image. Each release's changelog gains a **For firms** section that lists every change
   to a promised surface and every pack fix worth copying by hand, so the firm reads one section instead of the
   whole log. Generated projects are still never updated ([0025](0025-templates-are-starting-points.md)); after
   this decision there is little in them a fix would need to reach.

6. **Code moves up, never down.** A firm's function that turns out to be general (a metric every fund
   computes) can move into Quant Toolbox or Quant Analytics with known-answer tests, and the firm drops its copy
   when it chooses; a copy it keeps still works. qaos never takes in a firm's specifics, and a firm changes the
   platform's behaviour through arguments on these functions, not by editing it.

### What a firm does

- **Once:** `qaos app new quant-agent-tool/firm-server`, then one project per stage it wants, for example
  `quant-strategies/strategy-store`. It adds each project's `app` to its server's list.
- **Every day:** writes functions and strategies in its own projects, and lists them. Nothing is discovered.
- **Every release:** reads **For firms**, bumps the pin, runs the tests, ships.

## Consequences

- **Quant Strategies is a product, `src/quant_strategies`,** beside Quant Analytics: `Store` (the firm's list,
  finding a strategy by name, its weights at the last bar, the walk-forward run, rebalance codes, missing-value
  warnings, summaries) and `strategy_store`. It joins the promised modules of decision 0035 and the public API
  lock in 1.1.0, a minor release. Quant Toolbox keeps only building blocks (the owner's rulings of 2026-12-21): the
  store is not one, and neither is the protocol. So the protocol (`Strategy`, `Limits`, `History`,
  `StrategyResult`, `walk_forward`, `target_weights`), its three examples, and `assert_strategy_contract` move to
  Quant Strategies too, amending [decision 0043](0043-a-strategy-protocol.md). `quant_toolbox.strategies` and
  `quant_toolbox.testing.assert_strategy_contract` stay as a frozen, deprecated copy, because 1.0.9 projects
  import them and decision 0035 removes a released name only in a major release; they are removed in 2.0. The
  copy is a copy, not an alias, since Quant Toolbox imports nothing of qaos; the ledger accepts a
  `StrategyResult` from either. The `strategy-backtest` application, whose rule is a `Strategy`, now depends on
  `quant-agent-os` too. The import rules gain one line: Quant Strategies may import Quant Toolbox.
- **A store now depends on `quant-agent-os`,** not on Quant Toolbox alone, even when it is not served: its
  `store.py` builds a `quant_strategies.Store`. So a store imports source-available code
  ([decision 0019](0019-business-source-license.md)), where a 1.x store without the `serve` component ran on
  MIT code only. The generated project says so.
- `quant-strategies` 2.0.0 generates `server.py` as the three lines above, and no `backtest.py`; its command line
  calls the same platform functions. A store generated from 1.x keeps working, because everything it imports is
  promised; to take the platform's version, the firm replaces the two files and runs its tests, which the pack's
  changelog shows.
- The `agent-tool` pack and the `quant-apps` and `quant-baseline` `agent-tools` components get a major version
  each when they move to `FirmApp`. The `firm-server` profile is new.
- `docs/agent-products.md`, the App Factory product page, and the firm-tools guide describe one way to register,
  and the line between content and behaviour.
- Nothing here loads code from a setting, widens a permission, or adds a server-side agent. Each served tool
  still runs through the executor with its permissions, per-caller access, limits, and audit.
- This is 1.1.0 work: the tag waits for it. 1.1's step 5c (a `StrategyResult` noted for the ledger) is the
  behaviour `strategy_store` builds on, and does not change.

## Not chosen

- **Moving the firm's strategies into the qaos repository.** A firm's code would sit in the vendor's tree, and
  each upgrade would overwrite or conflict with it. The store is the firm's list ([0043](0043-a-strategy-protocol.md)).
- **Updating generated projects, by merge or by command.** Decision 0025 removed this because nobody will risk
  merging a template into code they have shipped and changed. Keeping behaviour out of generated code removes
  the need instead.
- **A built-in `strategies` toolset, with a `strategies=` argument to `compose` and `serve_apps`.** It would be a
  second way to add things to a server, beside `apps=`. A function that returns a `FirmApp` composes with what
  exists, and leaves the firm free to add tools to the same app.
- **Discovery: entry points, a tools folder, or a `--tools-module` setting.** Rejected by decision 0020; the list
  of what is served stays reviewed in the firm's repository and pinned in its image.
- **A `Literal` of the firm's strategy names in the tool schema.** A client would see the names in the schema,
  but every firm's schema would differ, so qaos could not hold the tools to a lock or name them in a skill.
  `list_strategies`, and a refusal that names the known strategies, carry the same information.
- **Forking qaos.** Then the firm owns every upgrade; nothing here asks it to.
