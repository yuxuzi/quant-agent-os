import { Fragment, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import {
  ArrowRight,
  BarChart2,
  BookOpen,
  Check,
  ClipboardCheck,
  Database,
  FileSearch,
  FlaskConical,
  GitFork,
  Github,
  Hammer,
  KeyRound,
  LayoutTemplate,
  Lock,
  MessagesSquare,
  Package,
  Play,
  Plug,
  ScrollText,
  Server,
  ShieldCheck,
  Terminal,
  TrendingUp,
  Users,
  Wrench,
} from 'lucide-react';
import {
  BUILD_PATHS,
  COMPETITIVE_MATRIX,
  CUSTOMIZATION_LEVELS,
  DEMO_SCENARIOS,
  FALLBACK_TOOLS,
  MOCK_FUNDS,
  PERFORMANCE_REPORT_SAMPLE,
  PERSONAS,
  SERVE_STEPS,
  TEMPLATE_SOURCES,
  TUTORIAL_LABS,
} from './data/qaosData';
import type { BuildPathId, DemoScenario, PersonaId } from './data/qaosData';

interface CallResult {
  duration_ms: number;
  is_error: boolean;
  result: Record<string, unknown>;
  source: 'live' | 'recorded';
}

// The demo bridge exists only beside the dev server (website/start_local.sh). The published site shows
// the recorded responses, and says so.
const LIVE_DEMO = import.meta.env.DEV;

const REPO = 'https://github.com/yuxuzi/quant-agent-os';
const PYTEMPLATE_REPO = 'https://github.com/yuxuzi/pytemplate-uv';

const NAV = [
  ['how', 'How it works'],
  ['demo', 'Demo'],
  ['adopt', 'Build & serve'],
  ['tools', 'Tools'],
  ['tutorial', 'Tutorial'],
  ['proof', 'Validation'],
] as const;

const PERSONA_LABEL: Record<PersonaId, string> = {
  'growth-pm': 'Growth desk PM',
  'value-analyst': 'Value desk analyst',
  auditor: 'Compliance auditor',
};

const STATUS_STYLE = {
  ok: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  denied: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  abstained: 'border-sky-500/40 bg-sky-500/10 text-sky-300',
} as const;

const PERSONA_ICON = {
  cto: Terminal,
  quant: BarChart2,
  coo: ClipboardCheck,
  pm: TrendingUp,
  security: ShieldCheck,
} as const;

const FACTS = [
  { value: '100%', label: 'Customer-hosted', note: 'Your servers, your data; no vendor access' },
  { value: 'Read-only', label: 'By default', note: 'Consequential calls need single-use approval' },
  { value: '1e-12', label: 'Metric parity', note: 'empyrical and numpy backends held equal' },
  { value: '28 / 28', label: 'Off-topic abstentions', note: 'Measured on 21 real arXiv papers' },
];

/** Render `code spans` written with backticks in the data file. */
function Rich({ text }: { text: string }) {
  return (
    <>
      {text.split('`').map((part, i) =>
        i % 2 === 1 ? (
          <code key={i} className="rounded bg-white/[0.06] px-1 py-px text-[0.92em] text-emerald-200">
            {part}
          </code>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  );
}

/** A terminal window: a title bar, the command, and optionally what it prints. */
function TerminalBlock({
  label = 'Run',
  command,
  output,
  prompt = true,
}: {
  label?: string;
  command: string;
  output?: string;
  prompt?: boolean;
}) {
  return (
    <div className="overflow-hidden rounded-xl border border-white/10 bg-black/40">
      <div className="flex items-center gap-2 border-b border-white/10 px-4 py-2 text-xs text-slate-500">
        <Terminal size={13} /> {label}
      </div>
      <pre className="overflow-x-auto p-4 text-xs leading-relaxed text-emerald-200">
        {prompt && <span className="select-none text-slate-600">$ </span>}
        {command}
      </pre>
      {output && (
        <pre className="whitespace-pre-wrap break-words border-t border-white/10 p-4 text-xs leading-relaxed text-slate-400">
          {output}
        </pre>
      )}
    </div>
  );
}

function Logo({ className = '' }: { className?: string }) {
  return <img src="/logo-mark.svg" alt="" className={className} />;
}

function Section({
  id,
  index,
  eyebrow,
  title,
  lead,
  shaded = false,
  children,
}: {
  id: string;
  index: string;
  eyebrow: string;
  title: string;
  lead: string;
  shaded?: boolean;
  children: ReactNode;
}) {
  return (
    <section id={id} className={`scroll-mt-20 ${shaded ? 'border-y border-white/[0.06] bg-white/[0.02]' : ''}`}>
      <div className="mx-auto max-w-6xl px-6 py-24">
        <p className="font-mono text-xs uppercase tracking-[0.2em] text-emerald-400">
          {index} · {eyebrow}
        </p>
        <h2 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">{title}</h2>
        <p className="mt-4 max-w-3xl text-base leading-relaxed text-slate-400">{lead}</p>
        <div className="mt-12">{children}</div>
      </div>
    </section>
  );
}

function Pill({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs ${
        className || 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
      }`}
    >
      {children}
    </span>
  );
}

function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <div className={`rounded-2xl border border-white/10 bg-[#0B1016]/80 p-6 ${className}`}>{children}</div>
  );
}

function Header() {
  const [activeId, setActiveId] = useState('');

  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting);
        if (visible.length > 0) {
          const topmost = visible.reduce((a, b) =>
            a.boundingClientRect.top < b.boundingClientRect.top ? a : b,
          );
          setActiveId(topmost.target.id);
        }
      },
      { rootMargin: '-10% 0px -80% 0px', threshold: 0 },
    );
    NAV.forEach(([id]) => {
      const el = document.getElementById(id);
      if (el) observer.observe(el);
    });
    return () => observer.disconnect();
  }, []);

  return (
    <header className="sticky top-0 z-20 border-b border-white/[0.08] bg-[#080B10]/90 backdrop-blur-xl">
      <nav className="mx-auto flex h-18 max-w-6xl items-center justify-between gap-6 px-6">
        <a href="#top" className="flex items-center gap-3">
          <Logo className="h-11 w-auto drop-shadow-[0_0_12px_rgba(59,130,246,0.35)]" />
          <span className="leading-tight">
            <span className="block text-lg font-semibold tracking-tight">
              Quant-Agent-<span className="text-emerald-400">OS</span>
            </span>
            <span className="block text-[10px] font-medium uppercase tracking-[0.22em] text-slate-500">
              Quantitative Intelligence Platform
            </span>
          </span>
        </a>
        <ul className="hidden items-center gap-6 text-sm xl:flex">
          {NAV.map(([id, label]) => (
            <li key={id} className="relative py-1">
              <a
                href={`#${id}`}
                className={`whitespace-nowrap transition ${activeId === id ? 'text-white' : 'text-slate-400 hover:text-white'}`}
              >
                {label}
              </a>
              <span
                className={`absolute bottom-0 left-0 h-px w-full bg-emerald-400/70 transition-opacity duration-200 ${activeId === id ? 'opacity-100' : 'opacity-0'}`}
              />
            </li>
          ))}
        </ul>
        <div className="flex shrink-0 items-center gap-3">
        <a
          href={REPO}
          aria-label="Quant-Agent-OS on GitHub"
          title="GitHub"
          className="inline-flex items-center rounded-lg border border-white/10 p-2.5 text-slate-300 transition hover:border-white/25 hover:text-white"
        >
          <Github size={16} />
        </a>
        <a
          href="#demo"
          className="hidden items-center gap-2 whitespace-nowrap rounded-lg border border-emerald-400/30 bg-emerald-400/10 px-4 py-2 text-sm font-semibold text-emerald-200 transition hover:border-emerald-300/60 hover:bg-emerald-400/15 sm:inline-flex"
        >
          <Play size={14} /> Run the demo
        </a>
        </div>
      </nav>
      <nav aria-label="Page sections" className="overflow-x-auto border-t border-white/[0.05] px-6 py-2 xl:hidden">
        <ul className="mx-auto flex min-w-max max-w-6xl items-center gap-6 text-xs">
          {NAV.map(([id, label]) => (
            <li key={id} className="relative py-1">
              <a
                href={`#${id}`}
                className={`whitespace-nowrap transition ${activeId === id ? 'text-white' : 'text-slate-400 hover:text-white'}`}
              >
                {label}
              </a>
              <span
                className={`absolute bottom-0 left-0 h-px w-full bg-emerald-400/70 transition-opacity duration-200 ${activeId === id ? 'opacity-100' : 'opacity-0'}`}
              />
            </li>
          ))}
        </ul>
      </nav>
    </header>
  );
}

function Hero() {
  return (
    <div id="top" className="relative isolate overflow-hidden">
      <div className="pointer-events-none absolute inset-x-0 top-0 -z-10 h-[42rem] bg-[radial-gradient(ellipse_at_72%_18%,rgba(16,185,129,0.13),transparent_38%),linear-gradient(to_bottom,rgba(255,255,255,0.025),transparent_72%)]" />
      <div className="pointer-events-none absolute inset-0 -z-10 bg-grid-pattern opacity-30" />
      <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-6 pt-20 pb-14 lg:grid-cols-[1.2fr_0.8fr] lg:pt-28">
        <div>
          <p className="flex items-center gap-2 font-mono text-xs uppercase tracking-[0.2em] text-emerald-300">
            <span className="h-px w-7 bg-emerald-400/70" /> Quantitative intelligence infrastructure
          </p>
          <h1 className="mt-6 max-w-3xl text-4xl font-semibold leading-[1.08] tracking-tight sm:text-5xl lg:text-[3.55rem]">
            Bring governed quantitative tools to the AI clients your firm already uses.
          </h1>
          <p className="mt-6 max-w-2xl text-lg leading-relaxed text-slate-300/80">
            Quant-Agent-OS connects Claude, Cursor, and other clients to your firm’s Python, datasets, and research.
            Start from tested templates you can make your own, or wrap the code you already have. Your team owns the
            applications and runs the server inside its own environment.
          </p>
          <div className="mt-9 flex flex-wrap gap-3">
            <a
              href="#demo"
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-400 px-5 py-3 text-sm font-semibold text-slate-950 shadow-[0_8px_30px_rgba(16,185,129,0.16)] transition hover:bg-emerald-300"
            >
              <Play size={16} /> Try the demo
            </a>
            <a
              href="#tutorial"
              className="inline-flex items-center gap-2 rounded-lg border border-white/15 bg-white/[0.025] px-5 py-3 text-sm text-slate-200 transition hover:border-white/30 hover:bg-white/[0.06]"
            >
              <Wrench size={16} /> Follow the tutorial
            </a>
          </div>
        </div>
        <div className="relative mx-auto w-full max-w-md">
          <div className="absolute inset-8 rounded-full bg-emerald-400/10 blur-3xl" />
          <div className="relative overflow-hidden rounded-3xl border border-white/10 bg-[#0B1016]/90 p-7 shadow-2xl shadow-black/30">
            <div className="flex items-center justify-between border-b border-white/10 pb-5">
              <div className="flex items-center gap-3"><Logo className="h-10 w-auto" /><span className="text-sm font-semibold">Firm platform</span></div>
              <span className="inline-flex items-center gap-2 rounded-full border border-emerald-400/20 bg-emerald-400/[0.08] px-2.5 py-1 font-mono text-[10px] text-emerald-200"><span className="h-1.5 w-1.5 rounded-full bg-emerald-400" /> PRIVATE ENVIRONMENT</span>
            </div>
            <div className="mt-6 space-y-3">
              {[
                ['01', 'AI client', 'MCP · REST · Python SDK'],
                ['02', 'Policy & execution', 'Caller access · approvals · audit'],
                ['03', 'Firm tools', 'Generated apps · legacy Python · datasets · research'],
              ].map(([n, title, detail]) => (
                <div key={n} className="flex items-center gap-4 rounded-xl border border-white/[0.07] bg-white/[0.025] px-4 py-3">
                  <span className="font-mono text-xs text-emerald-400">{n}</span>
                  <span className="min-w-0"><span className="block text-sm font-medium">{title}</span><span className="mt-0.5 block text-xs text-slate-500">{detail}</span></span>
                </div>
              ))}
            </div>
            <p className="mt-5 border-t border-white/10 pt-4 text-xs leading-relaxed text-slate-500">The client chooses the tools. The firm’s server applies its configured policy and records the call.</p>
          </div>
        </div>
      </div>
      <div className="relative mx-auto max-w-6xl px-6 pb-20">
        <dl className="grid gap-px overflow-hidden rounded-2xl border border-white/10 bg-white/10 shadow-xl shadow-black/10 sm:grid-cols-2 lg:grid-cols-4">
          {FACTS.map((f) => (
            <div key={f.label} className="bg-[#0A0E14] p-6">
              <dt className="text-xs uppercase tracking-[0.16em] text-slate-500">{f.label}</dt>
              <dd className="mt-2 text-3xl font-semibold tracking-tight text-white">{f.value}</dd>
              <dd className="mt-1 text-sm text-slate-400">{f.note}</dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}

function HowItWorks() {
  const steps = [
    {
      icon: Hammer,
      step: 'Build',
      title: 'Your tools, your way',
      body: 'Plain Python your firm owns, started from whatever fits: a tested template, your own, or the code you already run.',
      items: ['Generate an app per stage', 'Start from the research baseline', 'Fork or write your own template', 'Wrap legacy Python as tools'],
      href: '#build',
      cta: 'Four ways to build',
    },
    {
      icon: Server,
      step: 'Serve',
      title: 'On your own server',
      body: 'Runs on your infrastructure. Every call passes the same executor, whatever the client.',
      items: ['Declared permissions, checked', 'Per-caller access, fails closed', 'Single-use approvals', 'Audit trail of every run'],
      href: '#serve',
      cta: 'How serving works',
      highlight: true,
    },
    {
      icon: MessagesSquare,
      step: 'Ask',
      title: 'From your AI client',
      body: 'Claude, Cursor, or VS Code asks and picks the tools. The platform has no planner and calls no model.',
      items: ['MCP, REST, and Python SDK', 'Numbers stay by dataset reference', 'Skills as guidance only'],
      href: '#demo',
      cta: 'Try the demo',
    },
  ];
  return (
    <div className="grid items-stretch gap-4 lg:grid-cols-[1fr_auto_1fr_auto_1fr]">
      {steps.map((s, i) => (
        <Fragment key={s.title}>
          {i > 0 && (
            <div className="hidden items-center justify-center text-emerald-500/60 lg:flex">
              <ArrowRight size={22} />
            </div>
          )}
          <Card className={`flex flex-col ${s.highlight ? 'border-emerald-500/40 bg-emerald-500/[0.06]' : ''}`}>
            <div className="flex items-center justify-between">
              <s.icon size={22} className="text-emerald-400" />
              <span className="font-mono text-xs uppercase tracking-[0.18em] text-slate-500">
                {String(i + 1).padStart(2, '0')} · {s.step}
              </span>
            </div>
            <h3 className="mt-4 text-lg font-medium">{s.title}</h3>
            <p className="mt-2 text-sm leading-relaxed text-slate-400">{s.body}</p>
            <ul className="mt-4 space-y-1.5 text-sm text-slate-300">
              {s.items.map((it) => (
                <li key={it} className="flex gap-2">
                  <Check size={15} className="mt-0.5 shrink-0 text-emerald-400" /> {it}
                </li>
              ))}
            </ul>
            <a
              href={s.href}
              className="mt-auto inline-flex items-center gap-1.5 pt-5 text-sm font-medium text-emerald-300 transition hover:text-emerald-200"
            >
              {s.cta} <ArrowRight size={14} />
            </a>
          </Card>
        </Fragment>
      ))}
    </div>
  );
}

function Demo() {
  const [active, setActive] = useState<DemoScenario>(DEMO_SCENARIOS[0]);
  const [out, setOut] = useState<CallResult | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(scenario: DemoScenario) {
    if (!LIVE_DEMO) {
      setOut({ ...scenario.fallbackResponse, source: 'recorded' });
      return;
    }
    setBusy(true);
    try {
      const res = await fetch('/demo-api/call', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          persona: scenario.persona,
          tool: scenario.tool,
          arguments: scenario.arguments,
        }),
      });
      if (!res.ok) throw new Error(`bridge returned ${res.status}`);
      const body = (await res.json()) as Omit<CallResult, 'source'>;
      setOut({ ...body, source: 'live' });
    } catch {
      setOut({ ...scenario.fallbackResponse, source: 'recorded' });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
      <ul className="space-y-2">
        {DEMO_SCENARIOS.map((s, i) => (
          <li key={s.id}>
            <button
              onClick={() => {
                setActive(s);
                setOut(null);
              }}
              className={`group flex w-full gap-3 rounded-xl border px-4 py-3 text-left transition ${
                s.id === active.id
                  ? 'border-emerald-500/50 bg-emerald-500/[0.08]'
                  : 'border-white/10 hover:border-white/25 hover:bg-white/[0.03]'
              }`}
            >
              <span className="font-mono text-xs text-slate-500">{String(i + 1).padStart(2, '0')}</span>
              <span>
                <span className="block text-sm font-medium">{s.label}</span>
                <span className="mt-0.5 block text-xs text-slate-500">{s.badge}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      <Card className="min-w-0">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Pill className="border-white/15 bg-white/5 text-slate-300">{PERSONA_LABEL[active.persona]}</Pill>
          <Pill className={STATUS_STYLE[active.expectedStatus]}>expected: {active.expectedStatus}</Pill>
        </div>
        <blockquote className="mt-4 border-l-2 border-emerald-500/50 pl-4 text-xl leading-snug text-slate-100">
          {active.prompt}
        </blockquote>
        <p className="mt-3 text-sm leading-relaxed text-slate-400">{active.summary}</p>
        <div className="mt-5 overflow-hidden rounded-xl border border-white/10 bg-black/40">
          <div className="flex items-center justify-between border-b border-white/10 px-4 py-2 text-xs text-slate-500">
            <span className="font-mono">tools/call</span>
            <span className="font-mono text-emerald-300">{active.tool}</span>
          </div>
          <pre className="overflow-x-auto p-4 text-xs leading-relaxed text-slate-300">
            {JSON.stringify(active.arguments, null, 2)}
          </pre>
        </div>
        <button
          onClick={() => void run(active)}
          disabled={busy}
          className="mt-5 inline-flex items-center gap-2 rounded-lg bg-emerald-500 px-4 py-2.5 text-sm font-semibold text-black transition hover:bg-emerald-400 disabled:opacity-50"
        >
          <Play size={15} /> {busy ? 'Calling…' : 'Call tool'}
        </button>
        {out && (
          <div className="mt-6 overflow-hidden rounded-xl border border-white/10 bg-black/40">
            <div className="flex flex-wrap items-center gap-3 border-b border-white/10 px-4 py-2 text-xs text-slate-400">
              <Pill
                className={
                  out.source === 'live'
                    ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                    : 'border-white/15 bg-white/5 text-slate-300'
                }
              >
                {out.source === 'live' ? '● live MCP call' : 'recorded response'}
              </Pill>
              <span className="tabular-nums">{out.duration_ms} ms</span>
              <span className={out.is_error ? 'text-amber-300' : 'text-emerald-300'}>
                {out.is_error ? 'refused' : 'ok'}
              </span>
            </div>
            <pre className="max-h-96 overflow-auto p-4 text-xs leading-relaxed text-slate-300">
              {JSON.stringify(out.result, null, 2)}
            </pre>
          </div>
        )}
      </Card>
    </div>
  );
}

function PerformanceReportSample() {
  const d = PERFORMANCE_REPORT_SAMPLE;
  const th = 'px-4 py-3 text-right font-medium text-slate-400 first:text-left';
  const td = 'px-4 py-3 text-right tabular-nums';
  const tone = (v: string) => (v.startsWith('-') ? 'text-rose-300' : v.startsWith('+') ? 'text-emerald-300' : '');
  return (
    <div className="space-y-8">
      <div className="flex flex-wrap gap-2 text-xs">
        <Pill className="border-white/15 bg-white/5 text-slate-300">Sample output · fictional fund</Pill>
        <Pill className="border-white/15 bg-white/5 font-mono text-slate-300">{d.template}</Pill>
        <Pill className="border-white/15 bg-white/5 text-slate-300">as of {d.asOfDate}</Pill>
        <Pill className="border-white/15 bg-white/5 text-slate-300">
          {d.periodsPerYear} periods a year, {d.frequencySource}
        </Pill>
      </div>
      <div className="overflow-x-auto rounded-2xl border border-white/10 bg-[#0B1016]/80">
        <table className="w-full min-w-[760px] text-sm">
          <thead className="border-b border-white/10 bg-white/[0.03]">
            <tr>
              {['Book', 'MTD', 'QTD', 'YTD', '1Y', '3Y', 'ITD', 'Sharpe', 'Max DD'].map((h) => (
                <th key={h} className={th}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {d.horizons.map((r) => (
              <tr key={r.book} className="border-t border-white/5">
                <td className="px-4 py-3 font-medium">{r.book}</td>
                {[r.mtd, r.qtd, r.ytd, r.oneYr, r.threeYr, r.itd].map((v, i) => (
                  <td key={i} className={`${td} ${tone(v)}`}>
                    {v}
                  </td>
                ))}
                <td className={td}>{r.sharpe}</td>
                <td className={`${td} text-rose-300`}>{r.maxDd}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div>
        <div className="flex items-center gap-2">
          <ClipboardCheck size={18} className="text-emerald-400" />
          <h4 className="font-medium">Reconciled against the administrator</h4>
        </div>
        <p className="mt-2 text-sm text-slate-400">
          {d.reconciliation.comparisons} comparisons at a tolerance of {d.reconciliation.toleranceBps} bp against{' '}
          <code className="text-slate-300">{d.reconciliation.referenceFile}</code>
        </p>
        <div className="mt-4 overflow-x-auto rounded-2xl border border-white/10 bg-[#0B1016]/80">
          <table className="w-full min-w-[760px] text-sm">
            <thead className="border-b border-white/10 bg-white/[0.03]">
              <tr>
                {['Book', 'Month', 'Ours', 'Administrator', 'Difference', 'Note'].map((h) => (
                  <th key={h} className="px-4 py-3 text-left font-medium text-slate-400">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {d.reconciliation.breaks.map((b) => {
                const isBreak = Math.abs(parseFloat(b.diffBps)) > d.reconciliation.toleranceBps;
                return (
                  <tr key={b.book} className="border-t border-white/5">
                    <td className="px-4 py-3 font-medium">{b.book}</td>
                    <td className="px-4 py-3 tabular-nums">{b.month}</td>
                    <td className="px-4 py-3 tabular-nums">{b.ours}</td>
                    <td className="px-4 py-3 tabular-nums">{b.reference}</td>
                    <td className="px-4 py-3">
                      <Pill
                        className={
                          isBreak
                            ? 'border-amber-500/40 bg-amber-500/10 tabular-nums text-amber-300'
                            : 'border-emerald-500/30 bg-emerald-500/10 tabular-nums text-emerald-300'
                        }
                      >
                        {isBreak ? 'break ' : ''}
                        {b.diffBps}
                      </Pill>
                    </td>
                    <td className="px-4 py-3 text-slate-400">{b.note}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

type AdoptTab = 'build' | 'serve';

const BUILD_ICON: Record<BuildPathId, typeof Wrench> = {
  generate: Package,
  baseline: FlaskConical,
  custom: GitFork,
  legacy: Wrench,
};

const SERVE_ICON = [Server, KeyRound, Users, Plug, ScrollText] as const;

const STAGE_APPS = ['alpha-research', 'strategy-backtest', 'performance-report', 'risk-monitor'];

function Build() {
  const [open, setOpen] = useState<BuildPathId>(BUILD_PATHS[0].id);
  const path = BUILD_PATHS.find((p) => p.id === open) ?? BUILD_PATHS[0];
  return (
    <div className="space-y-10">
      <div>
        <div className="flex items-center gap-2">
          <LayoutTemplate size={18} className="text-emerald-400" />
          <h3 className="text-lg font-medium">Templates that bend to the fund</h3>
        </div>
        <ol className="mt-5 grid gap-3 md:grid-cols-[1fr_auto_1fr_auto_1fr]">
          {TEMPLATE_SOURCES.map((t, i) => (
            <Fragment key={t.step}>
              {i > 0 && (
                <li aria-hidden className="hidden items-center justify-center text-emerald-500/50 md:flex">
                  <ArrowRight size={18} />
                </li>
              )}
              <li className="rounded-xl border border-white/10 bg-[#0B1016]/80 p-5">
                <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-emerald-400">{t.step}</p>
                <p className="mt-2 font-medium">{t.title}</p>
                <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{t.body}</p>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {t.names.map((n) => (
                    <Pill key={n} className="border-white/15 bg-white/5 font-mono text-slate-300">
                      {n}
                    </Pill>
                  ))}
                </div>
              </li>
            </Fragment>
          ))}
        </ol>
        <p className="mt-4 text-sm text-slate-400">
          Every template is a{' '}
          <a
            href={PYTEMPLATE_REPO}
            className="inline-flex items-baseline gap-1 text-emerald-300 underline-offset-2 hover:underline"
          >
            <img src="/pytemplate-mark.svg" alt="" className="h-3.5 w-3.5 self-center rounded-sm" />
            pytemplate-uv
          </a>{' '}
          pack. Whichever you start from, the generated project is yours from the first commit.
        </p>
      </div>

      <div>
        <h3 className="text-lg font-medium">Choose a starting point</h3>
        <div role="tablist" aria-label="Starting points" className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {BUILD_PATHS.map((p, i) => {
            const Icon = BUILD_ICON[p.id];
            const selected = p.id === open;
            return (
              <button
                key={p.id}
                role="tab"
                aria-selected={selected}
                onClick={() => setOpen(p.id)}
                className={`flex flex-col rounded-xl border p-4 text-left transition ${
                  selected
                    ? 'border-emerald-500/50 bg-emerald-500/[0.08]'
                    : 'border-white/10 hover:border-white/25 hover:bg-white/[0.03]'
                }`}
              >
                <span className="flex items-center justify-between">
                  <Icon size={18} className={selected ? 'text-emerald-300' : 'text-slate-400'} />
                  <span className="font-mono text-xs text-slate-500">{String(i + 1).padStart(2, '0')}</span>
                </span>
                <span className="mt-3 block text-sm font-medium">{p.title}</span>
                <span className="mt-1 block text-xs leading-relaxed text-slate-500">{p.useWhen}</span>
              </button>
            );
          })}
        </div>
        <Card className="mt-4 min-w-0">
          <div className="grid gap-6 lg:grid-cols-[1.35fr_1fr]">
            <div className="min-w-0">
              <TerminalBlock command={path.command} output={path.sampleOutput} />
            </div>
            <div>
              <h4 className="text-xl font-semibold tracking-tight">{path.title}</h4>
              <p className="mt-1 text-sm text-slate-400">{path.useWhen}</p>
              {path.id === 'generate' && (
                <div className="mt-4 flex flex-wrap items-center gap-1.5 text-xs">
                  {STAGE_APPS.map((a, i) => (
                    <Fragment key={a}>
                      {i > 0 && i < 3 && <ArrowRight size={12} className="text-slate-600" />}
                      {i === 3 && <span className="text-slate-600">·</span>}
                      <Pill className="border-white/15 bg-white/5 font-mono text-slate-300">{a}</Pill>
                    </Fragment>
                  ))}
                </div>
              )}
              <ul className="mt-5 space-y-3 text-sm leading-relaxed text-slate-300">
                {path.points.map((pt) => (
                  <li key={pt} className="flex gap-2">
                    <Check size={16} className="mt-0.5 shrink-0 text-emerald-400" />
                    <span>
                      <Rich text={pt} />
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
          {path.id === 'generate' && (
            <div className="mt-8 border-t border-white/10 pt-8">
              <PerformanceReportSample />
            </div>
          )}
        </Card>
      </div>

      <div>
        <h3 className="text-lg font-medium">Then change what you need</h3>
        <dl className="mt-5 grid gap-px overflow-hidden rounded-xl border border-white/10 bg-white/10 sm:grid-cols-2 lg:grid-cols-4">
          {CUSTOMIZATION_LEVELS.map((l) => (
            <div key={l.level} className="bg-[#0A0E14] p-5">
              <dt className="font-mono text-xs text-emerald-400">Level {l.level}</dt>
              <dd className="mt-1.5 text-sm font-medium">{l.what}</dd>
              <dd className="mt-1 text-xs text-slate-400">
                <Rich text={l.where} />
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}

function Serve() {
  return (
    <div className="space-y-4">
      <ol className="relative space-y-4">
        {SERVE_STEPS.map((s, i) => {
          const Icon = SERVE_ICON[i];
          return (
            <li key={s.title}>
              <Card className="grid min-w-0 gap-6 lg:grid-cols-[1fr_1.35fr]">
                <div>
                  <div className="flex items-center gap-3">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-emerald-500/40 bg-emerald-500/10 font-mono text-xs text-emerald-300">
                      {i + 1}
                    </span>
                    <Icon size={18} className="text-emerald-400" />
                  </div>
                  <h4 className="mt-4 text-lg font-medium">{s.title}</h4>
                  <p className="mt-2 text-sm leading-relaxed text-slate-400">
                    <Rich text={s.body} />
                  </p>
                  {s.chips && (
                    <div className="mt-4 flex flex-wrap gap-1.5">
                      {s.chips.map((c) => (
                        <Pill key={c} className="border-white/15 bg-white/5 text-slate-300">
                          {c}
                        </Pill>
                      ))}
                    </div>
                  )}
                </div>
                <div className="min-w-0">
                  <TerminalBlock
                    label={s.file ?? 'Run'}
                    command={s.command}
                    output={s.sampleOutput}
                    prompt={!s.file}
                  />
                </div>
              </Card>
            </li>
          );
        })}
      </ol>
      <a
        href="#demo"
        className="inline-flex items-center gap-2 pt-2 text-sm font-medium text-emerald-300 transition hover:text-emerald-200"
      >
        See these rules answer in the demo <ArrowRight size={14} />
      </a>
    </div>
  );
}

function Adopt() {
  const fromHash = (): AdoptTab => (window.location.hash === '#serve' ? 'serve' : 'build');
  const [tab, setTab] = useState<AdoptTab>(fromHash);

  useEffect(() => {
    function onHash() {
      const h = window.location.hash;
      if (h === '#build' || h === '#serve') {
        setTab(fromHash());
        document.getElementById('adopt')?.scrollIntoView({ behavior: 'smooth' });
      }
    }
    onHash();
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const tabs = [
    { id: 'build', n: '1', title: 'Build', sub: 'Write the code', icon: Hammer },
    { id: 'serve', n: '2', title: 'Serve', sub: 'Connect AI clients', icon: Plug },
  ] as const;

  return (
    <div>
      <div role="tablist" aria-label="Build and serve" className="grid gap-2 rounded-2xl border border-white/10 bg-black/30 p-1.5 sm:grid-cols-2">
        {tabs.map((t) => {
          const selected = t.id === tab;
          return (
            <button
              key={t.id}
              role="tab"
              aria-selected={selected}
              onClick={() => {
                setTab(t.id);
                history.replaceState(null, '', `#${t.id}`);
              }}
              className={`flex items-center gap-4 rounded-xl px-5 py-4 text-left transition ${
                selected
                  ? 'bg-emerald-500/[0.12] ring-1 ring-emerald-500/40'
                  : 'text-slate-400 hover:bg-white/[0.04] hover:text-slate-200'
              }`}
            >
              <span
                className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full border font-mono text-sm ${
                  selected ? 'border-emerald-400/60 text-emerald-300' : 'border-white/15 text-slate-500'
                }`}
              >
                {t.n}
              </span>
              <span>
                <span className="flex items-center gap-2 text-base font-semibold text-white">
                  <t.icon size={16} className={selected ? 'text-emerald-300' : 'text-slate-500'} /> {t.title}
                </span>
                <span className="mt-0.5 block text-sm text-slate-400">{t.sub}</span>
              </span>
            </button>
          );
        })}
      </div>
      <div className="mt-10">{tab === 'build' ? <Build /> : <Serve />}</div>
    </div>
  );
}

const TOOLSET_ICON = { research: FileSearch, analytics: Database, factory: Wrench, firm: Server } as const;

function Tools() {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {FALLBACK_TOOLS.map((t) => {
        const Icon = TOOLSET_ICON[t.toolset];
        return (
          <Card key={t.name} className="transition hover:border-emerald-500/30">
            <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
              <div className="flex min-w-0 items-center gap-3">
                <span className="rounded-lg border border-white/10 bg-white/5 p-2">
                  <Icon size={16} className="text-emerald-400" />
                </span>
                <span className="truncate font-mono text-sm text-white">{t.name}</span>
              </div>
              <span className="shrink-0 font-mono text-xs text-slate-500">
                {t.toolset} · v{t.version}
              </span>
            </div>
            <p className="mt-3 text-sm leading-relaxed text-slate-400">{t.description}</p>
            <div className="mt-4 flex flex-wrap gap-2">
              {t.permissions.map((p) => (
                <Pill key={p} className="border-white/15 bg-white/5 font-mono text-slate-300">
                  <Lock size={11} className="mr-1.5" />
                  {p}
                </Pill>
              ))}
              {t.hasMcpAppView && <Pill>MCP App view</Pill>}
            </div>
          </Card>
        );
      })}
    </div>
  );
}

function Tutorial() {
  const [open, setOpen] = useState(TUTORIAL_LABS[0].id);
  const lab = TUTORIAL_LABS.find((l) => l.id === open) ?? TUTORIAL_LABS[0];
  return (
    <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
      <ol className="space-y-1">
        {TUTORIAL_LABS.map((l) => (
          <li key={l.id}>
            <button
              onClick={() => setOpen(l.id)}
              className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm transition ${
                l.id === open ? 'bg-emerald-500/10 text-emerald-200' : 'text-slate-400 hover:bg-white/5 hover:text-slate-200'
              }`}
            >
              <span className="w-5 font-mono text-xs text-slate-500">{l.id}</span>
              <span className="flex-1">{l.title}</span>
              <span className="text-xs text-slate-500">{l.time}</span>
            </button>
          </li>
        ))}
      </ol>
      <Card className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <Pill>Lab {lab.id}</Pill>
          <Pill className="border-white/15 bg-white/5 text-slate-300">{lab.time}</Pill>
          <span className="text-xs text-slate-500">For {lab.audience}</span>
        </div>
        <h3 className="mt-4 text-2xl font-semibold tracking-tight">{lab.title}</h3>
        <p className="mt-2 leading-relaxed text-slate-400">{lab.goal}</p>
        <div className="mt-6">
          <TerminalBlock command={lab.command} output={lab.sampleOutput} />
        </div>
        <p className="mt-5 flex gap-2 text-sm leading-relaxed text-slate-300">
          <Check size={16} className="mt-0.5 shrink-0 text-emerald-400" /> {lab.whatThisShows}
        </p>
      </Card>
    </div>
  );
}

function Proof() {
  return (
    <div className="space-y-20">
      <div>
        <div className="flex items-center gap-3">
          <span className="h-px w-5 bg-emerald-400/40" />
          <h3 className="text-xl font-medium">Who it is for</h3>
        </div>
        <div className="mt-6 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {PERSONAS.map((p) => {
            const Icon = PERSONA_ICON[p.id as keyof typeof PERSONA_ICON];
            return (
            <Card key={p.id} className="flex flex-col">
              <div className="flex items-center gap-3">
                <span className="rounded-lg border border-white/10 bg-white/5 p-2">
                  <Icon size={16} className="text-emerald-400" />
                </span>
                <h4 className="font-medium">{p.role}</h4>
              </div>
              <p className="mt-3 text-xs uppercase tracking-wider text-slate-500">Asks about</p>
              <p className="mt-1 text-sm leading-relaxed text-slate-400">{p.concern}</p>
              <p className="mt-3 text-xs uppercase tracking-wider text-slate-500">Gets</p>
              <p className="mt-1 text-sm leading-relaxed text-slate-300">
                <Rich text={p.value} />
              </p>
              <p className="mt-auto flex gap-2 border-t border-white/10 pt-3 text-xs leading-relaxed text-emerald-300">
                <ShieldCheck size={14} className="mt-px shrink-0" />
                <span>
                  <Rich text={p.proof} />
                </span>
              </p>
            </Card>
            );
          })}
        </div>
      </div>
      <div>
        <div className="flex items-center gap-3">
          <span className="h-px w-5 bg-emerald-400/40" />
          <h3 className="text-xl font-medium">Five fund profiles for release validation</h3>
        </div>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-400">These fictional environments define the 1.0 adoption rounds: each candidate is installed from a built wheel, exercised against the fund’s own checks, and its findings recorded before release.</p>
        <div className="mt-6 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {MOCK_FUNDS.map((f) => (
            <Card key={f.name}>
              <h4 className="font-medium">{f.name}</h4>
              <p className="mt-0.5 text-xs text-slate-500">{f.profile}</p>
              <p className="mt-3 font-mono text-xs text-emerald-300/80">{f.stack}</p>
              <p className="mt-3 text-sm leading-relaxed text-slate-300">
                <Rich text={f.outcome} />
              </p>
            </Card>
          ))}
        </div>
      </div>
      <div>
        <div className="flex items-center gap-3">
          <span className="h-px w-5 bg-emerald-400/40" />
          <h3 className="text-xl font-medium">Against the alternatives</h3>
        </div>
        <div className="mt-6 overflow-hidden rounded-2xl border border-white/10">
          <div className="hidden grid-cols-4 gap-6 border-b border-white/10 bg-white/[0.03] px-6 py-3 text-xs uppercase tracking-wider text-slate-500 md:grid">
            <span>Alternative</span>
            <span>Good at</span>
            <span>Leaves to you</span>
            <span className="text-emerald-400">Quant-Agent-OS</span>
          </div>
          {COMPETITIVE_MATRIX.map((c) => (
            <div
              key={c.alternative}
              className="grid gap-3 border-t border-white/5 bg-[#0B1016]/80 px-6 py-5 first:border-t-0 md:grid-cols-4 md:gap-6"
            >
              <div className="font-medium">{c.alternative}</div>
              <div className="text-sm leading-relaxed text-slate-400">
                <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-slate-600 md:hidden">Good at</span>
                {c.strength}
              </div>
              <div className="text-sm leading-relaxed text-slate-400">
                <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-slate-600 md:hidden">Leaves to you</span>
                {c.gap}
              </div>
              <div className="text-sm leading-relaxed text-emerald-200">
                <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-emerald-700 md:hidden">Quant-Agent-OS</span>
                <Rich text={c.qaosEdge} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function CallToAction() {
  return (
    <div className="border-t border-white/[0.06]">
      <div className="relative isolate overflow-hidden">
        <div className="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(ellipse_at_50%_0%,rgba(16,185,129,0.09),transparent_55%)]" />
        <div className="mx-auto max-w-6xl px-6 py-20 text-center">
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-emerald-400">Get started</p>
          <h2 className="mt-4 text-3xl font-semibold tracking-tight sm:text-4xl">Start with the tutorial.</h2>
          <p className="mx-auto mt-5 max-w-xl text-base leading-relaxed text-slate-400">
            Run the tutorial locally on synthetic data with no sign-up. Take your first real
            report from a CSV before the end of Lab 2.
          </p>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <a
              href="#tutorial"
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-400 px-5 py-3 text-sm font-semibold text-slate-950 shadow-[0_8px_30px_rgba(16,185,129,0.14)] transition hover:bg-emerald-300"
            >
              <BookOpen size={16} /> Follow the tutorial
            </a>
            <a
              href="#demo"
              className="inline-flex items-center gap-2 rounded-lg border border-white/15 bg-white/[0.025] px-5 py-3 text-sm text-slate-200 transition hover:border-white/30 hover:bg-white/[0.06]"
            >
              <Play size={16} /> Try the demo
            </a>
          </div>
        </div>
      </div>
    </div>
  );
}

function Footer() {
  return (
    <footer className="border-t border-white/10">
      <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-6 px-6 py-10 sm:flex-row">
        <div className="flex items-center gap-3">
          <Logo className="h-8 w-auto" />
          <span className="text-sm font-semibold">
            Quant-Agent-<span className="text-emerald-400">OS</span>
          </span>
        </div>
        <ul className="flex flex-wrap items-center justify-center gap-5 text-sm text-slate-400">
          {[
            ['GitHub', REPO],
            ['Getting started', `${REPO}/blob/main/docs/getting-started.md`],
            ['Releases', `${REPO}/releases`],
            ['Changelog', `${REPO}/blob/main/CHANGELOG.md`],
          ].map(([label, href]) => (
            <li key={label}>
              <a href={href} className="transition hover:text-white">
                {label}
              </a>
            </li>
          ))}
        </ul>
        <div className="flex flex-col items-center gap-2 sm:items-end">
          <a
            href={PYTEMPLATE_REPO}
            className="inline-flex items-center gap-2 text-xs text-slate-400 transition hover:text-white"
          >
            <img src="/pytemplate-mark.svg" alt="" className="h-4 w-4 rounded" />
            Templates built with pytemplate-uv
          </a>
          <p className="text-center text-xs text-slate-500">
            Business Source License 1.1 · Quant Toolbox and templates MIT · Sample figures are fictional
          </p>
        </div>
      </div>
    </footer>
  );
}

export default function App() {
  return (
    <div className="bg-grid-pattern min-h-screen">
      <Header />
      <main>
        <Hero />
        <Section
          id="how"
          index="01"
          eyebrow="Architecture"
          title="How it works"
          lead="Build tools the way your fund works, serve them under your rules, and let the AI client your team already uses call them. Business logic stays in your Python, not in the protocol."
          shaded
        >
          <HowItWorks />
        </Section>
        <Section
          id="demo"
          index="02"
          eyebrow="Try it"
          title="Demo"
          lead={
            LIVE_DEMO
              ? 'Each scenario calls a real tool on the local demo server through the bridge. If the bridge is not running, the page shows a recorded response and labels it.'
              : 'Each scenario shows a recorded call to a real tool on the demo server, labelled as recorded. To call the tools live, clone the repository and run website/start_local.sh.'
          }
        >
          <Demo />
        </Section>
        <Section
          id="adopt"
          index="03"
          eyebrow="Adopt"
          title="Adopt it your way"
          lead="Build in whichever way fits the fund: a tested template, your own template, or the Python you already run. Then serve it once, under one set of keys, access rules, approvals, and audit."
          shaded
        >
          <Adopt />
        </Section>
        <Section
          id="tools"
          index="04"
          eyebrow="Catalog"
          title="Tools an AI client can call"
          lead="Each tool has a version and declared permissions that the executor checks on every call."
        >
          <Tools />
        </Section>
        <Section
          id="tutorial"
          index="05"
          eyebrow="Learn"
          title="Tutorial"
          lead="Ten labs, from a first report with no AI involved to serving your existing Python as governed tools."
          shaded
        >
          <Tutorial />
        </Section>
        <Section
          id="proof"
          index="06"
          eyebrow="Validation"
          title="Designed for institutional adoption"
          lead="See the operating model, evaluation evidence, and the fund profiles used to guide release validation."
        >
          <Proof />
        </Section>
      </main>
      <CallToAction />
      <Footer />
    </div>
  );
}
