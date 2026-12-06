import { RECORDED } from './recordedResponses';

export type PersonaId = 'growth-pm' | 'value-analyst' | 'auditor';

/** One real call to the Portfolio Intelligence server, recorded by website/record_demo.py. */
export interface RecordedCall {
  persona: PersonaId;
  tool: string;
  arguments: Record<string, unknown>;
  response: {
    duration_ms: number;
    is_error: boolean;
    result: Record<string, unknown>;
  };
}

export interface DemoScenario {
  id: string;
  label: string;
  badge: string;
  prompt: string;
  expectedStatus: 'ok' | 'denied' | 'abstained';
  summary: string;
  call: RecordedCall;
}

export const DEMO_SCENARIOS: DemoScenario[] = [
  {
    id: 'growth-var',
    label: 'Firm VaR by convention',
    badge: 'Firm tool · computed',
    prompt: 'What is the growth book 95% one-month VaR by our firm convention?',
    expectedStatus: 'ok',
    summary:
      'Runs the firm’s own book_var Python function, served as a tool. The client passes a book name; the return series stay on the server.',
    call: RECORDED['growth-var'],
  },
  {
    id: 'growth-risk',
    label: 'Factor risk decomposition',
    badge: 'Quant Toolbox · by reference',
    prompt: 'Decompose the growth book’s volatility and factor exposures against our factors dataset.',
    expectedStatus: 'ok',
    summary:
      'Euler volatility contributions and OLS factor exposures, computed deterministically from dataset ids, with the conventions and data versions stated.',
    call: RECORDED['growth-risk'],
  },
  {
    id: 'research-citation',
    label: 'Cited research retrieval',
    badge: 'Quant Research · cited',
    prompt: 'Does our internal research say anything about momentum crash risk in concentrated growth books?',
    expectedStatus: 'ok',
    summary:
      'Returns passages from the firm’s own notes, each with its file, lines, and section. Retrieved text stays marked untrusted.',
    call: RECORDED['research-citation'],
  },
  {
    id: 'research-report',
    label: 'Composite report',
    badge: 'One tool call · no model',
    prompt: 'Give me a report on momentum with the growth book performance against its benchmark.',
    expectedStatus: 'ok',
    summary:
      'One deterministic composite tool keeps retrieved research and computed metrics apart, each labelled with its kind and source.',
    call: RECORDED['research-report'],
  },
  {
    id: 'access-refusal',
    label: 'Cross-desk access refusal',
    badge: 'Fails closed',
    prompt: 'Show me the value desk book performance (growth-pm trying to read value-book).',
    expectedStatus: 'denied',
    summary:
      'The growth desk cannot see value-book, and to its client the dataset looks missing. The audit record names the refusal.',
    call: RECORDED['access-refusal'],
  },
  {
    id: 'abstention',
    label: 'No evidence, no answer',
    badge: 'Abstention',
    prompt: 'What is the duration of our municipal bond holdings?',
    expectedStatus: 'abstained',
    summary:
      'When the firm’s research holds nothing on the question, the search abstains and returns no passages rather than a guess.',
    call: RECORDED['abstention'],
  },
];

/** From `uv run kestrel-perf-report report` on a freshly generated project, with its synthetic demo returns. */
export const PERFORMANCE_REPORT_SAMPLE = {
  project: 'kestrel-perf-report',
  template: 'quant-apps/performance-report',
  periodsPerYear: 252,
  frequencySource: 'daily, inferred from the dates',
  asOfDate: '2024-11-01',
  horizons: [
    { book: 'Equity L/S', mtd: '0.28%', qtd: '0.63%', ytd: '21.12%', oneYr: '17.33%', threeYr: '14.02%', itd: '12.45%', sharpe: '1.71', maxDd: '-6.82%' },
    { book: 'Macro', mtd: '-0.74%', qtd: '1.07%', ytd: '13.01%', oneYr: '15.69%', threeYr: '20.92%', itd: '19.75%', sharpe: '1.45', maxDd: '-16.01%' },
    { book: 'Stat Arb', mtd: '-0.54%', qtd: '-1.04%', ytd: '12.11%', oneYr: '13.41%', threeYr: '7.50%', itd: '5.87%', sharpe: '0.78', maxDd: '-9.05%' },
    { book: 'Index', mtd: '-0.20%', qtd: '-6.42%', ytd: '10.01%', oneYr: '0.95%', threeYr: '10.68%', itd: '10.79%', sharpe: '0.79', maxDd: '-15.48%' },
  ],
};

export const TEMPLATE_SOURCES = [
  {
    step: 'Built in',
    title: 'Tested templates',
    body: 'One application per stage of a fund’s work, an all-in-one research lab, and agent tools.',
    names: ['quant-apps', 'quant-baseline', 'agent-tool', 'python · library · fastapi'],
  },
  {
    step: 'Fork',
    title: 'Make one yours',
    body: 'Copy a built-in template into your repository, edit it by hand or with a coding assistant, and check it.',
    names: ['qaos app template fork', 'qaos app template check'],
  },
  {
    step: 'Your own',
    title: 'Your firm’s pack',
    body: 'Any pack directory, or a git pack pinned to a commit and a digest, so every desk gets the same files.',
    names: ['packs/desk-research', 'gh:your-org/quant-packs'],
  },
];

export const CUSTOMIZATION_LEVELS = [
  { level: 1, what: 'Conventions and data', where: '`config.toml`' },
  { level: 2, what: 'What appears, per audience', where: '`config.toml`' },
  { level: 3, what: 'Your signals, rules, checks', where: '`firm/`' },
  { level: 4, what: 'Anything else', where: 'any file, guarded by tests' },
];

export type BuildPathId = 'generate' | 'baseline' | 'custom' | 'legacy';

export interface BuildPath {
  id: BuildPathId;
  title: string;
  useWhen: string;
  command: string;
  sampleOutput: string;
  points: string[];
}

export const BUILD_PATHS: BuildPath[] = [
  {
    id: 'generate',
    title: 'Generate an app',
    useWhen: 'You want a working application for one stage of the fund’s work.',
    command: `uv run qaos app new performance-report kestrel-perf-report --defaults
cd kestrel-perf-report
uv run kestrel-perf-report report
uv run kestrel-perf-report reconcile admin_returns.xlsx --tolerance-bps 1`,
    sampleOutput: `Created .../kestrel-perf-report with pytemplate-uv==3.8.1.
  ok  uv sync
  ok  uv run ruff check .
  ok  uv run ruff format --check .
  ok  uv run mypy kestrel_perf_report tests
  ok  uv run pytest`,
    points: [
      'Four applications, one per stage, exchanging plain CSV files, and a fund dashboard that reads the same files: use one alone or replace any of them.',
      'Formulas come from Quant Toolbox, pinned to a release, so numbers change only when you move the tag.',
      'Known-answer tests ship with the project and fail if someone later breaks a metric.',
    ],
  },
  {
    id: 'baseline',
    title: 'Start from the baseline',
    useWhen: 'You are starting a research project and want study, backtest, and report in one place.',
    command: `uv run qaos app new quant-lab rev-lab --defaults
cd rev-lab
uv run rev-lab study --demo
uv run rev-lab backtest --demo
uv run rev-lab walk-forward --demo
uv run rev-lab report`,
    sampleOutput: `Mean rank IC -0.0016 (Newey-West t -0.19) over 750 bars.
Net Sharpe 0.19, net return 0.49% a year, turnover 186% a year.
Out-of-sample net Sharpe -0.32 over 189 bars in 3 folds; lookbacks chosen: 252, 252, 252.
results/20261203T213957Z-backtest-momentum/
  results.json   metrics, parameters, data fingerprint, code version
  config.toml    the exact parameters; --config repeats the run`,
    points: [
      'Bias tests ship with the project: no look-ahead, a real trade lag, and costs that only cost.',
      'One `config.toml` drives every command; each run writes its own folder and none overwrites another.',
      'The sample is random walks, so finding no edge is the expected result.',
    ],
  },
  {
    id: 'custom',
    title: 'Use your firm’s template',
    useWhen: 'Your desks should all start from the fund’s own conventions and layout.',
    command: `uv run qaos app template fork quant-baseline/quant-lab packs/desk-research --profile-id desk
uv run qaos app template check desk-research   # after each edit
uv run qaos app new desk-research q4-momentum --defaults

# or share a pack from git, pinned
uv run qaos app template add gh:your-org/quant-packs --name firm \\
  --ref v1.0.0 --commit SHA --digest HASH`,
    sampleOutput: `  ok  desk (26 files)
Registered template 'desk-research': use template = "desk-research" in a spec.`,
    points: [
      'Every template is a pytemplate-uv pack: questions in `questions.yml`, files in `template/`, extras in `components/`.',
      'A git pack is fetched once and held to its commit and digest; a moved tag is refused.',
      'A generated project is yours from the first commit. No command rewrites it from a newer template.',
    ],
  },
  {
    id: 'legacy',
    title: 'Wrap legacy Python',
    useWhen: 'The fund already has the code: signals, risk engines, report scripts.',
    command: `uv run qaos legacy scan src/firm_quant --write legacy.toml
uv run qaos legacy wrap legacy.toml --out legacy_tools
uv run pytest legacy_tools/test_tools.py   # fix, rerun, until it passes`,
    sampleOutput: `expose   typed, documented, pure        -> app.expose(...) in server.py
facade   untyped, prints, reads settings -> a thin typed function in facades.py
service  keeps state or starts slowly    -> service/app.py + stubs.py
wrote legacy_tools/  (server.py, facades.py, conftest.py, test_tools.py)`,
    points: [
      'The scan reads code with `ast` and never imports it, so code that needs the fund’s database still scans.',
      'The legacy code stays unchanged; facades add types, docstrings, and data by reference.',
      'The result is a draft: TODOs say what to decide, and its test fails until none are left. On the test fixture: 7 tools, 45 TODOs.',
    ],
  },
];

export interface ServeStep {
  title: string;
  body: string;
  /** Set when `command` is a file's contents rather than a shell command. */
  file?: string;
  command: string;
  sampleOutput?: string;
  chips?: string[];
}

export const SERVE_STEPS: ServeStep[] = [
  {
    title: 'Name what you serve',
    body: 'A short server file in your own code lists every tool. `include` adds generated tools; `expose` turns an existing function into one. There is no plugin discovery.',
    file: 'serve.py',
    command: `from quant_agent_os.registration import FirmApp, Series
from quant_platform import serve_apps
from quant_toolbox.performance import max_drawdown
from desk_risk.tools import registry

risk = FirmApp("risk", instructions="Report the figures as computed.")
risk.include(registry())  # the tools the template generated
risk.expose(max_drawdown, returns=Series,  # a function you already have
            convention="Compounded wealth, peak to trough")

serve_apps([risk], datasets=datasets, port=8765)`,
    sampleOutput: 'Serving 9 tools at http://127.0.0.1:8765/mcp (MCP) and /v1 (REST) to 1 key.',
  },
  {
    title: 'Decide who gets in',
    body: 'Hashed API keys with scopes, revoked without a restart, or your identity provider’s OAuth tokens through Entra or Cognito JWKS.',
    command: 'PM=$(uv run qaos keys new --principal pm --scope tools:list --scope tools:call)',
    sampleOutput: `no key:          refused: Send an API key as 'Authorization: Bearer <key>'.
revoked key:     refused: Unknown or revoked API key.
tools:list only: refused: This API key lacks the 'tools:call' scope.`,
  },
  {
    title: 'Decide what each caller sees',
    body: 'An access file gives each desk its tools and datasets. Anything not listed is refused, a refused dataset looks missing, and an invalid file allows nothing.',
    file: 'access.toml',
    command: `[groups.risk]
tools = ["list_datasets", "check_risk_limits", "risk_report", "analyze_risk"]
datasets = ["portfolio"]

[groups.research]
tools = ["list_datasets", "analyze_performance", "max_drawdown"]
datasets = ["fund"]`,
  },
  {
    title: 'Connect the AI client',
    body: 'The same server answers MCP, REST, and the Python SDK. The client chooses the tools; numbers travel as dataset references.',
    command: `claude mcp add --transport http desk-risk http://127.0.0.1:8765/mcp \\
  --header "Authorization: Bearer $PM"`,
    chips: ['Claude Code', 'Cursor', 'VS Code', 'MCP', 'REST', 'Python SDK'],
  },
  {
    title: 'Approve and audit',
    body: 'Tools are read-only by default. A consequential call waits for a single-use human approval, and every call is recorded under its caller.',
    command: 'uv run qaos runs report --from 2026-11-01 --to 2026-12-01',
    sampleOutput: `## By tool

| Tool                | Versions | Calls | OK | Refused | Needs approval | Approved per call |
|---------------------|----------|-------|----|---------|----------------|-------------------|
| analyze_performance | 1.0.2    | 2     | 1  | 1       | 0              | 0                 |
| analyze_risk        | 1.0.2    | 3     | 3  | 0       | 0              | 0                 |`,
  },
];

export interface ToolCatalogEntry {
  name: string;
  toolset: 'research' | 'analytics' | 'factory' | 'firm';
  version: string;
  permissions: string[];
  description: string;
  sampleArgs: Record<string, unknown>;
  hasMcpAppView?: string;
}

export const FALLBACK_TOOLS: ToolCatalogEntry[] = [
  {
    name: 'book_var',
    toolset: 'firm',
    version: '1.0.0',
    permissions: ['read_local_data'],
    description: 'Firm-owned Python function registered via FirmApp.expose: historical nearest-rank VaR at current weights.',
    sampleArgs: { book: 'growth', confidence: 0.95 },
  },
  {
    name: 'analyze_performance',
    toolset: 'analytics',
    version: '1.0.2',
    permissions: ['read_local_data'],
    description: 'Full return, ratio, drawdown, and statistical confidence suite from Quant Toolbox. Serves MCP App UI.',
    sampleArgs: { returns: { dataset: 'growth-book', column: 'book' }, benchmark: { dataset: 'growth-book', column: 'benchmark' } },
    hasMcpAppView: 'ui://quant-agent-os/performance.html',
  },
  {
    name: 'analyze_risk',
    toolset: 'analytics',
    version: '1.0.2',
    permissions: ['read_local_data'],
    description: 'Euler volatility contributions, Cornish-Fisher VaR, factor exposures, historical stress, and factor models.',
    sampleArgs: {
      portfolio_id: 'growth',
      weights: { ALDER: 0.35, BIRCH: 0.3, CEDAR: 0.2, DOGWOOD: 0.15 },
      asset_returns: { dataset: 'growth-assets' },
      factor_returns: { dataset: 'factors', columns: ['market', 'size', 'value', 'momentum'] },
    },
  },
  {
    name: 'analyze_signal',
    toolset: 'analytics',
    version: '1.0.2',
    permissions: ['read_local_data'],
    description: 'A signal’s predictive power: IC and rank IC per horizon with HAC t-statistics, quantile returns and spread, and autocorrelation.',
    sampleArgs: { signal: { dataset: 'momentum-signal' }, returns: { dataset: 'universe-returns' } },
  },
  {
    name: 'run_backtest',
    toolset: 'analytics',
    version: '1.0.2',
    permissions: ['read_local_data'],
    description: 'Simulated net returns of a signal traded with a lag and costs: quantile or dollar-neutral weights, caps, and weekly to quarterly rebalancing.',
    sampleArgs: { signal: { dataset: 'momentum-signal' }, returns: { dataset: 'universe-returns' }, cost_bps: 10 },
  },
  {
    name: 'find_related_signals',
    toolset: 'research',
    version: '1.0.2',
    permissions: ['read_local_data'],
    description: 'Cited keyword search with entity links and a small graph of extracted facts, plus optional semantic search, over the firm corpus.',
    sampleArgs: { query: 'momentum crash risk in growth portfolios' },
  },
  {
    name: 'get_source_passage',
    toolset: 'research',
    version: '1.0.2',
    permissions: ['read_local_data'],
    description: 'Fetches a cited chunk by id with optional surrounding context passages in reading order.',
    sampleArgs: { chunk_id: 'momentum-crash-risk.md#1', context: 1 },
  },
  {
    name: 'research_report',
    toolset: 'research',
    version: '1.0.2',
    permissions: ['read_local_data'],
    description: 'Deterministic composite workflow combining cited signal spec + computed performance metrics.',
    sampleArgs: {
      focus: 'momentum',
      returns: { dataset: 'growth-book', column: 'book' },
      benchmark: { dataset: 'growth-book', column: 'benchmark' },
    },
  },
  {
    name: 'list_datasets',
    toolset: 'analytics',
    version: '1.0.2',
    permissions: ['read_local_data'],
    description: 'Lists datasets permitted to the authenticated caller along with row/column counts and SHA-256 fingerprints.',
    sampleArgs: {},
  },
  {
    name: 'describe_template',
    toolset: 'factory',
    version: '1.0.2',
    permissions: [],
    description: 'Inspects a Quant App Factory template: its profiles (alpha-research, strategy-backtest, risk-monitor, performance-report, fund-dashboard), components, and questions.',
    sampleArgs: { template: 'quant-apps', profile: 'performance-report' },
  },
  {
    name: 'check_spec',
    toolset: 'factory',
    version: '1.0.2',
    permissions: [],
    description: 'Checks a draft app spec: ready with the exact files, or every problem to fix. The user creates the project in a terminal.',
    sampleArgs: { spec: { name: 'desk-risk', template: 'quant-apps', profile: 'risk-monitor' } },
  },
];

export interface TutorialLab {
  id: number;
  title: string;
  time: string;
  audience: string;
  goal: string;
  command: string;
  sampleOutput: string;
  whatThisShows: string;
}

export const TUTORIAL_LABS: TutorialLab[] = [
  {
    id: 1,
    title: 'Your First Report',
    time: '5 min',
    audience: 'CEO, COO, Engineer',
    goal: 'Run one deterministic cycle with zero AI model involved and observe evidence separation + refusal handling.',
    command: 'uv run python examples/portfolio-research/portfolio_research.py',
    sampleOutput: `## Findings
- computed: Annualized return of synthetic-balanced-2025 is 4.82%. [sources: synthetic-balanced-2025 (12 periods)]
- computed: Maximum drawdown of synthetic-balanced-2025 is -2.10%. [sources: synthetic-balanced-2025 (12 periods)]
## Provenance
| 1 | annualized_return | 1.0.0 | ok | 0.188 ms |
| 2 | max_drawdown      | 1.0.0 | ok | 0.118 ms |`,
    whatThisShows: 'Every figure names its evidence kind (computed), tool version, and run ID. Unknown or refused tools never halt valid steps.',
  },
  {
    id: 2,
    title: 'Numbers by Reference',
    time: '5 min',
    audience: 'Head of Quant, PM',
    goal: 'Compute Sharpe, beta, alpha, and Euler risk shares by dataset ID so raw returns never enter the model.',
    command: `uv run qaos data add examples/tutorial/data/fund_returns.csv --id fund
uv run python examples/tutorial/lab_analytics.py`,
    sampleOutput: `Added dataset fund: 36 rows, columns fund, benchmark (sha256 cab59d43f0a99633).
Its dates show 12 periods per year.
  annualized_return    0.1054
  sharpe_ratio         1.1043
  max_drawdown        -0.0803
  Sharpe convention: mean excess over sample deviation, times sqrt(periods per year)`,
    whatThisShows: 'Every result states its convention and data fingerprint. Corrupt CSVs are refused at ingestion; thin samples draw explicit warnings.',
  },
  {
    id: 3,
    title: 'Generate a Risk Application',
    time: '10 min',
    audience: 'CTO, Quant Engineer',
    goal: 'Generate a standalone, tested risk-monitor project, owned by the firm, from one AppSpec.',
    command: `uv run qaos app new risk-monitor desk-risk --defaults --yes
cd desk-risk && uv run desk-risk report && uv run desk-risk check`,
    sampleOutput: `Created .../qaos-tutorial/work/desk-risk with pytemplate-uv==3.8.1.
  ok  uv sync  (0.8 s)
  ok  uv run ruff check .  (0.4 s)
  ok  uv run ruff format --check .  (0.1 s)
  ok  uv run mypy desk_risk tests  (2.9 s)
  ok  uv run pytest  (2.2 s)`,
    whatThisShows: 'A working Python project the firm owns, with known-answer tests that fail if someone later breaks a risk metric.',
  },
  {
    id: 4,
    title: 'Configure & Customize (4 Levels)',
    time: '15 min',
    audience: 'Analyst, Engineer',
    goal: 'Adjust risk limits, conventions, and firm-specific sections in config.toml and firm/ without touching core formulas.',
    command: 'uv run desk-risk check   # known-answer tests guard every customization',
    sampleOutput: `4 levels of customization:
  1. Data, limits, and stress scenarios in config.toml
  2. Which report sections appear, in what order: sections in config.toml
  3. The firm's own rules, sections, and file formats in desk_risk/firm/
  4. Anything else, in any file, with the tests to catch mistakes`,
    whatThisShows: 'An analyst edits config.toml or uses a coding assistant; tests immediately catch any drift in Sharpe or VaR math.',
  },
  {
    id: 5,
    title: 'Serve to AI Clients (MCP)',
    time: '15 min',
    audience: 'PM, CTO',
    goal: 'Expose the generated application + Quant Research over MCP 2026-07-28 to Claude Code, Cursor, or VS Code.',
    command: `uv run python serve.py
claude mcp add --transport http desk-risk http://127.0.0.1:8765/mcp --header "Authorization: Bearer $PM"`,
    sampleOutput: `Serving 9 tools at http://127.0.0.1:8765/mcp (MCP) and /v1 (REST) to 1 key.
tools: analyze_performance, analyze_risk, analyze_signal, check_risk_limits, list_datasets, max_drawdown, risk_report, run_backtest, server_info`,
    whatThisShows: 'One MCP server serves all tools, resources, prompts, and interactive MCP App views through the same audited executor.',
  },
  {
    id: 6,
    title: 'Authentication: Who Gets In',
    time: '10 min',
    audience: 'Security Lead, CTO',
    goal: 'Enforce hashed API keys with scopes or Entra/Cognito JWKS OAuth tokens; revoke keys without restarting.',
    command: 'uv run qaos keys new --principal growth-pm --scope tools:list --scope tools:call --group growth-desk',
    sampleOutput: `refused: Send an API key as 'Authorization: Bearer <key>'.
refused: Unknown or revoked API key.
refused: This API key lacks the 'tools:call' scope.`,
    whatThisShows: 'A request without a valid key, or without the scope it needs, is refused. Keys are stored as hashes, can expire, and are revoked without a restart.',
  },
  {
    id: 7,
    title: 'Authorization & Audit Trail',
    time: '15 min',
    audience: 'Security Lead, Compliance',
    goal: 'Isolate desks via access.toml so refused datasets look missing and every attempt is logged for compliance.',
    command: `QUANT_AGENT_OS_ACCESS_FILE="$TUT/access.toml" uv run python serve.py
call "$BOB" max_drawdown '{"returns": {"dataset": "portfolio", "column": "equities"}}'`,
    sampleOutput: `error: UnknownDatasetError: No dataset 'portfolio'; the datasets are fund.
(the auditor's view of the same run)
bob called max_drawdown: error, refused: dataset.read portfolio`,
    whatThisShows: 'A refused dataset looks missing to the caller, so its existence does not leak. Compliance gets structured usage counts with no content in them.',
  },
  {
    id: 8,
    title: 'Permissions & Approvals',
    time: '10 min',
    audience: 'Security Lead, CEO',
    goal: 'See the read-only default, and the single-use human approval a consequential tool needs before it runs.',
    command: 'uv run python examples/tutorial/lab_guardrails.py',
    sampleOutput: `1. Default policy (read-only)
   status: denied
2. Permission granted, no approval yet
   status: approval_required
3. The operator approves, and the same call resumes
   status: ok
4. The approval was for that one call, so the next call asks again
   status: approval_required`,
    whatThisShows: 'A tool that declares a consequential permission does not run on the client’s word alone, and an approval covers one call with its exact arguments. Declared permissions are checked, not sandboxed: a tool is still server code you review.',
  },
  {
    id: 9,
    title: 'Cited Research Corpus',
    time: '15 min',
    audience: 'Quant Researcher',
    goal: 'Ingest internal PDFs/Markdown notes (with optional RAGFlow DeepDoc or local ONNX embeddings) and query with line citations.',
    command: 'uv run qaos ingest src/quant_platform/sample/corpus && uv run qaos search "What is related to short-term reversal?"',
    sampleOutput: `Added 6, unchanged 0, skipped 1: 9 chunks, 45 mentions, 32 relations, 0 embeddings.
 Entity               Type    Score  Connection
 Liquidity provision  signal  0.80   signal:short-term-reversal -correlates_with-> signal:liquidity-provision
reversal-and-microstructure.md (lines 17-19, § Mechanism) keyword, mention, graph`,
    whatThisShows: 'Ingestion is an operator command, not an agent tool. Every passage carries its file and its lines or page.',
  },
  {
    id: 10,
    title: 'Wrap Existing Legacy Python',
    time: '15 min',
    audience: 'CTO, Quant Dev',
    goal: 'Scan existing firm Python packages with AST (no import needed) and draft FirmApp.expose wrappers + check_app tests.',
    command: 'uv run qaos legacy scan ./kestrel_quant --write legacy.toml && uv run qaos legacy wrap legacy.toml --out kestrel_tools',
    sampleOutput: `0 expose, 18 facade, 8 service
Wrote legacy.toml. Review each entry with the developer, then run qaos legacy wrap legacy.toml --out legacy_tools
Drafted 26 tools with 212 open decisions (TODO). This is a draft: it is not expected to pass first time.`,
    whatThisShows: 'Existing VaR, pricing, and factor code becomes governed tools by wrapping, not rewriting. The draft’s tests fail until every open decision is settled.',
  },
];

export const MOCK_FUNDS = [
  {
    name: 'Kestrel Point Capital',
    profile: 'Multi-Asset Pilot Fund',
    stack: 'SQLite Warehouse · Legacy Python · RFC 7662 IdP',
    outcome: 'Round focus: install from a candidate wheel, run the firm’s own server and tests, and exercise legacy Python wrappers.',
  },
  {
    name: 'Sablecroft Credit',
    profile: 'CLO Manager · Azure',
    stack: 'Azure Container Apps · SQL Server · Entra JWKS',
    outcome: 'Round focus: deploy readiness checks, JSON logs, and file-based secrets in an Azure container environment.',
  },
  {
    name: 'Larchmere Equity',
    profile: 'Long-Only Equity · AWS',
    stack: 'AWS ECS Fargate · Snowflake · Admin Excel Recon',
    outcome: 'Round focus: reconcile returns against an administrator workbook, including units, title rows, and reported breaks.',
  },
  {
    name: 'Corvane Allocators',
    profile: 'Alternatives Allocator · Azure',
    stack: 'Azure · Databricks · Multi-Series Analytics',
    outcome: 'Round focus: check risk analysis conventions and the performance view in a client that supports MCP Apps.',
  },
  {
    name: 'Wrenfield Partners',
    profile: 'Credit Hedge Fund · AWS',
    stack: 'AWS · PostgreSQL + DuckDB · Cognito JWKS',
    outcome: 'Round focus: exercise SQL dataset diagnostics, JSON logs, and file-based secrets in an AWS deployment.',
  },
];

export const COMPETITIVE_MATRIX = [
  {
    alternative: 'DIY MCP Server (FastMCP / SDK)',
    strength: 'Flexible foundation for connecting an AI client to firm-owned services.',
    gap: 'Policy, per-caller data access, approvals, audit, and quantitative acceptance tests are designed and maintained by the firm.',
    qaosEdge: 'Provides a typed tool contract, execution controls, and tested quantitative application patterns.',
  },
  {
    alternative: 'Generic MCP Gateways (Kong / MintMCP)',
    strength: 'Central controls for identity, access, and traffic across connected services.',
    gap: 'Quantitative logic, research retrieval, and administrator reconciliation remain in application services.',
    qaosEdge: 'Can sit behind a gateway while providing the firm’s quantitative tools and application scaffolds.',
  },
  {
    alternative: 'Free Libraries (QuantStats / pyfolio / alphalens)',
    strength: 'Useful building blocks for metrics, tear sheets, and factor analysis.',
    gap: 'Conventions, acceptance tests, data access, and production integration are project-specific.',
    qaosEdge: 'Quant Toolbox documents metric conventions and tests parity across supported backends.',
  },
  {
    alternative: 'Coding Assistant Alone (Claude / Cursor)',
    strength: 'Helps developers explore ideas and write application code quickly.',
    gap: 'Generated code still needs review, quantitative validation, integration, and operational controls.',
    qaosEdge: 'Templates provide tested starting points with stated conventions and known-answer checks.',
  },
];

export const PERSONAS = [
  {
    id: 'cto',
    role: 'CTO / Head of Tech',
    concern: 'Architecture, lock-in, maintainability, and integrating the Python the firm already has.',
    value: 'Clean layered Python (`uv`), 3-line `FirmApp.expose`, `qaos legacy scan`, Docker/ECS/ACA ready with `/readyz` & JSON logs.',
    proof: 'From 1.0, tools, Python names, files, settings, commands, and routes follow semantic versioning, held by lock files and contract tests.',
  },
  {
    id: 'quant',
    role: 'Head of Quant Research',
    concern: 'Numerical correctness, preventing look-ahead bias, and reliable citation without hallucinations.',
    value: 'Deterministic `Quant Toolbox` (`1e-12` parity), lagged signal/backtest conventions, explicit abstention on zero hits.',
    proof: 'Measured on 21 arXiv papers (53 gold questions): 19/19 topic recall, 28/28 off-topic abstention.',
  },
  {
    id: 'coo',
    role: 'COO / Investor Relations',
    concern: 'Numbers matching the fund administrator before investor letters or board decks go out.',
    value: 'A generated `performance-report` turns returns CSV/Excel into horizon tables and a bps reconciliation against the administrator.',
    proof: 'Each reconciliation writes a dated `reconcile.json`: the reference file’s SHA-256, the tolerance, and every break.',
  },
  {
    id: 'pm',
    role: 'Portfolio Manager',
    concern: 'Getting immediate answers on book risk and research notes inside Claude or Cursor.',
    value: 'Ask in plain language and, in clients that show MCP Apps, see the performance result as a page in the chat, without pasting CSVs.',
    proof: 'Datasets stay by reference; `research_report` separates computed facts from retrieved commentary.',
  },
  {
    id: 'security',
    role: 'Security & Compliance Lead',
    concern: 'Sensitive positions/alpha leaving the firm, unauthorized access, and auditability.',
    value: 'Self-hosted with no service of ours behind it, read-only by default, Entra/Cognito JWKS sign-in, and `qaos runs report` for audit.',
    proof: 'Three published security reviews, the third for 1.0 (an AI agent’s review, not a penetration test); refused datasets look missing to callers.',
  },
];
