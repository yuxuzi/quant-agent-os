# 1.1.0's first customer: Brackwater rebuilds its multi-asset model

Status: proposed on 2026-12-22. 1.1.0 and its packs are released (owner decision 4, taken); decisions 1–3 at
the end are open. This plan does not authorize a release, a version bump, or any change to qaos itself.

## Why

The [Brackwater mock](../../examples/mock-funds/brackwater/README.md) tested the platform from inside the
repository. It is one 338-line file that imports qaos from source, compared with a 500-line legacy model. It
found what the platform lacked for a multi-asset backtest, and 1.1.0 closed BW-8 to BW-16 and BW-18
([findings](../../examples/mock-funds/brackwater/FINDINGS.md)).

A customer arrives from outside. It installs a tag, generates projects from the packs, owns every file it
generates ([decision 0044](../decisions/0044-what-a-firm-owns.md)), and has a legacy system far larger than the
mock: configuration-driven pipelines, strategies written as expressions in configuration, nested portfolios,
AM/PM timing, trading lag, positioning and turnover fees, attribution with expected carry, Excel reports, and
trading worksheets. This round measures the path a firm follows, not the building blocks: install, generate,
fill with firm code, test, compare with the legacy runs, and serve.

Brackwater Multi-Asset is fictional. The legacy package is `brackwater_msp`. No real firm's or system's name goes
into any file.

## Rules for the round

1. **The customer installs only what is released.** `quant-agent-os @ git+https://github.com/yuxuzi/quant-agent-os@v1.1.0`,
   pinned in `uv.lock`, and the packs as qaos bundles them or as the hub lists them. It never imports qaos from a
   checkout or uses an unreleased fix.
2. **qaos does not change during the round.** A gap becomes a finding (`BA-NN`), and the firm works around it in
   its own code, counting the lines. Fixes are planned for 1.1.x or 1.2 after the round.
3. **Firm code lives outside the qaos repository**, in a local repository `../quanthub` that is never
   pushed. Only the findings, and the generator for the mocked data, come back to qaos
   (`examples/mock-funds/brackwater/adoption/`).
4. **The legacy model is the oracle.** Each rebuilt step is compared with a saved legacy reference run, with
   `qf.compare` and a stated tolerance. A difference is explained or listed; it is never re-baselined to pass.
5. **Read-only serving.** The firm's server serves calculations. Trading worksheets are files a person runs a
   command to write, never a tool, and never an order.

## The firm's repository: `quanthub`

One firm has one implementation, and it will hold more than this model: the repository is named for the
firm's quant work, `quanthub` (not `quantlab`, which a qaos template already uses), with the import prefix
`qh_`. It is organized by layer, not by model. The multi-asset model becomes one **portfolio** (a
specification that combines strategies with policy weights, nesting, cash, fees, and lag) and one **family** of
strategies; a strategy of another kind is another family in the same store.

```
quanthub/                       uv workspace; qaos 1.1.0 pinned in every project
  core/        qh_core          firm-wide shared code: data access, conventions, calendars, signal helpers,
                                risk and attribution formulas
  data/        qh_data          vendor deliveries, quality rules, versions (quant-data/data-quality)
  strategies/  qh_strategies    one store for every family (quant-strategies/strategy-store)
                 multi_asset/     fx_carry, commodity_trend, commodity_carry, equity_inverse_vol
  sim/         qh_sim           what walk_forward alone does not do: nested portfolios, sleeves, policy
                                weights, look-through
  reports/     performance/, risk/   the generated report applications (quant-apps)
  server/      qh_server        the firm's one server (agent-tool/firm-server)
  config/portfolios/msp.toml    the multi-asset portfolio, a specification rather than a package
  legacy/brackwater_msp/        the system being replaced, frozen; makes the reference runs
  reference/  warehouse/        the saved legacy runs; the seeded generator of the mocked vendor files
  docs/tutorial/                for the firm's developers and analysts
  FINDINGS.md                   BA-NN, each measured or inferred, generic or the firm's own
```

Imports go one way, and a test holds it. `qh_core` imports only Quant Toolbox, Quant Strategies, numpy, and
pandas. A family imports `qh_core`, never another family. `qh_sim`, the reports, and `qh_server` import the
strategies and the core; nothing imports them. A strategy module holds its rule, parameters, and limits, and
calls `qh_core` for the arithmetic, so a change to a shared helper reaches every strategy and each strategy's
contract test catches a changed result. What is generic is taken from Quant Toolbox, not copied into
`qh_core`; a generic helper the toolbox lacks is a finding. Ownership by desk is a folder, not a repository.

## Phases

The user's five steps map to the phases below. The mocked data comes before the firm code, because the code is
tested against it.

| Phase | User's step | What is done | Exit criteria |
| --- | --- | --- | --- |
| 0. Grow the legacy oracle | (4) | Extend `brackwater_msp` toward the real model's scope: a TOML portfolio specification with strategy *expressions* (the `eval` a rebuild removes), nested portfolios, AM/PM fixing, trading lag, positioning and turnover fees on traded notional, expected carry, an Excel report, and a trading worksheet. Save reference runs | The legacy model runs end to end from configuration in under a minute; reference outputs saved with their seed and configuration hash |
| 1. Install as a customer | 1 | `uv tool install` the tag; `uv init` the workspace; generate each project with `qaos app new`, defaults first, and record every question and every hand edit. Generate one project a second way, from its hub listing (`pytemplate-uv create -h yuxuzi/<pack>@<tag>`), and compare the two | Each generated project's own tests pass untouched; the two ways give the same files; time from an empty folder to green recorded |
| 2. Mocked data | 4 | The warehouse writes vendor-shaped files: prices with one market's holidays and late corrections, FX fixings at two times of day, cash rates, instrument metadata, fees. Map them to the standard tables; write data-quality rules for each delivery | `validate` and the quality rules pass on the clean seed and catch each planted defect (stale close, missing holiday fill, wrong currency, revised history) |
| 3. Firm code | 2 | `qh_core`: the 52 and 252 / 5 conventions, the blended and shrunk covariance, Euler and Carino-linked attribution, look-through. `qh_strategies` (the `multi_asset` family): FX carry, commodity trend with a tracking-error band (`History.drifted`), commodity carry, and equity inverse volatility, each a `Strategy` in the `Store`. `qh_sim`: sleeves with cash, financing, and holding costs; the nested total; the portfolio `msp.toml` and the pipeline as plain firm code | Every legacy `eval` expression has a reviewed, versioned `Strategy`; firm lines counted per gap they work around |
| 4. Tests | 3 | Known-answer tests for each convention and metric; contract tests (`assert_strategy_contract`); parity tests against `reference/` per step; a look-ahead test on every strategy; `check_app` on each served app | `uv run pytest`, ruff, and strict mypy clean in every project |
| 5. Backtest, analysis, and risk | 5 | Run the sleeves, the total, attribution, and risk through the generated reports and the served tools; compare each with the legacy run | A parity table for every step, matched within tolerance or explained; a session in Claude Code that answers three desk questions through `qh_server` only |
| 6. Report | | FINDINGS.md, the work-around lines, and a ranked list for 1.1.x and 1.2 | Owner review |

## What the round is expected to find

These are expectations to test, not results:

- **Open from the mock:** BW-17 (a 252 / 5 frequency refused by `check_frequency`), BW-19 (no FX table;
  undefined columns pass `validate`), BW-20 (no `qf.compare` cause for a growing gap), BW-21 (no look-through or
  per-asset contribution). These are part C of the [multi-asset plan](release-1.1-multi-asset.md).
- **Not tested by the mock:** whether the generated reports accept multi-currency sleeves and a nested total;
  whether a strategy store can hold a strategy that reads FX and carry data besides returns (builders); whether
  `firm-server` serves two firm apps with no name clash; how a TOML configuration becomes reviewed strategies;
  Excel output, which qaos does not write; and AM/PM timing, which the standard tables have no column for.
## What the customer installs

Released on 2026-12-22, before phase 1:

| What | Version | Where |
| --- | --- | --- |
| quant-agent-os and quant-toolbox | 1.1.0 | the [`v1.1.0` GitHub release](https://github.com/yuxuzi/quant-agent-os/releases/tag/v1.1.0) (two wheels, two sdists), installed from the tag |
| agent-tool (with `firm-server`) | 2.0.0 | bundled, and the `yuxuzi/quant-agent-tool` mirror |
| quant-apps | 3.0.1 | bundled from the next release; the `yuxuzi/quant-apps` mirror |
| quant-baseline | 5.0.0 | bundled, and the `yuxuzi/quant-baseline` mirror |
| quant-data | 1.0.1 | bundled, and the `yuxuzi/quant-data` mirror |
| quant-strategies | 2.0.0 | bundled, and the `yuxuzi/quant-strategies` mirror |

Every profile of the five mirrors passed the hub's lifecycle check, and the mirrors are listed by one hub pull
request (pytemplate-hub #58). A clean-home install of the tag gives `qaos 1.1.0`, and `qaos app new strategy-store`
passes its five checks.

The release itself found one gap, before any firm code was written. **The `v1.1.0` tag bundles quant-apps 3.0.0,
whose strategy-backtest project fails its own `ruff check`** (imports out of order). The hub check of the 3.0.0
mirror caught it; the [releasing guide](../releasing.md) runs that check before the tag, and this time it ran
after. 3.0.1 fixes it (#256, with a test that lints every generated application), so the hub lists 3.0.1 and not
3.0.0. A firm that generates strategy-backtest from the 1.1.0 install gets 3.0.0 and runs
`uv run ruff check --fix .` once; the round records this as its first finding, BA-01, and phase 1 checks it.

## Owner decisions

1. **Where the firm code lives.** Recommend a local repository `../quanthub`, never pushed; only the
   findings and the data generator come back. The alternative is a private GitHub repository, if CI on the
   firm's side is part of what is measured.
2. **How large the legacy oracle grows (phase 0).** Recommend the scope above, about 1,500 lines, enough for each
   component the real model has. A larger oracle costs time without finding new kinds of gaps.
3. **Workers.** Recommend phases 0 and 2 by one worker, then phases 1, 3, and 4 by one worker, with me reviewing
   each phase. Phase 5 and the report are mine.
4. **The release first.** Taken on 2026-12-22: the 1.1.0 GitHub release, mirrors, and hub listing were finished
   before phase 1 (see [What the customer installs](#what-the-customer-installs)).
