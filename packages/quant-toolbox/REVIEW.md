# Quant Toolbox code review

**Scope:** Independent review of `packages/quant-toolbox`, including its cleaning workflow, risk
helpers, notification delivery, and the mock-fund/toolbox scenario runs recorded on 2026-12-12.

## Summary

The cleaning findings below were fixed on `main` in PR #189 before this branch was based on the
current upstream. This PR closes the remaining notification and risk-contract gaps. The documented
census runner covers 50 funds; the separate 25 Toolbox scenarios are use cases, not funds. The
full test suite passed on this branch: 7,007 passed, 46 skipped, 46 expected failures, and 8
warnings. The census and direct scenario runners completed; they surfaced the defects below in
addition to their expected refusals for malformed data.

## Findings and disposition

### High — A cleaning plan could silently modify a different or changed input

**Locations:** [cleaning CLI](./src/quant_toolbox/cleaning/__main__.py), [_check.py](./src/quant_toolbox/cleaning/_check.py)

Plans previously contained only steps, so a row-targeted plan could be applied to another file and
change a value at the same line. Fixed on `main` in PR #189: plans carry a schema version and source
fingerprint, and `fix` refuses a mismatch.

### Medium — CSV source-line numbers were logical-record numbers for multiline fields

**Location:** [_table.py](./src/quant_toolbox/cleaning/_table.py)

A quoted field containing a newline made later issues and edits point to the wrong physical line.
Fixed on `main` in PR #189 by tracking the physical line count consumed by each CSV record.

### Medium — Malformed cleaning-plan fields could escape CLI refusal handling

**Locations:** [_check.py](./src/quant_toolbox/cleaning/_check.py), [_fix.py](./src/quant_toolbox/cleaning/_fix.py)

Malformed JSON fields such as `"params": null` could raise an uncaught `AttributeError` instead of
returning the CLI's refusal code. Fixed on `main` in PR #189 by validating step fields and
converting malformed plans to `CleaningError`.

### Low — A refused first cleaning `fix` could create a history folder

**Location:** [cleaning CLI](./src/quant_toolbox/cleaning/__main__.py)

The command previously initialized version history before validating a plan that still needed a
human decision. Fixed on `main` in PR #189 by preflighting the plan before creating the history.

### Medium — Configured secrets were not redacted from outbound notices

**Location:** [Notifier.notify](./src/quant_toolbox/notify/_notifier.py)

A scenario placed a configured secret in a notice summary; the receiving channel got the original
text. Error and guard-generated text were redacted, but caller-created notice fields were not.
Fixed by redacting every outbound textual field, including subject, summary, source, facts, link,
and key, before channel delivery or muting-state persistence.

### Medium — Risk helpers did not share a missing-return and infinity policy

**Locations:** [risk_shares](./src/quant_toolbox/src/quant_toolbox/risk/_book.py), [volatility_contributions](./src/quant_toolbox/src/quant_toolbox/risk/_decomposition.py)

The book convention says a missing asset return counts as zero, and `risk_shares` already followed
that policy, while `volatility_contributions` let NaNs contaminate the covariance. Infinite values
could also overflow covariance calculations. Fixed by applying the documented zero-for-missing
convention consistently and refusing infinite weights/returns with actionable errors.

### Low — Empty exposure results needed explicit interpretation

**Location:** [exposures](./src/quant_toolbox/risk/_book.py)

An empty weight vector returned zero exposure, which is valid but could be mistaken for a loaded
zero-risk portfolio. The API now documents the empty-book semantics explicitly, and a test pins
`positions == 0` and zero measures to distinguish the empty input from a non-empty zero book.

## Validation

- Full suite, `uv run pytest -n 5`: 7,007 passed, 46 skipped, 46 xfailed, 8 warnings in 482.59s.
- Focused Toolbox/scenario tests: 296 passed, 2 skipped, 1 warning.
- `uv run ruff check .`: passed; `uv run ruff format --check .`: 966 files formatted;
  `uv run mypy`: no issues in 354 source files.
