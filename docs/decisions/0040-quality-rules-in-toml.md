# 0040: Quality rules are TOML data in Quant Toolbox

- Status: accepted on 2026-12-12; builds on [0038](0038-data-quality-and-notices.md) and the pandas quality
  plan ([quant-toolbox-quality-frame](../plans/quant-toolbox-quality-frame.md), step 4)
- Date: 2026-12-12

## Context

A notebook decides which checks and fixes a dataset needs, and then a scheduled job has to run the same
decisions. Until now the decisions lived in the notebook as code. Saving them as Python would mean the job
imports whatever the file names, so a rules file could run anything the importing process can reach.

## Decision

**Saved quality rules are TOML data that name checks and fixes.** `qf.Rules` holds the data kind, the checks
and their options, the severities, the fixes and their options, and the fix classes allowed. `to_toml` writes
it by hand-readable TOML, and `from_toml` reads it back equal. The file holds no code and imports nothing.

**A firm's own functions are supplied by name at run time.** A rule may name a check that is not built in, such
as `my_rule`. Its function, or a pandera schema, is passed as `qf.run(frame, rules, functions={"my_rule": fn})`.
A name with no function is refused, and so is a function the rules do not name. Nothing in the file is imported
or loaded, which keeps the explicit registration of [decision 0020](0020-a-firms-own-server.md) and the rule
that a tool is named in the firm's own code.

**`qf.run` is a composition of check then fix, with no new semantics.** It runs `check` on the frame, then `fix`
on that report with the rules' allowed classes. Its findings are those of the equivalent `check` call, and its
fixes those of `fix(..., on=report, allow=...)`. A saved rule therefore cannot find or change anything the
notebook call would not, and a fix still runs only when its class is allowed. A check still never changes data.

## Boundaries

- The rules file is configuration, not an agent tool. Nothing reads it to choose what runs next, and no
  platform component calls `run`; a scheduled job of the firm's does.
- Options belong to built-in checks and fixes only. A firm's function takes its own arguments inside its
  code, so `run` refuses options given to one.
- No new dependency: the file is read with the standard library's `tomllib`, and written by a small writer.

## Consequences

- `quant_toolbox.quality.frame` gains `Rules`, `Run`, and `run`, with the API lock updated.
- A saved rule is reviewed as text: a diff shows a changed threshold or fix. An unknown fix, a bad option, or a
  bad severity is refused when the file is read; a check the file names but no function supplies is refused when
  the job runs.
