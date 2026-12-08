# Quant Toolbox scenarios

Twenty-five quants at fictional firms use Quant Toolbox directly, with no platform in between: a monthly
GBP letter, a Tokyo price file with holiday gaps, a long/short book's risk, a board stress pack, PV01, a
momentum study, a purged cross-validation, branded tear sheets in HTML, Markdown, and Quarto, a PDF
factsheet, an Excel round trip, a messy vendor CSV, restated NAV vintages, a SQLite warehouse, and nightly
notices. Each scenario plants the data habits such a desk has and checks the toolbox against answers
computed with numpy alone, and its refusals of bad input by name.

Every name and number is fictional and generated.

| Part | What it is |
| --- | --- |
| [`scenarios.toml`](scenarios.toml) | The 25 specs: who, the task, the toolbox names used, the quirks, the known answers, the refusals |
| [`_harness.py`](_harness.py) | `Outcome`: `close`, `true`, `refuses`, and `finding` |
| `s01_…py` to `s25_…py` | One scenario each, `run(out) -> Outcome` |
| [`run_all.py`](run_all.py) | Runs them and prints one row each, with any failed check and the findings |
| [`FINDINGS.md`](FINDINGS.md) | What held, what changed, and what is left |
| [`tests/mock_funds/test_toolbox_scenarios.py`](../../../tests/mock_funds/test_toolbox_scenarios.py) | Keeps every check passing |

```bash
uv run python examples/mock-funds/toolbox-scenarios/run_all.py
uv run pytest tests/mock_funds/test_toolbox_scenarios.py
```
