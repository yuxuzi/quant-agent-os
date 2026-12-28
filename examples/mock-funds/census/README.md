# The census: 125 more mock funds

The seven funds beside this folder are full estates, each with its own cloud, database, sign-in, and
tools. The census is wider and shallower. It covers 125 more business shapes, from a trend follower and a
catastrophe-bond fund to crypto marked every calendar day and a 400-name statistical arbitrage. Each
fund has the data habits such a fund really has, and all 125 are adopted the same way, so one change to
the platform is measured at 125 funds in about three seconds.

Every name and number is fictional and generated.

| Part | What it is |
| --- | --- |
| [`funds.toml`](funds.toml) | The 125 funds: kind, currency, frequency, history, assets, volatility, quirks, and report colour |
| [`census_build.py`](census_build.py) | The funds' side. It imports nothing of the platform. It writes each fund's returns, NAV, weights, signal, and holdings files, its `report.toml`, a second vendor's returns for each `vendor_pair` fund, and known answers computed with numpy alone |
| [`census_run.py`](census_run.py) | The adoption. It serves each fund's folder through a `DirectoryDatasetStore` and calls `list_datasets`, `analyze_performance`, `analyze_risk`, `analyze_signal`, and `run_backtest` by reference, as a client would. Then it writes the fund's tear sheet with Quant Toolbox, branded from `report.toml` |
| [`census_research.py`](census_research.py) | The funds' research files for 1.1's studies: a planted edge, noise, and a look-ahead leak per fund, with what each is. It imports nothing of the platform |
| [`census_study.py`](census_study.py) | `StudyBench`: one fund's study as a client and its user run it (register, search, `selection_report`, the holdout), recorded in a run store. The tests `tests/mock_funds/test_census_11_*.py` drive it, one scenario per fund |
| [`expected.toml`](expected.toml) | The expected outcome of every census call (schema 1): which refusals are by design, which figures differ from the known answer and why, each with the habit, the reason, and the finding that records it. Anything not listed must be served and exact. Defects get their own `[[defect]]` table and are never accepted |
| [`census_eval.py`](census_eval.py) | The evaluator: runs the census for the given seeds, compares every observation with `expected.toml`, and fails on any unclassified outcome. Prints a summary by disposition and habit, then the first mismatch per fund; `--out` writes a run manifest (seeds, funds, git commit, package versions, input hashes, a verdict per call) |
| [`census_scenarios.py`](census_scenarios.py) | The 20 scenarios, each applied at every fund: ten change the market (a 2008 drawdown, a flash crash, a real +400% bar, an exchange halt, a money-market and a crypto scale, a short history, and more; the known answers are the changed market's), ten change how the files arrive (an Excel export, pandas' timestamps, `#N/A` blanks, a newest-first or truncated file, a European export, and more). It imports nothing of the platform |
| [`scenarios.toml`](scenarios.toml) | What the platform must do in each scenario: give the changed market's known answers (judged by `expected.toml`), answer as without a delivery scenario (`invariant`), or refuse naming the cause (`refused`) |
| [`FINDINGS.md`](FINDINGS.md) | What the census measured, what changed because of it, and what is left |
| [`findings-current-1.0.9.md`](findings-current-1.0.9.md) | Current-version sweep across all 125 funds (2026-12-18): outcomes, inconsistencies, UX gaps, and Quant Toolbox candidates |
| [`findings-11b/`](findings-11b/) | Round 1.1b at 50 funds: the released tools, Quant Toolbox's `qf`, the generated applications, and loop 2, each finding tagged for 1.0.5 or 1.1 |
| [`findings-11c/`](findings-11c/) | Round 1.1c at 75 funds: seven more habits (stale prices, unadjusted splits, ticker changes, zeros for blanks, month-start dates, percent text, summary rows), each finding tagged for 1.0.6 or 1.1 |
| [`findings-11d/`](findings-11d/) | Round 1.1d at 100 funds: nine more habits (identifier chains and overlaps, reverse splits, true holiday zeros, NAV levels, accounting parentheses, Excel serial dates, title lines, restated rows), each finding tagged for 1.0.7 or 1.1 |
| [`census_strategies.py`](census_strategies.py) | Round 1.0.9 step 4: one strategy and mandate per fund, in its own habit, with 30 planted faults (10 leaks, 10 breaches, 10 defects) |
| [`findings-109/`](findings-109/) | Round 1.0.9 at 125 funds: the strategy protocol's contract and limits, five findings (F-109-01 to 05), 30 planted faults caught or missed. Its `store.md` adopts each fund into the `quant-strategies` store as its README says: six findings (F-109-S01 to S06), 30 planted faults, 95 clean funds served |
| [`findings-108/`](findings-108/) | Round 1.0.8 at the 35 vendor pairs: `qf.compare` and the `quant-data` pack's `compare`, scored against each pair's planted causes and five breaks |
| [`tests/mock_funds/test_census.py`](../../../tests/mock_funds/test_census.py) | Keeps every finding true |

```bash
uv run python examples/mock-funds/census/census_run.py /tmp/census   # build, run, print the table
uv run pytest tests/mock_funds/test_census.py
uv run python examples/mock-funds/census/census_eval.py                          # default seed
uv run python examples/mock-funds/census/census_eval.py --seeds 20261225-20261324  # 100 seeds, opt-in
uv run python examples/mock-funds/census/census_eval.py --scenarios all             # 20 scenarios x 125 funds, about 5 minutes
uv run python examples/mock-funds/census/census_eval.py --scenarios european_csv --funds grinton,tidewater
```

An outcome is `refused_by_design`, a `known_limitation`, an `expected_difference`, or a `defect`; some
occur on some seeds only (a random draw decides, for example, whether a planted outlier is below -100%).
The header of `expected.toml` defines them.

| Quirk | Funds |
| --- | --- |
| Fat tails, jumps, a crash | tidewater, dunmore, jessamine, kittering, ashcombe, juniper, netherby, redhill, upwood, edgecote, glenmorris, hartington, polperro, alderbury, riddlesden, sawley, tollerton; brackenridge, glenhollow, thornbury, bellmoor, dovercourt, gorsebrook, moorcroft, trevose, ambleforth, carrowmore, dunsford, minstead, bramhope, pickering, zouch; farrowgate, fenwick, orrington, westleigh, merriott, rushmere, undercliffe, chillington, meldreth, sawley, wrington |
| Monthly, quarterly, weekly, calendar-day data | eskerfield, farrowgate, glenhollow, marlowe, oakhanger, rosscarbery, cranleigh, gorsebrook, inglewood, moorcroft, penhallow, selworthy, carrowmore, hollinsclough, merriott, undercliffe, beckhampton, barnack, eyam, grinton, lavenham, tideswell, bramhope, kirkby, langthwaite, orby, pickering, sawley; ivelmoor, northam, elmstead, kelsall, vellacott, brantwick, fallowfield, kilnsey, zeals, ilmington, quenington, yoxford, easthorpe, ilkley, riddlesden, vobster, ashwell; saltash, orrington, upwood, ambleforth, lindridge, rushmere, dunsford, nunney, alfriston, fairlight, gatcombe, wrington; kittering, redhill, glenmorris, polperro, tollerton |
| Tokyo trading calendar, non-USD books | pellingham, hartsdown, deverell, northcote; ivelmoor, marlowe, oakhanger, pellingham, saltash, ulverston, elmstead, hartsdown, kelsall, langridge, orrington, selworthy, upwood, westleigh, carrowmore, deverell, edgecote, hollinsclough, pennard, wolvercote, beckhampton, aldwincle, barnack, chedworth, eyam, grinton, ilmington, lavenham, quenington, shilstone, tideswell, buckden, chillington, kirkby, langthwaite, northcote, orby, quorndon, uplyme, vobster, ashwell |
| Gaps, a late asset, a stale asset, assets that end early | calloway, farrowgate, rosscarbery, moorcroft, penhallow, redhill, yelverton, pennard, aldwincle, uffington, northcote, orby, uplyme; brackenridge, oakhanger, elmstead, inglewood, yarcombe, ilmington, easthorpe, vobster, zouch; northam, inglewood, langthwaite; rosscarbery, fenwick, upwood, lindridge, buckden, gatcombe, ilkley, pickering, ashwell |
| Appraisal smoothing | eskerfield, ivelmoor, northam, cranleigh, elmstead, inglewood, kelsall, vellacott, brantwick, fallowfield, kilnsey, zeals, barnack, bramhope, easthorpe, ilkley, orby, vobster, ashwell |
| Long/short, leverage, 400 names, a cash sleeve | harrowby, lowther, quenby, thornbury, dovercourt, langridge, yelverton, abbotsbury, aldwincle, hendon, quorndon; quenby, whitlock, netherby, westleigh, ottercombe, abbotsbury; lowther, langridge; dunmore, varley, quarrington, zetland, dalbury |
| Returns in percent, a repeated date, a text column, weights as a column | ulverston, penhallow, eyam, alfriston; yarrowby, vellacott, nunney; zennor, yelverton, yoxford; whitlock, trevose |
| A fat-finger outlier, day-first dates, a -100% delisting, a duplicated column | dovercourt, hartsdown, redhill, polperro; juniper, selworthy; kelsall, moorcroft, ravenglass; langridge, zetland |
| A second vendor's returns file, long form (`vendor_pair`) | tidewater, calloway, eskerfield, ivelmoor, marlowe, oakhanger, quenby, saltash, ulverston, varley, alderbury, bramhope, chillington, dalbury, easthorpe, fairlight, gatcombe, hendon, ilkley, kirkby, langthwaite, meldreth, northcote, orby, pickering, quorndon, riddlesden, sawley, tollerton, uplyme, vobster, wrington, yealmpton, zouch, ashwell |
