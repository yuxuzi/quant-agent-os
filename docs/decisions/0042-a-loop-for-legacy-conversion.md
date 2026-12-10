# 0042: A loop for legacy conversion, run by the client, decided by the developer

- Status: proposed on 2026-12-10, from the owner's request for a harness for `qaos legacy`; applies
  [0041](0041-a-harness-without-a-server-loop.md) to [0029](0029-legacy-conversion-is-a-local-draft.md)
- Date: 2026-12-10

## Context

`qaos legacy wrap` drafts tools from a fund's code, and the draft is not expected to pass first time
(decision 0029). Finishing it is a loop: run the contract test, read what failed, fix it, ask the developer
what only they can decide, run it again. A coding agent ran that loop by hand: it read the whole pytest
output each round, kept no record of what got better or worse, could not go back to a draft that worked,
and could delete a `TODO(convention)` itself, deciding what was the developer's to decide.

## Decision

**`qaos legacy` gives the loop its state, its checks, and its approvals; the client runs the loop.** All of
it runs on the developer's machine, in the draft's own `.qaos-legacy/` folder. Nothing runs on a server.

- **`check` is one round.** It runs the contract test once, through `run_command` (scrubbed environment,
  timeout), with one test per tool, and records the round: which tools pass, the one line that says why each
  failed, and the open TODOs. It prints what changed since the last round and one `Next:` line. The full
  output goes to the round's log, which a client opens only for the failure it is fixing.
- **`status` reads, never runs.** It prints the same from the saved rounds and the code as it is.
- **Checkpoints are automatic.** A round better than every earlier one (fewer tools failing, then fewer
  TODOs) keeps a copy of the draft; `restore` brings one back after keeping the current draft. Three rounds
  with the same failures is a stall, and `Next:` says to stop and ask, or restore.
- **The developer's decisions are questions only the developer approves.** `TODO(convention)`,
  `TODO(unit)`, `TODO(config)`, and `TODO(review)` are listed by id; `approve` records an answer only from a
  terminal, so a program, an agent included, cannot approve. The loop then checks the code: an approved
  answer whose TODO is still there is "to apply", and such a TODO that disappeared without an approval keeps
  the loop open. An approval changes no code and grants no permission (decision 0005 is untouched).
- **Done is a fact the loop states**: every tool passes, and every decision was made, the developer's by the
  developer.

## Consequences

- A round costs an agent a few hundred bytes instead of the test's output; the test in
  `tests/factory/test_legacy_loop.py` holds `check` under a fifth of pytest's own output on the fixture.
- Drafts made before this decision have one contract test for all tools; `check` still runs them, and
  names the single test, not each tool. Rewrapping gives the per-tool test.
- The terminal check is a speed bump, not a lock: a person can run a program that fakes a terminal. Like
  declared permissions (finding F-6), it states intent and catches the agent that follows its skill.
- `.qaos-legacy/` holds rounds and checkpoints the firm need not commit; its `.gitignore` leaves them out
  and keeps `state.json`, the record of the developer's approvals.
