# Quant Analytics tutorial files

The files [the Quant Analytics tutorials](../../docs/tutorials/analytics/README.md) use. Harwick Vale
Capital, its managers, its stocks, and every number are fictional and generated.

| File | Used in | What it is |
| --- | --- | --- |
| `env.sh` | Setup, and each new terminal | Tutorial settings (`$REPO`, `$DATA`, `$DESK`, and `QUANT_AGENT_OS_HOME`, with everything in `~/qaos-analytics`) and the `qaos`, `cleaning`, and `walkthrough` commands. Source it from any folder |
| `walkthrough.py` | Every tutorial | The calls the AI client makes, made with no model: to rehearse, to check an answer, or as a fallback in a demonstration |
| `board_pack.py` | 6 | The reference board pack: a tear sheet, a risk report, and a deck, in the house style |
| `brand/` | 6 | Harwick Vale's `report.toml` and logo |
| `make_data.py` | | Writes every file in `data/`, deterministically, with numpy alone |
| `data/flagship.csv` | 1, 6 | The flagship and its 60/40 benchmark, daily, 2018 to 2025 |
| `data/flagship_monthly.csv` | 3 | The flagship's monthly returns |
| `data/book_assets.csv`, `data/book_factors.csv` | 4, 6 | The book's ten sleeves and four factors, daily |
| `data/book_weights.csv` | 4, 6 | Today's weight per sleeve |
| `data/calder_returns.csv` | 2, 3 | A manager's file as it arrives: percent text, a restated month, and a gap |
| `data/orrin_returns.csv` | 3 | A second manager's 30 months |
| `data/signal_scores.csv`, `data/universe_returns.csv` | 5, 7 | A daily score for 50 stocks and their returns, 2021 to 2025 |
| `studies/revision-score.toml` | 7 | The study's contract: the in-sample and holdout windows, the costs, and what will be tried |

The markets have the shape of 2018 to 2025, with stress where the real episodes were, so the
historical stress windows have something to find. `tests/integration/test_analytics_tutorials.py`
checks that `make_data.py` writes these files and that the tutorials show the figures the tools
return.
