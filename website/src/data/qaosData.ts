export type PersonaId = 'growth-pm' | 'value-analyst' | 'auditor';

export interface DemoScenario {
  id: string;
  label: string;
  badge: string;
  persona: PersonaId;
  prompt: string;
  tool: string;
  arguments: Record<string, unknown>;
  expectedStatus: 'ok' | 'denied' | 'abstained';
  summary: string;
  fallbackResponse: {
    duration_ms: number;
    is_error: boolean;
    result: Record<string, unknown>;
  };
}

export const DEMO_SCENARIOS: DemoScenario[] = [
  {
    id: 'growth-var',
    label: 'Firm VaR by Convention',
    badge: 'Firm Tool · Computed',
    persona: 'growth-pm',
    prompt: 'What is the growth book 95% one-month VaR by our firm convention?',
    tool: 'book_var',
    arguments: { book: 'growth', confidence: 0.95 },
    expectedStatus: 'ok',
    summary:
      'Runs the firm’s own book_var Python tool by dataset reference. Raw asset returns never enter the LLM.',
    fallbackResponse: {
      duration_ms: 14.2,
      is_error: false,
      result: {
        book: 'growth',
        var: 0.0772,
        weights: { ALDER: 0.35, BIRCH: 0.3, CEDAR: 0.2, DOGWOOD: 0.15 },
        convention: 'Historical, nearest rank, one period, at current weights, no scaling.',
        periods: 36,
        data_versions: {
          'dataset:growth-weights': 'sha256:8f4e2b9a1c30d411',
          'dataset:growth-assets': 'sha256:d3678f776ae52953',
        },
        evidence: [
          {
            kind: 'computed',
            statement: 'The 95% historical VaR of the growth book is 7.72% of capital over one period.',
            sources: [{ source_id: 'growth-assets', location: '36 periods' }],
          },
        ],
      },
    },
  },
  {
    id: 'growth-risk',
    label: 'Factor Risk Decomposition',
    badge: 'Quant Toolbox · Reference',
    persona: 'growth-pm',
    prompt: 'Decompose the growth book’s volatility and factor exposures against our factors dataset.',
    tool: 'analyze_risk',
    arguments: {
      portfolio_id: 'growth',
      weights: { ALDER: 0.35, BIRCH: 0.3, CEDAR: 0.2, DOGWOOD: 0.15 },
      asset_returns: { dataset: 'growth-assets' },
      factor_returns: { dataset: 'factors', columns: ['market', 'size', 'value', 'momentum'] },
    },
    expectedStatus: 'ok',
    summary:
      'Euler volatility contributions + OLS factor exposures computed deterministically in Quant Toolbox from dataset IDs.',
    fallbackResponse: {
      duration_ms: 21.8,
      is_error: false,
      result: {
        portfolio_id: 'growth',
        volatility: 0.1703,
        parametric_var: -0.0862,
        concentration: { herfindahl: 0.275, effective_positions: 3.64 },
        factors: {
          exposures: { market: 1.15, size: 0.22, value: -0.34, momentum: 0.51 },
          r_squared: 0.986,
        },
        conventions: { source: 'numpy sample covariance and least squares', periods_per_year: 12 },
        data_versions: {
          'dataset:growth-assets': 'sha256:d3678f776ae52953',
          'dataset:factors': 'sha256:5b37ee735c5b8b64',
        },
        evidence: [
          {
            kind: 'computed',
            statement: 'Annualised volatility 17.03%; momentum factor exposure +0.51.',
            sources: [{ source_id: 'growth-assets', location: '36 periods' }],
          },
        ],
      },
    },
  },
  {
    id: 'research-citation',
    label: 'Cited Research Retrieval',
    badge: 'Quant Research · Cited',
    persona: 'growth-pm',
    prompt: 'Does our internal research say anything about momentum crash risk in concentrated growth books?',
    tool: 'find_related_signals',
    arguments: { query: 'momentum crash risk in growth portfolios' },
    expectedStatus: 'ok',
    summary:
      'Retrieves exact passages with file and line citations plus extracted fact paths. Retrieved text stays marked untrusted.',
    fallbackResponse: {
      duration_ms: 9.4,
      is_error: false,
      result: {
        abstained: false,
        snapshot_id: 'snap:9c2e41a8',
        passages: [
          {
            chunk_id: 'momentum-crash-risk.md#1',
            source: { source_id: 'momentum-crash-risk.md', location: 'lines 13-18' },
            text: 'Momentum contradicts the reversal effect at the one-month horizon. Momentum crashes follow market rebounds. Concentrated growth portfolios often carry a positive momentum exposure without having chosen it.',
          },
          {
            chunk_id: 'factor-crowding.md#2',
            source: { source_id: 'factor-crowding.md', location: 'lines 9-14' },
            text: 'Crowded momentum legs exhibit acute left-tail convexity during sharp factor rotations.',
          },
        ],
        warnings: [],
      },
    },
  },
  {
    id: 'research-report',
    label: 'Deterministic Composite Report',
    badge: 'MCP Composite · No LLM',
    persona: 'growth-pm',
    prompt: 'Give me a report on momentum with the growth book performance against its benchmark.',
    tool: 'research_report',
    arguments: {
      focus: 'momentum',
      returns: { dataset: 'growth-book', column: 'book' },
      benchmark: { dataset: 'growth-book', column: 'benchmark' },
    },
    expectedStatus: 'ok',
    summary:
      'One deterministic composite tool call keeping retrieved research passages and computed Sharpe/drawdown strictly separate.',
    fallbackResponse: {
      duration_ms: 28.5,
      is_error: false,
      result: {
        focus: 'momentum',
        metrics: {
          annualized_return: 0.0412,
          annualized_volatility: 0.1703,
          sharpe_ratio: -0.05,
          max_drawdown: -0.142,
          beta: 1.14,
          alpha: -0.018,
        },
        evidence: [
          {
            kind: 'retrieved',
            statement: 'Momentum contradicts the reversal effect at the one-month horizon.',
            sources: [{ source_id: 'momentum-crash-risk.md', location: 'lines 13-15' }],
          },
          {
            kind: 'computed',
            statement: 'Sharpe ratio -0.05; maximum drawdown -14.20% over 36 months.',
            sources: [{ source_id: 'growth-book', location: 'column book' }],
          },
        ],
      },
    },
  },
  {
    id: 'access-refusal',
    label: 'Cross-Desk Access Refusal',
    badge: 'Fail-Closed Guard',
    persona: 'growth-pm',
    prompt: 'Show me the value desk book performance (growth-pm trying to read value-book).',
    tool: 'analyze_performance',
    arguments: { returns: { dataset: 'value-book', column: 'book' } },
    expectedStatus: 'denied',
    summary:
      'Growth-desk cannot see value-book. To the AI client it looks like a missing dataset; the Compliance Auditor sees the exact refusal.',
    fallbackResponse: {
      duration_ms: 4.1,
      is_error: true,
      result: {
        status: 'denied',
        error: "Unknown dataset 'value-book'.",
        audit_note: 'Recorded in runs.db as refused: dataset.read value-book for growth-pm.',
      },
    },
  },
  {
    id: 'abstention',
    label: 'Zero-Hit Abstention',
    badge: 'Abstention · No Hallucination',
    persona: 'growth-pm',
    prompt: 'What is the duration of our municipal bond holdings?',
    tool: 'find_related_signals',
    arguments: { query: 'What is the duration of our municipal bond holdings?' },
    expectedStatus: 'abstained',
    summary:
      'When internal documents contain no matching evidence, Quant Research explicitly abstains and returns zero passages.',
    fallbackResponse: {
      duration_ms: 6.7,
      is_error: false,
      result: {
        abstained: true,
        passages: [],
        warnings: [
          'No passages matched the query in the corpus; abstaining rather than guessing.',
        ],
      },
    },
  },
];

export const PERFORMANCE_REPORT_SAMPLE = {
  project: 'kestrel-perf-report',
  template: 'quant-apps/performance-report',
  periodsPerYear: 12,
  frequencySource: 'auto-inferred from monthly dates (median spacing 30.4 days)',
  asOfDate: '2026-10-31',
  horizons: [
    { book: 'Global Multi-Strategy (Net)', mtd: '+1.42%', qtd: '+1.42%', ytd: '+11.84%', oneYr: '+14.21%', threeYr: '+10.65%', itd: '+12.08%', sharpe: '1.38', maxDd: '-4.92%' },
    { book: 'Growth Equities Sleeve', mtd: '+2.18%', qtd: '+2.18%', ytd: '+15.40%', oneYr: '+18.92%', threeYr: '+13.10%', itd: '+14.45%', sharpe: '1.19', maxDd: '-8.40%' },
    { book: 'Credit & Carry Sleeve', mtd: '+0.64%', qtd: '+0.64%', ytd: '+7.92%', oneYr: '+9.45%', threeYr: '+8.12%', itd: '+8.87%', sharpe: '1.74', maxDd: '-2.15%' },
  ],
  reconciliation: {
    referenceFile: 'admin_nav_statement_2026_10.xlsx (sheet="Monthly Net", header_row=6, unit="percent")',
    sha256: 'e3b0c44298fc1c149afbf4c8996fb924',
    toleranceBps: 1.0,
    comparisons: 36,
    breaks: [
      { book: 'Global Multi-Strategy (Net)', month: '2026-08', ours: '+0.842%', reference: '+0.825%', diffBps: '+1.7 bps', note: 'Accrued audit fee adjustment in admin restatement' },
      { book: 'Growth Equities Sleeve', month: '2026-09', ours: '-1.210%', reference: '-1.210%', diffBps: '0.0 bps', note: 'Reconciled within tolerance' },
      { book: 'Credit & Carry Sleeve', month: '2026-10', ours: '+0.640%', reference: '+0.638%', diffBps: '+0.2 bps', note: 'Reconciled within tolerance' },
    ],
  },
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
    sampleOutput: `Created .../kestrel-perf-report with pytemplate-uv==3.7.2.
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
    goal: 'Generate a standalone, tested risk-monitor project owned 100% by the firm from one AppSpec.',
    command: `uv run qaos app new risk-monitor desk-risk --defaults --yes
cd desk-risk && uv run desk-risk report && uv run desk-risk check`,
    sampleOutput: `Created .../qaos-tutorial/work/desk-risk with pytemplate-uv==3.7.2.
  ok  uv sync  (0.8 s)
  ok  uv run ruff check .  (0.4 s)
  ok  uv run ruff format --check .  (0.1 s)
  ok  uv run mypy desk_risk tests  (2.9 s)
  ok  uv run pytest  (2.2 s)`,
    whatThisShows: 'You get a working, MIT-owned Python project in seconds—with known-answer tests that fail if someone later breaks a risk metric.',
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
    whatThisShows: 'Zero unauthenticated network calls succeed. Keys are stored as hashes and support expiration and instant revocation.',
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
    whatThisShows: 'Refused datasets do not leak existence to the model. Compliance gets structured usage counts with zero sensitive content.',
  },
  {
    id: 8,
    title: 'Permissions & Approvals',
    time: '10 min',
    audience: 'Security Lead, CEO',
    goal: 'Guarantee the server stays read-only by default and requires single-use human approval for consequential actions.',
    command: 'uv run python examples/tutorial/lab_guardrails.py',
    sampleOutput: `1. Default policy (read-only)
   status: denied
2. Permission granted, no approval yet
   status: approval_required
3. The operator approves, and the same call resumes
   status: ok
4. The approval was for that one call, so the next call asks again
   status: approval_required`,
    whatThisShows: 'An AI client can never trigger side effects or external network calls on its own—nor reuse an approval for altered arguments.',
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
    whatThisShows: 'Ingestion is operator-only (agents stay read-only). Every claim links to exact file/page/line coordinates.',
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
    whatThisShows: 'Your existing VaR, pricing, and factor libraries become governed MCP tools in minutes instead of rewrites.',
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
    concern: 'Architecture, zero vendor lock-in, maintainability, and fast integration of existing Python.',
    value: 'Clean layered Python (`uv`), 3-line `FirmApp.expose`, `qaos legacy scan`, Docker/ECS/ACA ready with `/readyz` & JSON logs.',
    proof: 'The 1.0 release plan makes a documented stability promise and change process an exit criterion.',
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
    proof: 'Dated `reconcile.json` audit folder tracks every restatement and break down to 0.1 bps.',
  },
  {
    id: 'pm',
    role: 'Portfolio Manager',
    concern: 'Getting immediate answers on book risk and research notes inside Claude or Cursor.',
    value: 'Ask natural questions, inspect interactive `ui://` MCP App charts/tables right in chat, never paste CSVs.',
    proof: 'Datasets stay by reference; `research_report` separates computed facts from retrieved commentary.',
  },
  {
    id: 'security',
    role: 'Security & Compliance Lead',
    concern: 'Sensitive positions/alpha leaving the firm, unauthorized access, and auditability.',
    value: '100% customer-hosted (zero vendor telemetry/access), read-only default, Entra/Cognito JWKS, `qaos runs report`.',
    proof: 'A third security review is planned for the 1.0 release; refused datasets are presented as missing to callers.',
  },
];

export const COMMERCIAL_LADDER = [
  {
    step: '00 · Evaluate',
    name: 'Public Source & Local Demo',
    price: '$0',
    cadence: 'BSL 1.1 + MIT Templates',
    scope: 'Full source inspection, MIT Quant Toolbox & App Factory templates, and the local Portfolio Intelligence sandbox.',
    deliverable: 'Generate a performance report from synthetic or local returns in your own environment.',
    highlight: false,
  },
  {
    step: '01 · Diagnose',
    name: 'Paid Assessment',
    price: '$5,000',
    cadence: 'Fixed Scope · 15h Cap',
    scope: 'Inventory existing Python tools, review security/VPC fit, define numerical & retrieval acceptance cases.',
    deliverable: 'Signed Pilot Statement of Work with pre-priced subscription option.',
    highlight: false,
  },
  {
    step: '02 · Prove',
    name: 'Portfolio Intelligence Pilot',
    price: '$25,000',
    cadence: '8–10 Weeks · 50/50 Milestone',
    scope: '1 customer-hosted deployment, 1 AI client (Claude/Cursor), 1 generated app (returns-to-report) + 2–3 firm tools, access rules & acceptance report.',
    deliverable: '90-day pilot license + objective `qaos eval` acceptance report + time-saved baseline.',
    highlight: true,
  },
  {
    step: '03 · Scale',
    name: 'Annual Production License',
    price: '$48,000',
    cadence: 'Per Firm / Year',
    scope: 'Full platform production license, all releases & template upgrade assistance, 6 support hrs/mo (next-business-day SLA).',
    deliverable: 'Includes Continuity Clause: perpetual internal right to run your last paid version.',
    highlight: false,
  },
];
