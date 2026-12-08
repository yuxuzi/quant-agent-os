# Agent harnesses: what others do, and what 1.1 takes

Status: research notes for the [1.1 plan](release-1.1.md), gathered on 2026-12-07. Most sources are 2026
preprints or vendor posts; the numbers below are their authors' own, not reproduced here.

A **harness** is the code around a model that decides what it sees, what it can do, and when its work
counts as done. In qaos the client runs the loop ([decision 0016](../decisions/0016-clients-orchestrate.md)),
so the question for 1.1 is which parts of a harness belong to the platform.

## 1. Harnesses in general

| Source | What it found | What 1.1 takes |
| --- | --- | --- |
| [Meta-Harness](https://arxiv.org/abs/2603.28052) (Lee et al., Stanford, COLM 2026) | A coding agent that reads earlier harness code, scores, and full execution traces writes better harnesses than optimizers that read summaries; its harness leads hand-built ones on Terminal-Bench 2 | Traces must be complete and machine-readable before anything can be optimized: the run ledger comes first |
| [Don't Train the Model](https://joelniklaus-harness-optimization.hf.space/) (Niklaus, 2026): Meta-Harness on [Harvey's LAB](https://www.harvey.ai/blog/introducing-harveys-legal-agent-benchmark) | A frozen open model went from 63.4% to 80.1% of rubric criteria on 100 held-out legal tasks. The largest gain was code, not prompts: a deterministic step that puts the deliverable where the grader reads it, and a check that the draft is about the right matter. Prompt playbooks were model-specific "and can backfire". An audit rejected any iteration that read the test split | Gates are code. Each gate states what it checks. The benchmark keeps a sealed test split that harness changes never see |
| [Harvey LAB](https://www.harvey.ai/blog/introducing-harveys-legal-agent-benchmark) (2026) | 1,200+ long-horizon tasks, 75,000+ binary expert criteria, each tied to a deliverable file; a task passes only if every criterion passes ("all-pass"); frontier models complete under 10% | Report both the pooled criterion rate and all-pass, since all-pass alone is too sparse on a small task set |
| [Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) (Anthropic, 2025) | A machine-readable feature list as the definition of done, which the agent may only mark passing; a progress file; end-to-end checks, because unit tests let agents "declare the job done" too early | The study contract and the rules file are the definition of done, written before the work and not editable by the loop |
| [Harness design for long-running apps](https://www.anthropic.com/engineering/harness-design-long-running-apps) (Anthropic, 2026) | Separating the generator from the evaluator is "a strong lever"; a model grading its own work talks itself into approving it. "Every component in a harness encodes an assumption", so remove components as models improve | The evaluator is deterministic code in qaos, never the client's model. Each gate names the assumption it encodes, and the benchmark measures what removing it costs |
| [Harness engineering](https://openai.com/index/harness-engineering/) (Lopopolo, OpenAI, 2026) | Short agent instructions that point into a structured docs tree; errors that carry the fix ("inject remediation instructions"); progress comes from adding tools and guardrails, "not try harder" | qaos already returns `hint` and `retryable` on every failure; 1.1 gives each gate finding the same shape |
| [Elicitation or Expansion?](https://arxiv.org/abs/2610.27889) (Kim et al., 2026) | Harness gains at one attempt can reverse at larger attempt budgets, and aggregate gains hide losses on hard tasks | Report reliability over repeated runs (pass^k), by task difficulty |
| [Harness-Delta Attribution](https://arxiv.org/abs/2610.22466) and [Rethinking harness evaluation](https://arxiv.org/abs/2607.12227) (2026) | Evolved harnesses gain little on held-out tasks; on ALFWorld an estimated 89% of the gain was overfitting to the search tasks | Tuning skills against the benchmark is itself a search with trials: a dev split for tuning, a sealed split for reporting |

## 2. Agents that search for strategies

| Source | What it found | What 1.1 takes |
| --- | --- | --- |
| [The Deflated Sharpe Ratio](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551) and [The Probability of Backtest Overfitting](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2326253) (Bailey and López de Prado; Bailey, Borwein, López de Prado, and Zhu) | DSR corrects a Sharpe ratio for selection among many trials and for non-normal returns; CSCV estimates how often the in-sample winner falls below the median out of sample | Both as diagnostics of selection among recorded trials, not as leakage detectors. DSR needs at least two trials and their Sharpe variance; one trial is judged by PSR |
| [What survives honest evaluation?](https://arxiv.org/abs/2608.27734) (Gençay, 2026) | An LLM composes declarative strategies through validated tool calls; every evaluation is one ledger row; the Sharpe ratio is deflated by the ledger's trial count, and PBO is computed by CSCV on the ledger's return matrix. At their recorded search intensity, none of the LLM's discoveries was distinguishable from luck. **A deliberately leaky oracle with a Sharpe ratio of 35 passed both DSR and PBO** | Count trials from records, never from the model. Leakage is stopped by structure (lags, point-in-time data, a window the search cannot see), because the statistics do not catch it. A pre-registered hypothesis is one trial, judged by PSR. The records see only calls through qaos, so a holdout claim names that route |
| [Hard to Fool](https://arxiv.org/abs/2611.06607) (Zhang, 2026) | "The model is allowed to propose, and only trusted code is allowed to decide." A campaign contract is hashed before the first proposal; any change starts a new campaign. Discovery, validation, and holdout stores each open only to their own stage. The holdout opens once, after a durable receipt is written, and a crash still spends it. Acceptance is a conjunction of gates; a ranking only chooses among passers. Duplicates are refused before they spend a trial. One survivor had a net Sharpe of 2.94 in discovery and 3.34 in validation, and 0.26 on the holdout | The study contract, the one-use holdout with its receipt, and gates as a conjunction. Record raw and distinct trial counts both |
| [Quant-Arena](https://arxiv.org/abs/2610.30113) (2026) | Nine frontier models build features and scoring code with feedback only on 2022–2023, then freeze one strategy for a sealed 2024; none beat the equal-weight market | The freeze-then-holdout protocol, and the expectation that most searches should end in "not distinguishable from luck" |
| [Profit Mirage](https://arxiv.org/abs/2510.07920) (2025) | LLM trading agents' backtested returns shrink once the test period passes the model's training cutoff: the model remembers the market | A holdout before the client model's cutoff cannot rule out memory. The report says so, and the benchmark uses synthetic markets |
| [AlphaAgent](https://arxiv.org/abs/2502.16789) (KDD 2025) | Penalises factors whose expression trees resemble known ones (originality), complexity, and drift from the stated hypothesis | Later: a near-duplicate check before a trial is spent |
| [R&D-Agent-Quant](https://arxiv.org/abs/2505.15155) (Microsoft, NeurIPS 2025) | A multi-agent research and development loop that jointly optimises factors and models, checked by backtests | Out of scope: qaos has no server-side agents. A firm can drive qaos tools from such a loop as a client |

## 3. Agents that clean data

| Source | What it found | What 1.1 takes |
| --- | --- | --- |
| [AutoDCWorkflow](https://arxiv.org/abs/2412.06724) (EMNLP Findings 2025) | An LLM selects columns, inspects their quality, and writes a cleaning workflow of OpenRefine operations for a stated purpose; a benchmark of 142 purposes over 96 tables scores answers, data, and the workflow | The output is the workflow (a rules file), not just clean data, and the purpose decides what needs cleaning |
| [Indegene's data-quality agent](https://aws.amazon.com/blogs/machine-learning/how-indegene-is-modernizing-and-scaling-enterprise-data-quality-in-life-sciences/) (AWS, 2026) | The agent profiles data, proposes rules, and produces ready-to-run checks; people approve rules before they are centralised | Agent proposes, person approves, the approved rules run every day |
| Validator-in-the-loop with Great Expectations or pandera ([survey](https://arxiv.org/abs/2604.09163)) | Failing expectations drive incremental fixes until they pass, with an engineer approving the plan before production | `quality` findings and pandera schemas are the validator; the fix runs only from a saved rules file |

## 4. Platforms like qaos

| Platform | What it serves | Difference |
| --- | --- | --- |
| [OpenBB Open Data Platform](https://docs.openbb.co/python/extensions/interface/openbb-mcp) | Its REST routes as MCP tools, for many public data providers | Data access only; no approvals, evidence kinds, or run records |
| [FactSet](https://claude.com/marketplace/connectors/factset), [LSEG](https://www.lseg.com/en/solutions/ai-finance-solutions/lseg-mcp), [S&P Global (Kensho)](https://press.spglobal.com/2025-07-15-S-P-Global-and-Anthropic-Announce-Integration-of-S-P-Globals-Trusted-Financial-Data-into-Claude) | Vendors' licensed data over MCP | The vendor's data, hosted by the vendor. qaos serves a firm's own data and tools, hosted by the firm |
| [Vals AI Finance Agent](https://vals.ai/benchmarks/finance_agent) | A benchmark of analyst tasks on SEC filings; the best models score about 64%, and more tool calls tend to mean more accuracy | A benchmark, not a platform; its sealed test set is the practice 1.1 copies |

None of the platforms found ships a gate, a trial ledger, or a one-use holdout. The research systems
that do (Gençay, Zhang) each own the loop and the model. qaos would put the same controls behind MCP,
where any client and any model must pass them.

## 5. What 1.1 does not take

- **An automatic harness optimiser.** Meta-Harness needs a benchmark and complete traces first; 1.1 builds
  those. An optimiser that tunes the skills is a later step, and it would run as a developer tool, never in
  the server.
- **Model-judged rubrics.** Every gate in 1.1 is deterministic. A rubric a model grades is a measurement
  for the benchmark at most, labelled as such.
- **Multi-agent loops.** Decision 0016 stands.
