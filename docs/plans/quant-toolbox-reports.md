# Quant Toolbox reports: richer layouts, slides, and Quarto

**Purpose:** make the reports in `quant_toolbox.report` richer and add slide decks, keeping the
design light, flexible, configurable, and easy to use. We borrow the useful ideas of Quarto and
Arakawa without depending on either. This is a proposal for the owner to decide on, not a
commitment. It keeps the toolbox's rules: numpy as the only required dependency ([decision
0026](../decisions/0026-quant-toolbox.md)), a stable API (1.x adds only, [decision
0035](../decisions/0035-what-1.0-promises.md)), stated conventions, and reports that compute
nothing themselves.

Status (2026-12-06): done. R1 (#137), R2 (#138), and R3 (#141) are on main and ship in [1.0.3](release-1.0.3.md).

## Starting point

A report is data: a `Document` of `TableBlock`, `ChartBlock`, `TextBlock`, and `CalloutBlock`
(level `info`, `warning`, or `error`), with `as_of` and `sources` shown under the title. Sections
return blocks and know nothing about formats. `write_report` writes a document by its file suffix:

| Format | Renderer | Charts |
| --- | --- | --- |
| `.html` | `render_html` (one self-contained page) | pygal SVG (no script), or plotly inline or from a CDN |
| `.md` | `render_markdown` | none ("see the HTML report") |
| `.json` | `to_dict` | as data |
| `.pdf` | `report.pdf` (fpdf2, the `pdf` extra) | drawn by hand |
| `.xlsx` | `report.excel` (openpyxl) | native Excel line and bar charts, beside their data |

What is missing:

- headline number tiles;
- side-by-side or tabbed layout;
- a table of contents, and numbered tables and figures;
- firm branding (colours and CSS are module constants);
- a way to choose which sections a built-in report includes;
- slides.

The `performance-report` and `risk-monitor` packs and the analytics views all use this module, so
anything we add reaches them.

## What the two projects offer

**Quarto** ([quarto.org](https://quarto.org)) is a publishing CLI built on Pandoc. It is MIT from
1.4, and it bundles Pandoc, Deno, Typst, Dart Sass, and esbuild. It is also on PyPI as
`quarto-cli`. From one `.qmd` source it writes HTML, PDF (Typst or LaTeX), reveal.js slides,
PowerPoint, Word, and dashboards. Its main features:

- callouts (note, tip, warning);
- `panel-tabset` tabs and column layouts;
- numbered cross-references to tables and figures;
- a table of contents;
- a title block (author, date);
- `_brand.yml` for colours, logo, and fonts;
- speaker notes;
- reports run with parameters through Papermill (`-P key:value`).

**Arakawa** ([docs](https://ninoseki.github.io/arakawa/blocks/layout-blocks)) is a fork of
Datapane. Datapane is no longer maintained. Arakawa builds one HTML file from Python blocks:

- `BigNumber` (a KPI tile, with change and direction);
- `Group(columns=n)`;
- `Select` (tabs or a dropdown);
- `Toggle` (collapsible);
- `Page`;
- `DataTable` (sortable and filterable);
- `Formula`, `Code`, `Media`, `Text` (Markdown).

It loads its JS from jsDelivr by default. Its "standalone" mode inlines the assets, and its own
docs warn that this can go past 20 MB.

## Options, pros and cons

| Option | Pros | Cons |
| --- | --- | --- |
| **A. Depend on Arakawa** (an extra) | Rich layouts quickly; interactive tables | pandas-centric and heavier dependencies (to be measured); a one-person fork of an abandoned project; a CDN by default (offline needs pages of 20 MB or more); its blocks would replace ours, so every format except HTML loses them; its JS would break the promise that static pages run no script |
| **B. Run Quarto from the toolbox** | The best multi-format output: Typst PDF, reveal.js, pptx, docx, dashboards, brand, cross-references | A large external binary with a Deno runtime, so it cannot be numpy-only; the toolbox would have to start a subprocess (a served tool must use `run_command`, and a library should not hide a program run); version drift between Quarto releases; executable cells would need Jupyter |
| **C. Export `.qmd`, never run Quarto** | No dependency; a firm that has Quarto gets every Quarto format (pptx and docx too) with `quarto render`; the content stays static, so no execution engine runs and nothing computes; the firm owns its theme | Charts must go as image files next to the `.qmd`; layout fidelity depends on the Quarto version the user has; the `.qmd` is only as rich as our block model |
| **D. Build the features ourselves** | Works in every format we already write; numpy-only; self-contained offline pages; static mode stays scriptless; sections a firm writes get the features for free | We write and test the layout code; a smaller feature set than either project; no interactive sortable tables |

## Recommendation

Do **D + C**, and skip A and B. Build the features into our own model, and treat Quarto as one
more output flavour of the Markdown renderer. This adds no dependency, and the toolbox never runs
another program.

## Design principles

1. **Content and presentation stay apart.** A `Document` says *what* is in the report. One
   `ReportOptions` says *how* to show it: the theme, contents, numbering, and layout. The existing
   `charts=` argument continues to choose the HTML chart renderer. The same document becomes a
   report, a deck, or a `.qmd` by changing options, never the sections.
2. **Few new concepts.** Prefer an option on something that exists over a new type:
   - one new block (`GroupBlock`);
   - one new field on an existing block (`TableBlock.display`), and one on `Document` (`author`);
   - one options class.
   Callouts already exist as `CalloutBlock`; no `TextBlock.style` is added.
3. **Every renderer accepts every block.** A format that cannot show a layout flattens it with
   one shared helper. Tabs become sub-headings, columns become a sequence, and tiles become a
   table. Nothing is ever dropped, so a firm's custom block layout never breaks a format.
4. **Defaults reproduce today.** With no options, every renderer's output is byte-for-byte what it
   is now. Existing golden tests, generated applications, and the analytics views do not change.
5. **Configure in code or in a file.** `ReportOptions` is a frozen dataclass. It loads from a flat
   TOML file through `ReportOptions.load`, built on the existing `data.load_config`, which refuses unknown keys and wrong types
   by name. Code can override any field with `dataclasses.replace`. A firm keeps one
   `report.toml` for its brand.
6. **One entry point.** `write_report(document, path, options=...)` picks the format from the
   suffix, as it does now. New outputs are a suffix (`.qmd`) or an option (`layout="slides"`),
   never a new writer function to learn.
7. **Easy to pick sections.** Each built-in report (`tear_sheet`, `factsheet`, `risk_report`)
   names its sections, and takes `sections=` to choose and order them. The default is all
   sections, as today.

## The options

```python
@dataclass(frozen=True)
class ReportOptions:
    layout: str = "report"  # "report" or "slides"
    markdown_charts: str = "none"  # .md/.qmd: "none" (today) or "files" (pygal SVG beside it)
    toc: bool = False  # a contents list (HTML, PDF, qmd)
    numbered: bool = False  # "Table 3", "Figure 2"
    flavour: str = "markdown"  # .md output: "markdown" or "quarto"
    page: str = "a4"  # PDF: a4 or letter (slides are always 16:9)
    slide_rows: int = 12  # slides: a longer table continues on the next slide
    # Theme (Quarto's _brand.yml, flattened)
    colours: tuple[str, ...] = COLOURS
    accent: str = "#2563eb"
    font: str = "system-ui, sans-serif"
    logo: str = ""  # a path; embedded as a data URI
    css: str = ""  # extra CSS appended last: the escape hatch for HTML and slides
```

```toml
# report.toml: a firm's brand, kept once
accent = "#0b3d91"
colours = ["#0b3d91", "#c8102e", "#6b7280"]
logo = "brand/logo.svg"
numbered = true
```

```python
options = ReportOptions.load(Path("report.toml"))
doc = tear_sheet(dates, returns, 252, sections=("headline", "returns", "equity", "drawdowns"))
write_report(doc, "out/fund.html", options=options)
write_report(doc, "out/fund-deck.html", options=replace(options, layout="slides"))
write_report(doc, "out/fund.qmd", options=options)  # then: quarto render out/fund.qmd
```

Keep chart rendering mode on the existing `charts=` arguments to `write_report` and `render_html`,
not in `ReportOptions`. Their current `charts="static"` defaults cannot distinguish an omitted
argument from an explicitly requested static mode, so duplicating chart mode in options would make
conflict detection ambiguous and configuration awkward. `ReportOptions.markdown_charts` remains
separate because it controls whether Markdown writes chart files, not how HTML draws them.

**Where each option applies.** This table goes in the docstring of `ReportOptions`, so nobody has
to guess. An option that a format cannot honour is either refused or listed here as not applying.
It is never quietly half-applied.

| Option | HTML (pygal) | HTML (plotly) | Slides | PDF (fpdf2) | Markdown / qmd | Excel, JSON |
| --- | --- | --- | --- | --- | --- | --- |
| `colours`, `accent` | yes | yes | yes | yes | chart files; `_brand.yml` | no |
| `font` | yes | yes | yes | no: core font | chart files; `_brand.yml` | no |
| `logo`, `css` | yes | yes | yes | logo only | `_brand.yml` (logo) | no |
| `toc`, `numbered` | yes | yes | numbered only | yes | yes | no |
| Existing `charts=` argument | static | interactive, interactive-cdn | either | not applicable | static only | not applicable |

## Charts: compatibility with pygal and plotly

Today, charts are drawn in three places, and each one reads the module constant `COLOURS`:

- `svg.chart_svg` (pygal) draws a fixed 720×320 viewBox that CSS stretches to the page width. It
  strips pygal's script, so static pages run none.
- `interactive.figure` and `chart_html` (plotly graph objects) draw with a fixed height of 360,
  autosize their width once when drawn, and add plotly's title. plotly.js goes into the first chart
  on the page only.
- `pdf._chart` (fpdf2) draws vectors by hand. Its line and bar helpers already take a box (`x0`,
  `y0`, `width`, `height`).

Each new feature has a problem with one of these renderers, and each problem has a fix that leaves
today's output unchanged:

| Feature | Problem | Fix |
| --- | --- | --- |
| Theme | A module constant cannot vary per report, and changing it would leak between reports in one process | `theme=None` as a keyword on `chart_svg`, `figure`, and `chart_html`: additive to their locked signatures, with `None` meaning today's look. The renderers pass the theme down: pygal through `Style(colors, font_family, foreground)`, plotly through trace colours and `layout.font`, fpdf2 through its colours |
| Columns | pygal's fixed viewBox, stretched into half the page, shrinks its 11px labels to about 7px; plotly measures its width only when drawn | The renderer chooses the chart size from where the chart sits. It is 720×320 in the page flow (as today), narrower in a column so labels keep their size, and wider and taller on a slide. plotly gets `config={"responsive": True}` inside columns, tabs, and slides only, so default output does not change. PDF draws into the column's box |
| Tabs | plotly draws a chart in a `display:none` panel at the wrong width, and the usual fix is a script | Hide inactive panels with `visibility:hidden; height:0; overflow:hidden`, not `display:none`, so plotly measures the real width with no script. pygal's SVG scales either way. Static pages stay scriptless. Check this on a test page in R1, with plotly in a second tab |
| plotly.js once | "First chart on the page" counts top-level blocks; with nesting, the first chart can sit inside a group | One shared walk over the document, in reading order, used by the HTML renderer, the slides, and `flatten`, so the first chart drawn carries plotly.js wherever it is nested |
| Slides | A fixed 360px plotly chart, or a full-width pygal one, may not fit a 16:9 slide; plotly's own title repeats the slide's heading | A slide chart size from the slide context; `svg { max-height }` keeps pygal inside the slide; plotly's title is left off on slides only, because the heading already shows it. Printing a deck to PDF is reliable with static charts. With plotly it is best effort, and the docs say to use static charts, or `.pdf` slides, for a PDF |
| Markdown chart files | `charts` names a way to draw a chart for HTML; adding `files` would mix where a chart goes with how it is drawn | A separate `markdown_charts="files"`, which uses the existing `chart_svg(standalone=True)`. `CHART_MODES` does not change |
| `.qmd` with plotly | plotly fragments are raw HTML, which only Quarto's HTML and reveal.js formats keep; Typst, pptx, and docx would drop the charts without a word | R3 supports static SVG chart files only. `charts="interactive"` with `.qmd` is refused, and the message suggests `.html`. Raw-HTML plotly for Quarto's HTML formats can follow if a fund asks |
| Tiles, callouts | None: they contain no charts | — |

`figure(block, theme=...)` also stays the way into a notebook. A user can restyle the returned
plotly figure however they like, which is the most flexible option for anyone who wants more than
the theme.

## Phased work

Each phase is one PR, with a commit per step. Every new public name goes into the API lock, with an
entry in `packages/quant-toolbox/CHANGELOG.md` and the root `CHANGELOG.md`. All of it is additive,
so it fits a 1.0.x patch (decision 0035 lets a patch add toolbox names).

### R1. Options, layout, and section choice

- **`ReportOptions`**, as above. Its theme fields reach the page CSS, pygal, plotly, and fpdf2,
  through `theme=` keywords as described under "Charts". `COLOURS` and `_STYLE` stay as the
  default theme's values; nothing changes them at run time.
- **Chart size by context**: the page flow, a column, or a slide. It is chosen by the renderer,
  not set by each block, so section code never deals with sizes.
- **`TableBlock.display`**: `table` (the default) or `tiles` (Arakawa's `BigNumber`). A tile table
  has one row of headline values, and an optional second row of comparisons, coloured by sign.
  Formats without tiles show it as the table it already is, so the fallback costs nothing.
- **Callouts** are the existing `CalloutBlock`, unchanged. Slides draw it as a boxed note, and the
  Quarto flavour (R3) maps `info`, `warning`, and `error` to `callout-note`, `callout-warning`, and
  `callout-important`.
- **`GroupBlock(title, blocks, arrange="columns" | "tabs", columns=2)`**: one block for both of
  Arakawa's `Group` and `Select` and Quarto's columns and `panel-tabset`. Tabs use CSS radio
  inputs, so pages stay scriptless. A GroupBlock can be nested once.
- **`flatten(document)`**: the shared fallback (principle 3). It is public, so a firm's own
  renderer can use it too.
- **`Document.author`** (default `""`): content, shown beside `as_of` and `sources` in the title
  block of every format. `as_of` and `sources` already exist.
- **`ReportOptions.load(path)`**: a classmethod that reads a flat TOML file through
  `data.load_config` and resolves a relative `logo` against the TOML file's folder. A `logo` that
  does not exist is refused with a `ValueError` naming the path, at load time and when a renderer
  embeds it. `data.load_config` and `dump_config` first learn typed tuples: today `_type_ok`
  accepts only integer elements, so `colours = ["#0b3d91", ...]` would be refused. The element type
  is read from the annotation (`tuple[str, ...]`, `tuple[int, ...]`), with a test of each and a
  round trip.
- **`sections=`** on `tear_sheet`, `factsheet`, and `risk_report`, with each report's section names
  listed in a constant (such as `TEAR_SHEET_SECTIONS`). An unknown name is refused, and the
  message lists the valid ones.
- `tear_sheet` and `factsheet` open with a tile table only when the caller asks for it, by naming
  a `"tiles"` section. The default output does not change.

**Exit:**

- Every block renders in every format, natively or flattened.
- With default options, the output is byte-identical to today's, in all three chart modes.
- A test page with a chart in a second tab and in a column draws at the right width in both pygal
  and plotly.
- Exactly one copy of plotly.js is on a page with nested charts.
- No `<script>` is on a static page with tabs.
- Each new option has a golden test.
- A TOML file round-trips through `load_config` and `dump_config`.
- Rendering with numpy alone still works.

### R2. Slides: an option, not a new renderer

- `layout="slides"` on `.html` and `.pdf` reuses the existing renderers. HTML gets a slide
  stylesheet; PDF gets landscape 16:9 pages.
- A title slide comes from the title, subtitle, `as_of`, and author. Each top-level block, or each
  `GroupBlock`, makes one slide. A long table continues onto the next slide, marked "(continued)".
  `ReportOptions.slide_rows` (default 12) sets where a table splits.
- HTML navigation uses CSS scroll-snap, so Page Down and Space move a slide with no script. Arrow
  keys are to be checked across browsers in this phase. Printing uses
  `@page { size: 13.333in 7.5in }`, so the browser's "Save as PDF" gives one slide per page.
- After R2, the `performance-report` and `risk-monitor` packs can offer a slides option. That is
  a pack version bump, and needs the owner's approval.

**Exit:** a tear sheet and a risk report each make a deck that reads cleanly at 1280×720 and
prints one slide per page. Golden tests cover how a document splits into slides.

### R3. Markdown charts, and the Quarto flavour

- `markdown_charts="files"` for `.md`: charts are written as pygal SVG files in `<stem>_md_files/` (`<stem>_qmd_files/` for a `.qmd`, which also holds its `_brand.yml`)
  (through `chart_svg(standalone=True)`, which already exists), and the Markdown links them. That
  fixes today's "see the HTML report" in plain Markdown too. It needs the `charts` extra, as
  static HTML does.
- `flavour="quarto"`, or a `.qmd` suffix, which implies it, adds to the same Markdown renderer:
  - YAML front matter (title, date, author, `toc`, and a `format:` from `layout`: `html`, or
    `revealjs` for slides);
  - callouts, `panel-tabset`, column divs, and cross-reference labels.
  It has no executable cells, so Quarto needs no Jupyter.
- The firm runs `quarto render` itself, for any format it likes (`typst`, `pptx`, `docx`, or
  `dashboard`, with `--to`). The toolbox never starts a process. An optional `_brand.yml` is
  written from the theme fields.
- **To check in a spike first:** whether Pandoc's pptx and docx writers embed SVG charts well
  enough. If they do not, we document pptx and docx as tables-only, rather than adding a
  rasteriser, which would be a new dependency.
- **Spike result (2026-12-05, Quarto 1.11.9, Pandoc 3.10; no `rsvg-convert` on the machine).** A
  tear sheet's `.qmd` was rendered to `pptx` and `docx` in a scratch folder, outside the repo. Both
  embed the three charts as SVG media (`ppt/media/*.svg`, `word/media/*.svg`), and neither has a PNG
  fallback: pandoc needs `rsvg-convert` to make one, and warned that it was missing. Nothing here
  can view Office files, so display is not shown. The pptx keeps its native tables and its figure
  captions, but drops the captions of tables (Quarto warns that a captioned float must be a single
  image). The docx keeps its tables and both kinds of caption. **Decision: pptx and docx are
  documented as tables and text only.** Charts in them would need a PNG fallback (`rsvg-convert` on
  the firm's machine) and a check in Office before they could be claimed; that is a follow-up,
  not R3, and it adds no rasteriser.
- **Supported formats, tested with Quarto 1.11.9:** HTML, Typst PDF, and reveal.js, through the opt-in
  smoke test (`QUANT_TOOLBOX_QUARTO_SMOKE=1`), with no edits. pptx and docx: tables and text only.
- Tests: golden `.md` and `.qmd` text in default CI. An opt-in render smoke test runs only when
  `quarto` is on `PATH` and an environment flag is set, never in default CI.

- `REPORT_FORMATS` gains `.qmd` (an added value).

**Exit:** golden `.qmd` tests pass in default CI, and the opt-in smoke test renders a tear sheet's
`.qmd` with Quarto 1.11.9 (Pandoc 3.10) to HTML, Typst PDF, and reveal.js with no edits. The pptx
and docx spike is run with the same Quarto. The supported formats and the tested Quarto version
are written down.

### Documentation, in every phase

- A short "Reports" how-to in `packages/quant-toolbox/README.md`: one document, three outputs,
  one `report.toml`.
- One runnable example in `packages/quant-toolbox/examples/` that writes the report, the deck,
  and the `.qmd` from synthetic data. Be precise about optional extras: NumPy alone is sufficient
  for a table-only document, but static HTML charts require the existing `charts` extra and PDF
  output requires `pdf`. Either keep the NumPy-only example table-only or show the extras needed
  for the richer charted example.

## Size guardrails

- No new dependency, required or optional. R3 uses the existing `charts` extra.
- One options class and one new block type in total. A proposal for a second block type has to
  show why an option on an existing one will not do.
- No JavaScript in static output, slides and tabs included. Interactive output adds nothing
  beyond plotly.js, one copy a page.
- `CHART_MODES` and the existing chart-function signatures change only by an added keyword.
- Each renderer handles a new feature natively, or through `flatten`. There is no per-format
  special case in section code.

## Decisions

Settled at the final review on 2026-12-05, on the recommended answers:

1. **Tiles: `TableBlock.display="tiles"`**, not a separate `MetricsBlock`. A tile table has one row
   of headline values and an optional second row of comparisons. Any other shape is refused when the
   block is built. A comparison is coloured by its sign (gains green, losses red, as `shade` does).
   `shade` keeps its meaning and does not imply tiles.
2. **Configuration: flat TOML through `ReportOptions.load`**, on `data.load_config` once it reads
   typed tuples (see R1). Code can still build or `dataclasses.replace` the options.
3. **Slides: `layout="slides"` on `write_report`**, not a `write_slides`. HTML and PDF draw native
   decks. `.md`, `.json`, and `.xlsx` refuse `layout="slides"`; `.qmd` maps it to `format:
   revealjs`. The other options follow the table under "Where each option applies", so one firm-wide
   `report.toml` works for every format.
4. **PowerPoint and Word: through the Quarto export only.** No `python-pptx`. The R3 spike on Quarto
   1.11.9 decides whether pptx and docx are documented with charts or as tables and text only. HTML,
   Typst PDF, and reveal.js are the outputs the opt-in smoke test covers.
5. **Release: each phase merges to main and ships in the next platform release.** Under [decision
   0039](../decisions/0039-tool-versions-follow-the-release.md), which amends 0027's release of the
   toolbox, Quant Toolbox carries the platform's version in every release, so there is no separate
   toolbox minor. All three phases are additive, so each fits the next patch (a patch may add
   toolbox names, decision 0035); the next is [1.0.3](release-1.0.3.md). The changelog entries go under
   "Unreleased".

**Settled before R1:**

- **Byte identity.** Before R1 changes a renderer, it captures today's output of a fixture document
  (every block type, `as_of`, `sources`, `footer`) in HTML (all three chart modes), Markdown, and
  JSON as golden files. Default options must reproduce them byte for byte. PDF and Excel are checked
  by their existing tests, since their bytes carry timestamps.
- **JSON is the full data view.** `to_dict` writes the new data: `{"type": "group", "arrange", "columns",
  "blocks": [...]}` for a `GroupBlock`, `"display": "tiles"` only when it is not `table`, and
  `"author"` only when it is set. Defaults add no key, so default JSON does not change. Options are
  presentation and never appear in JSON.
- **The footer on slides** is on the last slide only, as it is at the end of a report.

## Not planned

- Running Quarto or Arakawa from the toolbox, or depending on them.
- pyfolio, in any form. It is too heavy, and its numbers already come from empyrical, which the
  toolbox uses ([decision 0010](../decisions/0010-analytics-on-empyrical.md)).
- Interactive sortable or filterable tables, collapsible sections, and multi-page apps. All three
  need script; revisit them if a fund asks.
- Any change to what a section computes. These are layout and output changes only.
