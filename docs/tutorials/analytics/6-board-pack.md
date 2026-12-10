# 6. The board pack in a minute

**The situation.** It is the end of the quarter. The COO needs the flagship's tear sheet and the
book's risk report for the board. The board wants a PDF it can file, a web page for the investor
portal, and a short deck for the meeting, all in the firm's house style. In many funds this takes
someone two days of copying figures between Excel and PowerPoint, and a figure copied by hand can
be wrong.

**What you will see.** One request to the AI client writes a short Python script with
[Quant Toolbox](../../products/quant-toolbox.md), the library behind the analytics tools. The
script writes five files in a few seconds: a tear sheet as HTML and PDF, a risk report, and a deck
as HTML and PDF. The house style comes from a file the firm owns. New in 1.0.3 are headline tiles,
report options, and slides. The script stays in the firm's hands, so next quarter's pack is one
command.

**Before you start:** do [the setup](README.md#setup-once-about-10-minutes). Unlike tutorials 1
to 5, this one has Claude Code write and run code in the desk folder, so it asks your permission to
write files and run commands.

## Step 1: The house style

The firm's style is a small file, `report.toml`, plus its logo. Copy Harwick Vale's into the desk:

```bash
cp -R "$REPO/examples/analytics-tutorials/brand" "$DESK/"
cat "$DESK/brand/report.toml"
```

```toml
# Harwick Vale Capital's house style for every report Quant Toolbox writes.
# Fictional firm. Each key is a field of quant_toolbox.report.ReportOptions.
accent = "#1f4e5f"
colours = ["#1f4e5f", "#e0a526", "#7a8b99", "#a23b2a"]
font = "Helvetica, Arial, sans-serif"
logo = "harwick-logo.svg"
numbered = true
toc = false
page = "letter"
```

To restyle every report, change this file. To use your own firm's style, change the colours and
the logo. The reference script in step 2 reads `brand/report.toml` from the folder you run it in,
so run it from `$DESK` to use your copy.

## Step 2: Ask for the pack

In Claude Code, in `$DESK`:

> Write board_pack.py in this folder: our quarterly board pack, made with Quant Toolbox (the
> quant_toolbox package; run Python as: uv run --project "$REPO" python). Inputs: $DATA/flagship.csv
> (daily returns of our flagship and its 60/40 benchmark), $DATA/book_assets.csv (daily returns of
> each sleeve) and $DATA/book_weights.csv (today's weight per sleeve). Make (1) the flagship's tear
> sheet against the benchmark, opening with headline tiles, as HTML and PDF; (2) a risk report on
> today's book, sleeves grouped into equity, rates, credit, real assets and diversifiers, as HTML;
> (3) the tear sheet as a slide deck in HTML and PDF. Use our house style in brand/report.toml.
> Write everything into board-pack/, run it, and tell me what it wrote.

In our run, the client read the toolbox's report API, wrote a script of 85 lines, ran it,
and checked the output. That took 36 seconds and 11 turns, and cost $0.37 in model usage. Its
answer listed the five files and the choices it made:

> **Sleeve grouping:** the grouping is my call, and it's the `GROUPS` dict at the top of the
> script. Equity is `us_large`, `us_tech`, `europe`, `japan` and `em`. […] Tell me if you'd file
> any sleeve differently. The script stops and names any sleeve that is missing from the dict.
> **Risk-free rate:** it is 0, because you didn't give one.

A good assistant states its assumptions, and you should review them as you would a junior
analyst's. Your client's script will differ in its details. The reference answer is
[`board_pack.py`](../../../examples/analytics-tutorials/board_pack.py), 98 lines, which you can
run yourself:

```bash
cd "$DESK"
uv run --project "$REPO" python "$REPO/examples/analytics-tutorials/board_pack.py" board-pack
```

```text
wrote board-pack/tear_sheet.html
wrote board-pack/tear_sheet.pdf
wrote board-pack/risk_report.html
wrote board-pack/board_deck.html
wrote board-pack/board_deck.pdf
```

## Step 3: Look at it

Open `board-pack/board_deck.html` in a browser and scroll: one slide per section. Open
`board_deck.pdf`: the same seven slides as landscape pages. What the reference pack holds:

| Section | What it shows |
| --- | --- |
| Title | Fund, benchmark, author, as-of date |
| Headline tiles | Annualized return 10.48%, volatility 10.30%, Sharpe ratio 1.02, Sortino ratio 1.48 |
| Returns by horizon | Last day, MTD, QTD, YTD, 1Y, 3Y, 5Y, and since inception for the fund, the benchmark, and the difference. YTD is 21.48% against 20.69%, and since inception (ITD) 10.48% against 7.42% a year |
| Against the benchmark | Alpha 2.76%, beta 1.02, information ratio 0.80, capture ratios |
| Growth of 1, deepest drawdowns, monthly returns | The COVID drawdown of -24.24%, from 2019-12-26 to 2020-03-23 and recovered by 2020-07-14, and each month's return |

The risk report holds exposure by group (Equity 55%), the contribution of each sleeve to risk
(us_tech 37.79%), VaR and expected shortfall, the stress windows (COVID -18.41%), and a correlation
matrix. These are the figures the client quoted in [tutorial 4](4-what-drives-risk.md). Quant
Toolbox computes both, so a tool call and a board report cannot disagree.

## Step 4: Next quarter

Next quarter, nothing is rebuilt. Add the new returns, run the script, and the pack is current.
Ask the client for changes as you would ask a colleague:

| Ask | What changes |
| --- | --- |
| "Add a contents list and use A4 pages." | Two keys in `report.toml`: `toc = true` and `page = "a4"` |
| "Leave the monthly table out of the deck but keep it in the PDF." | A second `tear_sheet` call for the deck, with its own `sections=`. The reference script writes one tear sheet to both, so changing its `sections=` changes the PDF too |
| "Also write the tear sheet as Quarto, so our team can add commentary." | One more output, `tear_sheet.qmd`, with a `_brand.yml` for the theme. `quarto render` is the firm's own step |

> **What this shows:** the board pack is the firm's own short script, written in a minute,
> readable, and runnable every quarter. The figures are computed by the same library as the
> analytics tools, from the same files, and never copied by hand. The house style is one file
> the firm owns. The AI client did a junior analyst's work in less than a minute, and stated the
> choices a person should review.

Next: [7. Is the best backtest real?](7-is-the-best-one-real.md)
