# 1.0.3: a census of 25 more funds, pytemplate-uv 3.8, and Quant Toolbox reports R1

Status: prepared on branch `release/1.0.3` on 2026-12-05 and not tagged. The tag is the owner's decision.
It carries [Quant Toolbox reports R1](quant-toolbox-reports.md) (pull request #137) and needs that pull
request merged first.

## What a patch release may carry

As for [1.0.2](release-1.0.2.md), [decision 0035](../decisions/0035-what-1.0-promises.md) lets a patch
only fix the promised surfaces. No served tool, setting, command, or file format is added, and no tool schema
or permission changes (the tool lock shows the version only). Quant Toolbox gains names (reports R1 and
`data.percent_threshold`) in lockstep at 1.0.3, with its API lock and changelog. The template packs move by
their own versions.

## What was done

| # | Step | Evidence |
| --- | --- | --- |
| E1 | **pytemplate-uv 3.8.1.** The App Factory needs `pytemplate-uv>=3.8.1`. Its `pack check`, which the hub also runs, found generated projects with no `AGENTS.md` or `CLAUDE.md` and packs with no license. All seven profiles now write both files, and each pack carries its MIT `LICENSE` | `tests/factory/test_template_packs.py`: zero problems, with no errors or warnings, for all three packs. The factory suite passes |
| E2 | **The census: 25 more mock funds**, one per business shape, from specs (`examples/mock-funds/census/`) | 89 tool calls and 25 tear sheets in about 3 seconds. Figures match numpy-only known answers to 1e-14 ([findings](../../examples/mock-funds/census/FINDINGS.md)) |
| E3 | **Platform fixes the census measured** (C1, C3, C4): `list_datasets` survives an unreadable file; risk evidence is bounded; cash sleeves are named | `tests/mock_funds/test_census.py`, unit tests |
| E4 | **Quant Toolbox feedback** (C2, C5), through a worker agent and then review: the percent check follows the frequency, and `volatility_contributions` refuses bad inputs by name | Toolbox suite with numpy only; API lock |
| E5 | **A strict review** of the whole range found seven issues. The first percent scaling flagged real series above about 103% volatility; the signal and backtest paths kept the old threshold; an `OSError` still failed the listing; a cash sleeve with a blank read as stale; the toolbox pins lagged its API; the threshold code was duplicated; and a test was missing. All seven are fixed, with tests | Commit "Review fixes" |
| E6 | **Versions.** Platform, Quant Toolbox, every served tool, and the plugin are at 1.0.3. The packs are `quant-apps` 2.5.1, `quant-baseline` 4.2.2, and `agent-tool` 1.1.2, with default source `@v1.0.3` | `tests/contract/test_release.py`, the tool lock |

The agent-efficiency evaluation changed by 26 result bytes (49,179 to 49,205), within its tolerance. Tools,
definitions, and calls are unchanged.

## Owner decisions

1. **Tag `v1.0.3`** after #137 and this branch merge. Then follow [releasing](../releasing.md): publish
   the three pack mirrors at their new versions, open one pytemplate-hub pull request, and run the
   clean-home install check.
2. **Census items left for 1.1** (L1 to L6 in the findings). Each would change documented behaviour or add a
   field: string columns, an `excluded_weight` field in risk output, stale-data warnings, `present_value`
   reading NaN as 0, and a constant series' volatility of 6e-17.
