# 0041: A harness without a server loop

- Status: proposed on 2026-12-07, from the owner's decision that 1.1 introduces a harness; builds on
  [0016](0016-clients-orchestrate.md), [0005](0005-approval-gates.md), and
  [0038](0038-data-quality-and-notices.md)
- Date: 2026-12-07

## Context

Agent work in finance fails in ways that look like success: a table with a planted unit error, a cleaning
step that silently fills a gap, a strategy that is the best of 500 tries, a backtest that trades on the bar
it signals. Recent work ([research notes](../plans/agent-harness-research.md)) finds that the code around a
model, its harness, moves results more than prompting does, and that the gains come from deterministic
checks, complete traces, and evaluation the search cannot see.

Those systems own their loop and call their model. qaos does neither (decision 0016): the client runs the
loop, and nothing on the server reads tool output to decide what runs next.

## Decision

**qaos supplies the parts of a harness that a loop cannot be trusted to supply for itself, and never the
loop.** The model proposes, code decides, the user approves.

- **Gates are deterministic code in a read-only tool.** A gate is a conjunction of named checks; a ranking
  may choose only among results that pass. No gate is graded by a model.
- **The ledger is the run store.** Trials, and which data each call touched, are counted from the records,
  never from what a client reports.
- **Contracts are files the user writes or commands the user runs.** A rules file, a mapping file, and a
  study contract say what "done" means before the work starts. A client drafts them; only the user's saved
  file or command takes effect. A one-use step, such as opening a study's holdout, is a command, not a tool.
- **Leakage is stopped by structure.** Windows a study cannot read through qaos, a minimum trade lag, and
  as-of data come before any statistical correction, because a leaky result passes the statistics.
- **Claims are scoped to what qaos sees.** qaos sees the calls made to it. A client's shell, files, and other
  servers are outside it, so a report says which route it checked ("no call through this server read the
  holdout before the receipt") and never that the search did not see the data.
- **The harness is measured.** A benchmark scores named clients on both loops: generated tasks, dev seeds in
  the repository for tuning skills, and sealed seeds held outside every development workspace for reporting.

## Consequences

- The invariants hold: no planner, no model call, no approval from tool or model output, writes stay with the
  user, and retrieved text still steers nothing.
- A client that ignores a skill can still skip a gate. The platform cannot stop that; the records show it,
  and the benchmark measures how often it happens.
- 1.1 adds two read-only tools (`check_dataset`, `selection_report`), optional inputs, record fields, and
  `qaos study` commands, all additions under [decision 0035](0035-what-1.0-promises.md).
- An automatic optimiser for the skills waits until the benchmark and the ledger exist, and would be a
  developer tool, not part of the server.
