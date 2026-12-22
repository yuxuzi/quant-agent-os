# Upgrade drill 1.1.0 (1.1 step 7)

The drill in `tests/mock_funds/test_upgrade_drill_110.py` asks whether projects a firm generated at
1.0.9 and then changed in its own habit pass their own tests on the 1.1.0 candidate with no file
changed. Each project is rendered from the `v1.0.9` packs (extracted with `git archive`), changed
(five firm-style edits among 25 census stores), run green at 1.0.9 as a control, then has only its
`pyproject.toml` pin changed to this worktree and runs its own pytest again.

Run it (opt-in, needs the `v1.0.9` tag and is slow):

```bash
QAOS_UPGRADE_DRILL=1 QAOS_UPGRADE_DRILL_OUT=<folder> uv run pytest tests/mock_funds/test_upgrade_drill_110.py -n auto
```

Without `QAOS_UPGRADE_DRILL=1` the module is skipped.

Each run writes `results.jsonl` (one line per project) under `<folder>/<worker>/`. The findings are in
`FINDINGS.md`, with ids `U-110-NN`.

The census funds are the first 25 served clean funds of the 125-fund census in
`examples/mock-funds/census` (the candidate's census scripts; the tag's `funds.toml` had 50 funds).

The migration check (two stores) follows the 2.0.0 note's steps 1 to 5 in order, from the rewritten
CHANGELOG.md entry, and then runs the migrated store's tests. Its lint is reported, not asserted.
