# 1.0.2: three more fund shapes, a dashboard template, and what they need

Status: released as `1.0.2` on 2026-12-03 (proposed on 2026-11-30). The release also carries the backtest
basics, served tool versions that follow the platform's (decision 0039), and mock-fund round 5; see the
[changelog](../../../CHANGELOG.md).

## What a patch release may carry

[Decision 0035](../../decisions/0035-what-1.0-promises.md) lets a patch release only fix the promised
surfaces. The template packs, the examples and mock funds, and Quant Toolbox (under its own version) are
outside that promise. So 1.0.2 carries:

- new mock funds and their findings;
- a new template profile in the `quant-apps` pack (the pack's own version moves);
- additions to Quant Toolbox, released as 1.0.2 with the platform (from 1.0.2 its version is the platform's), with its API lock and changelog;
- fixes to the platform that the funds measure.

Anything that adds a served tool, a setting, a command, or a file format waits for 1.1, beside the
[1.1 plan](../release-1.0.4.md). The owner made three calls on 2026-11-30: Quant Toolbox is released as 1.0.2 and
its version follows the platform's from now on; the `qaos app new fund-dashboard` shortcut ships in 1.0.2;
and a tool a caller's access refuses answers as a missing one (R3-G8), as a security fix.

## Guardrail: simple and flexible

Every addition must be removable without touching the rest, default off, and reachable from the
firm's own code. No new service is required to run the platform. A firm that wants more extends it in
its own server file, as it does today.

## Steps

| # | Step | Delivers | Evidence |
| --- | --- | --- | --- |
| E1 | **Three new fund shapes** | Halyard (systematic macro and managed futures), Merrow (multi-manager pod platform), Ostley (pension and insurer liability-driven investing), built as the earlier four were, smaller | Each fund's `FINDINGS.md`, measured or inferred, and its tests in `tests/mock_funds/` |
| E2 | **Cross-fund triage** | The generic rows added to `examples/mock-funds/README.md`, each marked fix now (1.0.2), toolbox, 1.1, or fund-owned | The table, with evidence per row |
| E3 | **Quant Toolbox additions** | The analytics families more than one fund lacks (candidates: futures rolls and carry, volatility targeting, liability cash-flow PV and hedge ratio, pod-level risk aggregation) | Known-answer tests with independent references; API lock and changelog |
| E4 | **Dashboard template** | A `fund-dashboard` profile in `quant-apps`: from standard-shape files to one self-contained HTML page, rebuilt by a command, optionally served locally with a refresh | Generated-project tests; the same lifecycle commands as the other profiles; no copy of Quant Toolbox |
| E5 | **Platform fixes** | Only the fixes the funds measured that fit a patch | Tests that fail before and pass after |
| E6 | **Cache and queue question** | A measured answer: does a repeated call cost enough, across replicas, to need a shared cache, and does a slow tool need a queue? | Timings from Merrow's repeated risk calls; a design note for 1.1 only if the numbers say so |

## The cache and queue question

The platform is deterministic and clients orchestrate (decision 0016), so a result is a function of the
tool, its version, its arguments, and the data. That makes a cache safe in principle. It is not added
by default because:

- one replica already answers repeated calls in the time the funds measured so far, and a cache adds a
  staleness rule that must follow the as-of rule of decision 0037;
- a queue changes the call model from a reply to a job, which every interface (MCP, REST, SDK) would
  have to show.

If Merrow's numbers show a need, the 1.1 design is a small `ResultCache` protocol with an in-process
default and an optional Redis implementation behind an extra, keyed by tool, version, arguments, and a
dataset fingerprint, and refused for any tool that declares a consequential permission. A queue waits
for a slow tool a fund actually runs (finding F-2).

## Out of scope

The same as the 1.1 plan's section 5: no hosted service, no server-side model calls, no widening of
permissions or defaults, and no new browser dashboard in the platform. The dashboard template is a
generated application the firm owns and runs on its own machine.

## Progress

| Step | State |
| --- | --- |
| E1 | Done: Halyard, Merrow, and Ostley, 44 tests, each fund's `FINDINGS.md` |
| E2 | Done: rows R3-G1 to R3-G8 in [the mock funds' README](../../../examples/mock-funds/README.md#three-more-shapes-round-3) |
| E3 | Built: `risk.present_value`, `risk.pv01`, `risk.discount_factors`, `risk.net_books`, `research.volatility_scale`, with known answers and the API lock. Released as Quant Toolbox 1.0.2, whose version now follows the platform's. Round 3b has the three funds adopt them |
| E4 | Done: `fund-dashboard` in `quant-apps` 2.5.0 |
| E5 | Done: a dataset may hold one row (R3-G4) |
| E6 | Answered: no cache and no queue (R3-G1). Merrow's repeat calls take 0.4 to 54 ms and its peak load is about 1% of one core |
| E7 | Done: a refused tool answers as a missing one, and an unknown name lists only the caller's tools (R3-G8; decision 0021 amended) |
