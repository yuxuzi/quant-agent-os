# Quant Analytics with an AI client: eight tutorials

Eight working sessions at one fictional fund, each a problem a fund meets in a normal week, solved by
asking an AI client that uses the fund's own analytics tools. You type questions in plain English.
The platform computes every figure from the fund's files, states how it computed it, and records the
call. The client explains the result and says what it cannot tell you.

| # | Tutorial | The problem | Who asks | Time |
| --- | --- | --- | --- | --- |
| 1 | [Monday performance review](1-performance-review.md) | Did we beat the benchmark, and is the Sharpe ratio skill or luck? | CIO, portfolio manager | 15 min |
| 2 | [The file from the manager](2-the-managers-file.md) | A manager's spreadsheet export has percent text, a restated month, and a gap | Operations, due diligence | 15 min |
| 3 | [Two managers, one sleeve](3-manager-selection.md) | Is a Sharpe ratio of 1.96 over 30 months better than 0.54 over ten years? | Allocation committee | 15 min |
| 4 | [What really drives our risk](4-what-drives-risk.md) | A book that looks balanced, its crises, and a what-if before the committee | Risk committee, CRO | 15 min |
| 5 | [Does the signal pay after costs?](5-does-the-signal-pay.md) | A backtest with a Sharpe of 1.15 that loses 9% a year once traded | Research, CIO | 15 min |
| 6 | [The board pack in a minute](6-board-pack.md) | The quarter's tear sheet, risk report, and deck in the house style | COO, investor relations | 15 min |
| 7 | [Is the best backtest real?](7-is-the-best-one-real.md) | Tutorial 5's search again, as a study: rules first, every try counted, a gate, and a holdout that opens once (new in 1.1) | Research, CIO | 20 min |
| 8 | [A strategy store: one rule, tested and served](8-a-strategy-store.md) | A firm's rules in one place, each tested the same way, with weights and a backtest served to a client | Research, CIO | 15 min |

Do the setup below first, then any tutorial in any order. Tutorial 3 uses the file that tutorial 2
cleans. Tutorial 7 follows tutorial 5 and works in a fresh home of its own. A research series, on answers cited from a fund's own documents, will follow separately.

## What these tutorials show, and what they don't

Each tutorial ends with **What this shows**, a few lines to say to an audience. Across the series:

- **The figures come from code, not from the model.** The client names a dataset and a column, and
  the platform's tools compute from the file. Every tutorial checks the client's answer against
  `walkthrough`, which makes the same calls with no model at all.
- **Every figure says how it was computed.** The conventions travel with the numbers, for
  example how the Sharpe ratio annualizes or how a drawdown is measured.
- **Bad data is stopped or named, never fixed in silence.** Tutorial 2 shows that.
- **The statistics are those a careful analyst would use and often skips.** These include the
  probabilistic Sharpe ratio, the minimum track record, Euler risk contributions, historical stress
  windows, Newey-West t-statistics, and break-even trading costs.
- **Every call is recorded,** with the data's fingerprint and the code's version.
- **A search can be held to rules written before it.** Tutorial 7 counts every backtest tried from
  the record and lets a gate, not the model, say whether the best one is more than luck.

Be exact about the limits, because a careful audience will ask:

- **Your data stays on your machine; results do not.** The client sends the tools' results, such
  as figures and warnings, to its model provider, as it does with anything you ask it. The
  returns files are read on your machine: by the server, and by any script you or the client
  run there, such as tutorial 6's. A coding client such as Claude Code can also read local files
  itself, and what it reads goes to its model provider, so point it only at files it may see.
- **The model writes the words, and its wording varies.** It chooses which tools to call and how
  to explain them. It can be wrong. The numbers it quotes should match the tools' output, and
  `walkthrough` lets you check them. Where the model does its own arithmetic, it should say so; in
  our runs it did.
- **Everything here is fictional and generated:** the firm, the managers, the stocks, and every
  figure. The markets have the shape of 2018 to 2025 so that real stress windows have something to
  find. Nothing here is a track record or investment advice.

These tutorials were run end to end on Quant-Agent-OS 1.0.3 on 2026-12-06. Each question was asked
of Claude Code 2.1.305 with the Sonnet model. Excerpts of its answers are quoted as one run gave
them; yours will be worded differently. One question cost $0.12 to $0.17 in model usage, and the
board pack in tutorial 6 cost $0.37.

## Setup (once, about 10 minutes)

You need [uv](https://docs.astral.sh/uv/) and a macOS or Linux terminal (on Windows, use WSL). For
the questions, you need [Claude Code](https://code.claude.com/docs). Any MCP client works, but these
steps use Claude Code. Nothing else needs an account or a key.

**1. Get the platform and its tutorial files.** In a terminal:

```bash
git clone https://github.com/yuxuzi/quant-agent-os.git
cd quant-agent-os
uv sync --locked --extra analytics --extra server --extra pdf
source examples/analytics-tutorials/env.sh
```

If you already have a clone, `cd` into it and skip the first line. `env.sh` prints what it set:

```text
REPO=/Users/you/quant-agent-os  (your clone)
DESK=/Users/you/qaos-analytics/desk  (start Claude Code here)
QUANT_AGENT_OS_HOME=/Users/you/qaos-analytics/home  (the datasets and the record of every call)
In a new terminal, first run: source /Users/you/quant-agent-os/examples/analytics-tutorials/env.sh
```

Everything the tutorials create is in `~/qaos-analytics`, so `rm -rf ~/qaos-analytics` removes it
all. `env.sh` also defines three short commands that work from any folder: `qaos` (the platform's
command), `cleaning` (Quant Toolbox's data cleaner), and `walkthrough` (the tutorials' calls, with no
model). **In each new terminal, run the `source` line it printed.**

**2. Add the fund's data.** Adding data is a command a person runs; no AI client can call it.

```bash
for f in flagship book_assets book_factors book_weights flagship_monthly orrin_returns \
         signal_scores universe_returns; do
  qaos data add "$DATA/$f.csv" --units decimal
done
```

Each file becomes a dataset with the file's name as its id, checked on the way in. Each line
reports its rows and fingerprint:

```text
Added dataset flagship: 2064 rows, columns flagship, benchmark (sha256 4378f0117b74e97b).
Its dates show 252 periods per year.
...
Added dataset book_weights: 10 rows, columns weight (sha256 5214fb81ebd19ed6).
warning: no dates showing a frequency, so analytics tools need periods_per_year, and this dataset cannot be aligned with others. Name the date column with --index if it has one.
```

The warning on `book_weights` is expected: it lists today's weight per sleeve and has no dates.

**3. Give the desk folder the server and the skill.** The desk is where you start Claude Code:

```bash
mkdir -p "$DESK/.claude/skills"
cp -R "$REPO/skills/quant-analytics" "$DESK/.claude/skills/"
qaos connect claude --write --project "$DESK"
```

`qaos connect` writes `$DESK/.mcp.json`, which starts the server for Claude Code with the tutorials'
home. The skill teaches the client to pass data by reference and to report the tools' figures and
warnings as computed. If you have installed the Quant-Agent-OS plugin, disable it in `/plugin` for
these tutorials. Its server reads your default home, not this one.

**4. Start Claude Code in the desk.**

```bash
cd "$DESK"
claude
```

Claude Code asks whether to use the `quant-agent-os` server from `.mcp.json`. Allow it. Then run
`/mcp`: `quant-agent-os` should show as connected. Claude asks before each tool call. Allowing the
tools for the session saves clicks; every call is still recorded.

**5. Check it with no model.** In a second terminal, after the `source` line:

```bash
walkthrough performance
```

It prints the flagship's figures, starting with `Annualized return 10.48%`. If it does, the data and
the platform are ready.

## Presenting it to a fund

To present the series, run the setup and tutorial 2's cleaning steps beforehand. Keep the
`walkthrough` terminal open as a fallback if the client or the network fails. A 25-minute
running order:

| Minute | Ask or show | What the audience sees | The point to make |
| --- | --- | --- | --- |
| 0 | The fund, the desk folder, `/mcp` | One server, the fund's datasets | The firm's own server, on its own machine |
| 2 | Tutorial 1's first question | Return, Sharpe, alpha, the probabilistic Sharpe | Figures from code, with their conventions |
| 6 | Tutorial 2: `qaos data add` on the raw file, then `cleaning check` | A refusal at line 2, then every problem by line | Nothing is fixed in silence. A person decides, and every change is logged |
| 10 | Tutorial 3's question | Orrin's 1.96 Sharpe is not yet proven; Calder diversifies | The statistics a committee should see, in one question |
| 14 | Tutorial 4's question and the what-if | 55% of capital is 93% of risk, and the stress windows | A risk question answered in the meeting, not a week later |
| 19 | Tutorial 5's question | A Sharpe of 1.15 becomes -9% a year at 10 bps | Money saved before launch |
| 23 | Tutorial 6's deck | A branded deck from one request | The firm's own code, which its people can read and change |
| 24 | `qaos runs` | Every call, with data fingerprints | Audit, without anyone writing it up |

Questions you will get, and honest answers:

| Question | Answer |
| --- | --- |
| Can the model make up a number? | It can write any number in prose. The tools' figures are on record, so `walkthrough` or `qaos runs` shows what was computed. The skill tells it to quote them unchanged, and in our runs it did, labeling its own arithmetic as its own |
| Does our data go to the AI vendor? | Not through the tools: they send results, as text the client reads (figures, warnings, conventions), never the returns files. A coding client can read local files itself if asked to, so keep it to the folders it may see, and choose a client and a model provider your firm accepts |
| Can we use our own models, not yours? | Yes. A firm's own Python functions become tools on the same server, with three lines each. See [the leadership tutorial, Lab 5](../../tutorial.md#lab-5-make-it-usable-by-an-ai-client) and [bring your existing code](../../tutorial.md#lab-10-optional-bring-your-existing-code) |
| Who can see what? | A served team gets keys, groups, and per-dataset access, and a refused dataset looks like a missing one. See [the leadership tutorial](../../tutorial.md), Labs 6 and 7 |
| What does it cost to run? | The platform runs on your machine or your server. Model usage in these runs was $0.12 to $0.37 per question with Sonnet |
| What doesn't it do? | It does not trade, send, or change anything: the analytics tools are read-only. It does not forecast. A backtest is a simulation and says so. It analyzes a series over the whole history it is given, so a window such as year to date comes from the tear sheet's horizon table (tutorial 6) or a dataset cut to that window |

## Clean up

Quit Claude Code with `/exit`, then:

```bash
rm -rf ~/qaos-analytics
```

If you set `QAOS_TUT` to another folder before sourcing `env.sh`, remove that folder instead.

The data the tutorials use is in [`examples/analytics-tutorials/`](../../../examples/analytics-tutorials/README.md),
written by a generator anyone can rerun.
