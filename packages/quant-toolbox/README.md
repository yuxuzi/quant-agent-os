# Quant Toolbox

Typed, numpy-first performance, risk, research, and report code for investment teams. Every convention is
stated, an undefined number is NaN with a note rather than a guess, and only numpy is required.

It is the library under [Quant-Agent-OS](https://github.com/yuxuzi/quant-agent-os)'s analytics tools and
under every application its App Factory generates, and it stands on its own: it imports nothing of the
platform. MIT licensed.

## Install

Releases are tagged in the Quant-Agent-OS repository; install with uv:

```bash
uv add "quant-toolbox[charts] @ git+https://github.com/yuxuzi/quant-agent-os@v1.0.7#subdirectory=packages/quant-toolbox"
```

| Extra | Adds | For |
| --- | --- | --- |
| (none) | numpy | every calculation |
| `charts` | pygal | static SVG charts in HTML reports |
| `interactive` | plotly | interactive charts |
| `excel` | openpyxl | reading and writing workbooks |
| `pdf` | fpdf2 (pure Python), Pillow, fontTools | PDF reports: `report.pdf.write_pdf` |
| `pandas` | pandas | `data.frames.to_pandas` and `from_pandas` |
| `pandera` | pandera, pandas | a firm's pandera schema as a data-quality check: `quality.pandera.schema_check` |
| `empyrical` | empyrical-reloaded | computing the shared metrics through empyrical, held equal to numpy |
| `all` | all of the above | |

## Use

```python
from quant_toolbox.data import demo_returns
from quant_toolbox.performance import analyze
from quant_toolbox.report import render_html, tear_sheet

table = demo_returns()  # or quant_toolbox.data.load_table(Path("returns.csv"))
fund, index = table.column("Macro"), table.column("Index")

result = analyze(table.dates, fund, 252, benchmark=index)
print(result.metrics["sharpe_ratio"], result.benchmark["up_capture"], result.notes)
result.to_dict()  # JSON-safe: NaN is null, dates are ISO text

html = render_html(tear_sheet(table.dates, fund, 252, name="Macro", benchmark=index))
```

| Subpackage | Holds |
| --- | --- |
| `data` | tables and price panels with provenance files, configuration, data checks, synthetic data |
| `notify` | one notice to the channels a firm chooses: memory, log, file outbox, and email over SMTP, with mute windows and redacted failures |
| `performance` | metrics, benchmark and capture statistics, rolling values, distribution, Sharpe inference (probabilistic, deflated, minimum track record), parametric VaR, Brinson attribution, horizons, drawdowns, `analyze` |
| `quality` | data checks before a metric reads a dataset: duplicate, unordered, off-calendar, missing, late, percent-unit, and split-like values, source mismatches, and a firm's pandera schema. The `qf` (pandas) checks add early and late ends, duplicate columns, one asset under two ids (`id_change`), zeros that are missing values (`zeros_for_missing`), and stale runs by frequency; its fixes add `join_ids`, `adjust_split`, `zeros_to_missing`, `stale_to_missing`, `drop_summary_rows`, `percent_text`, and `keep_last_repeat` (the last row of a restated date). A file with title lines above its header, or a footer below its data, reads with `pd.read_csv(path, skiprows=N, skipfooter=M, engine="python")`, since `qf` reads the frame it is given. `qf.compare` aligns two sources of the same figures, names their systematic differences (scale, sign, lag, offset, levels, restatement) before it counts the breaks, and `qf.Rules` saves its options as a `[compare]` table. |
| `risk` | exposures and concentration, liquidity buckets, Euler and expected-shortfall contributions, EWMA covariance, factor exposures, a vendor factor model's risk, style regression, correlation, linear and historical-scenario stress, books netted by instrument, cash flows valued on a zero curve with PV01 |
| `research` | information coefficients, decay, quantile returns, signal hygiene (z-score, winsorize, neutralize), weights (quantile, gross-scaled, capped, volatility-targeted), universe masks, rebalance dates, prices from returns, the backtest engine with per-asset costs, delisting returns, and cost drag, walk-forward and purged k-fold splits |
| `report` | reports as data, rendered to HTML, Markdown, JSON, PDF, or Excel, with `ReportOptions` for the theme and contents, groups in columns or tabs, the investor tear sheet; charts |
| `audit` | provenance, code versions, run folders that are never reused |
| `testing` | one-line bias checks: no look-ahead, the future never changes the past, costs only cost, no edge on random walks |

Each subpackage imports only the ones above it in this table, and only their public names. The public API is
locked by `tests/api.lock.json`; a change to it is in [CHANGELOG.md](CHANGELOG.md).

## Reports

A report is one `Document`: its blocks (tables, charts, text, callouts) say what it contains, and
the options say how it looks. The same document goes to every format, by file name:

```python
from pathlib import Path

from quant_toolbox.data import demo_returns
from quant_toolbox.report import ReportOptions, tear_sheet, write_report

table = demo_returns()
document = tear_sheet(
    table.dates,
    table.column("Macro"),
    252,
    name="Macro",
    sections=("tiles", "headline", "equity", "drawdowns"),  # chosen, and in this order
)
options = ReportOptions.load(Path("report.toml"))  # the firm's brand, kept once
write_report(document, "out/fund.html", options=options)  # charts need the charts extra
write_report(document, "out/fund.md", options=options)
write_report(document, "out/fund.json")  # the data; options do not change it
write_report(document, "out/fund.pdf", options=options)  # needs the pdf extra
```

`report.toml` is flat, and every key is optional:

```toml
accent = "#0b3d91"
colours = ["#0b3d91", "#c8102e", "#6b7280"]
logo = "brand/logo.svg"  # relative to this file; embedded in HTML
numbered = true  # "Table 1.", "Figure 2."
toc = true  # a contents list
```

A deck is the same document with `layout="slides"`: a title slide, then one 16:9 slide per block or
group, and a table longer than `slide_rows` (12) continues on the next slide. Slides are HTML, PDF,
and `.qmd` (reveal.js through Quarto), and a `.md` with `flavour="quarto"`; `.json`, `.xlsx`, and a
plain `.md` refuse them, by name. HTML slides scroll from one to the next with no script. Printing gives one slide per page, and a slide too tall
for a page runs on to the next page rather than being cut off. PDF slides are landscape pages.

```python
from dataclasses import replace

deck = replace(options, layout="slides")
write_report(document, "out/fund-deck.html", options=deck)  # static charts need the charts extra
write_report(document, "out/fund-deck.pdf", options=deck)  # needs the pdf extra
```

One document, three outputs (a report, a deck, and a `.qmd`), one `report.toml`, then `quarto render`.
The `.qmd` is the same document as Quarto Markdown, with its charts as SVG files beside it:

```python
write_report(document, "out/fund.qmd", options=options)  # charts need the charts extra
write_report(document, "out/fund-deck.qmd", options=deck)  # a reveal.js deck
write_report(
    document, "out/fund.md", options=replace(options, markdown_charts="files")
)  # text and chart files
```

Each text file keeps its charts in its own folder, `<name>_<suffix>_files` (so `fund.qmd` gets
`fund_qmd_files/`, and `fund.md` gets `fund_md_files/`). A rewrite replaces that folder, so a chart
that is no longer in the report does not stay behind.

The firm runs Quarto itself, for the format it wants. The toolbox starts no program:

```bash
quarto render out/fund.qmd               # HTML, the format the file names
quarto render out/fund.qmd --to typst    # PDF, by Typst
quarto render out/fund-deck.qmd          # the deck, as reveal.js
```

The supported formats, tested with Quarto 1.11.9 (Pandoc 3.10): HTML, Typst PDF, and reveal.js, with
no edits. A theme other than the default is a `_brand.yml` inside the `.qmd`'s chart folder, which the
front matter names with `brand:` (the palette, the accent, the first font family, and the logo). Quarto's `--to pptx` and `--to docx` give the tables and
text. In the check, their charts were embedded as SVG with no PNG fallback, because pandoc needs
`rsvg-convert` to make one, and the pptx dropped the table captions. Neither was viewed in Office, so
they are documented as tables and text only.

Code can change any option with `dataclasses.replace(options, layout="report")`. A `GroupBlock`
puts blocks in `columns` or in `tabs`; `flatten(document)` turns groups into a sequence for a format
that cannot draw them, which Markdown, PDF, and Excel do. An option a format does not use is listed in
the `ReportOptions` docstring. The runnable example is `examples/report_options.py`.

## Clean a table

`cleaning` checks a table as it arrived and fixes it by a plan you can read, keeping every version:

```python
from quant_toolbox import cleaning
from quant_toolbox.report import write_report

found = cleaning.check("prices.csv")  # also .json, a pandas DataFrame, a dict, or records
write_report(found.document(), "check.html")  # profiles, issues with their lines, and the plan
plan = cleaning.enable(found.plan, "normalize", "date", day_first=True)  # settle 01/02/2024

versions = cleaning.Versions("work/prices")
versions.start("prices.csv")  # the original, copied byte for byte and read-only
versions.commit(plan, note="standard formats")  # v1.csv, v1.plan.json, v1.changes.csv
frame = cleaning.to_frame(versions.read(), found.kinds)  # typed, if pandas is installed
```

Lossless steps (one form per column, missing cells empty, exact repeats, sorting) are on; steps that
lose text or rows are off until you turn them on; an ambiguous one waits for its choice. From a shell:
`python -m quant_toolbox.cleaning check prices.csv --report check.html --plan plan.json`, then
`... fix prices.csv --into work/prices --plan plan.json`, and `... history work/prices`. A plan names the
table it was made for, so `fix` refuses it for another file, or once a later version exists; run
`check` again on that version (`work/prices/v1.csv`) for the next plan.

## Test

```bash
cd packages/quant-toolbox
uv run --isolated --no-project --with . --with pytest python -m pytest
```

With numpy alone, tests that need an optional library skip. The repository's own `uv run pytest` runs them
with every extra and under both metrics backends.

## Stability

From 1.0.2, Quant Toolbox is released with Quant-Agent-OS under the same version number. A release may
add public names; no public name or signature in `tests/api.lock.json` is removed, renamed, or changed
except in a major release. Behaviour changes that keep every name and signature are stated in the
changelog.

To change a public name or signature: change the code, rewrite the lock with
`QUANT_TOOLBOX_UPDATE_LOCK=1 uv run pytest packages/quant-toolbox/tests/test_api_lock.py`, and add a
changelog entry under "Unreleased" that names the change. The lock test fails until both are done, so a
change cannot reach a release without being stated.

## Notices

`notify` sends one `Notice` to the channels a firm picks. A `Notifier` sends it to each channel at or
above a minimum severity, mutes a repeat of the same key for a while (in a state file between runs,
if asked), and records a failed channel as a `Delivery` with its error redacted, so a failure never
stops the job:

```python
import datetime as dt
from pathlib import Path

from quant_toolbox.notify import EmailChannel, FileChannel, Notice, Notifier, Severity

notifier = Notifier(
    [
        FileChannel(Path("outbox/notices.jsonl")),
        EmailChannel(
            "smtp.example.com",
            sender="alerts@example.com",
            recipients=["desk@example.com"],
            username="alerts",
            password=smtp_password,  # read from the environment, never written in code
        ),
    ],
    minimum=Severity.WARNING,
    mute_repeats_for=dt.timedelta(hours=6),
    state=Path("state/notifier.json"),
    secrets=[smtp_password],
)
deliveries = notifier.notify(
    Notice(
        "NAV moved more than 2%",
        "Macro fund NAV fell 2.4% on 2024-03-29.",
        Severity.ERROR,
        source="nav job",
        facts=(("Fund", "Macro"), ("Move", "-2.4%")),
        link="https://reports.example.com/nav/2024-03-29",
        key="nav:macro",
    )
)
```

A job should also say when it fails, and something should notice when it never runs. `guard` sends a
critical notice when the block raises (and raises again), and records a heartbeat when it finishes;
the scheduler runs `overdue` separately, on its own schedule:

```python
from quant_toolbox.notify import overdue

BEAT = Path("state/nightly-quality.beat")

with notifier.guard("nightly quality", heartbeat=BEAT):
    run_the_job()

# A separate scheduled check, every hour: alerts when the last good run is over a day old.
notice = overdue(BEAT, dt.timedelta(days=1), source="nightly quality")
if notice is not None:
    notifier.notify(notice)
```

Slack, Microsoft Teams, Discord, and pagers are not shipped here. The examples below are webhook
channels that your firm writes and owns; they are not shipped code. Each posts JSON with
`urllib.request`. Discord renders the notice with `render_markdown`, which escapes the notice's
text so an exception message cannot add links or formatting; Slack's own markup does not read
those escapes, so the Slack example sends `render_text`. Give the webhook URL to the `Notifier` as a
secret, so it never appears in a delivery's error or a log: `Notifier([SlackWebhook(url)],
secrets=[url])`.

```python
import json
import urllib.request

from quant_toolbox.notify import Notice, render_markdown, render_text


class SlackWebhook:
    """Posts each notice to a Slack incoming webhook. Owned by the firm, not shipped."""

    def __init__(self, url: str, name: str = "slack") -> None:
        self._url = url
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def send(self, notice: Notice) -> None:
        body = json.dumps({"text": render_text(notice)}).encode("utf-8")
        request = urllib.request.Request(
            self._url, data=body, headers={"Content-Type": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()


class DiscordWebhook(SlackWebhook):
    """The same shape for Discord: the body is {"content": ...}. Owned by the firm."""

    def send(self, notice: Notice) -> None:
        body = json.dumps({"content": render_markdown(notice)}).encode("utf-8")
        request = urllib.request.Request(
            self._url, data=body, headers={"Content-Type": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()


class TeamsWebhook(SlackWebhook):
    """Teams incoming webhooks accept the same {"text": ...} body, so Slack's shape serves."""
```

Run `assert_channel_contract` on each channel your firm writes, with a fake transport that fails
in the way your service does:

```python
from quant_toolbox.testing import assert_channel_contract


class BrokenChannel:
    """A fake transport that always fails, to check that the notifier records the failure."""

    name = "broken"

    def send(self, notice: Notice) -> None:
        raise OSError("webhook unreachable")


assert_channel_contract(
    lambda: SlackWebhook("https://hooks.example.invalid/fake"),
    broken=BrokenChannel,
)
```

The contract needs a fake transport in place of the real request, so that the test runs offline: a
firm's tests replace `urllib.request.urlopen` (or the channel's send) with a stub that records the
body and returns, and the broken case with one that raises.

More: the [product page](https://github.com/yuxuzi/quant-agent-os/blob/main/docs/products/quant-toolbox.md),
and [Quant Toolbox in seven chapters](https://github.com/yuxuzi/quant-agent-os/blob/main/docs/tutorials/toolbox/README.md),
a tutorial with a runnable script per chapter.
