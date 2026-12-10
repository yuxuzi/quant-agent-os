"""The calls an AI client makes in each Quant Analytics tutorial, made here with no model.

Use it to rehearse, to check what the client reports, or as the fallback when a client or the
network fails during a demonstration. Each call goes through the same platform as `qaos serve`,
reads the same datasets by id, and is recorded the same way, so `qaos runs` lists it too.

    walkthrough performance   # tutorial 1: the flagship against its benchmark
    walkthrough managers      # tutorial 3: two managers, after Calder's file is cleaned and added
    walkthrough risk          # tutorial 4: what drives the book's risk
    walkthrough what-if       # tutorial 4: the same book with less tech and more trend
    walkthrough signal        # tutorial 5: a signal's information and its backtests after costs
    walkthrough study         # tutorial 7: the same search inside a registered study, and its gate

`walkthrough` is the shell function `env.sh` defines; without it, run
`uv run python examples/analytics-tutorials/walkthrough.py SCENARIO` with QUANT_AGENT_OS_HOME set.
"""

from __future__ import annotations

import sys
import warnings
from collections.abc import Callable
from typing import Any

from quant_agent_os.sdk import ToolCallError
from quant_platform import open_platform

FACTORS = ["equity", "rates", "credit", "momentum"]
WHAT_IF = {
    "us_large": 0.20,
    "us_tech": 0.10,
    "europe": 0.08,
    "japan": 0.06,
    "em": 0.05,
    "treasuries": 0.17,
    "ig_credit": 0.12,
    "hy_credit": 0.08,
    "gold": 0.04,
    "trend": 0.10,
}


def pct(value: float | None) -> str:
    """A fraction as a percentage with two decimals, or n/a."""
    return "n/a" if value is None else f"{100 * value:.2f}%"


def num(value: float | None) -> str:
    """A number with two decimals, or n/a."""
    return "n/a" if value is None else f"{value:.2f}"


def show_call(tool: str, **arguments: Any) -> None:
    """Print the call as a client would make it, with references shown as dataset.column."""
    shown = ", ".join(f"{name}={_short(value)}" for name, value in arguments.items())
    print(f"\n> {tool}({shown})")


def _short(value: Any) -> str:
    if isinstance(value, dict) and "dataset" in value:
        return ".".join(str(value[key]) for key in ("dataset", "column") if value.get(key))
    if isinstance(value, dict) and len(value) > 4:
        return "{" + f"{len(value)} weights" + "}"
    return repr(value)


def footer(output: dict[str, Any]) -> None:
    """Print a result's warnings and the fingerprints of the data it read."""
    print("  Warnings: " + ("; ".join(output["warnings"]) or "none"))
    versions = ", ".join(
        f"{name.removeprefix('dataset:')} {digest[:12]}"
        for name, digest in output["data_versions"].items()
    )
    print(f"  Data versions: {versions}")


def call(platform: Any, tool: str, **arguments: Any) -> dict[str, Any]:
    """Show the call, make it through the platform, and return its output."""
    show_call(tool, **arguments)
    output: dict[str, Any] = platform.call(tool, **arguments).result()
    return output


PERFORMANCE_ROWS = [
    ("Annualized return", "annualized_return", pct),
    ("Annualized volatility", "annualized_volatility", pct),
    ("Sharpe ratio", "sharpe_ratio", num),
    ("Max drawdown", "max_drawdown", pct),
    ("Alpha (a year)", "alpha", pct),
    ("Beta", "beta", num),
    ("Information ratio", "information_ratio", num),
    ("Up capture", "up_capture", num),
    ("Down capture", "down_capture", num),
    ("Skewness", "skewness", num),
    ("Excess kurtosis", "excess_kurtosis", num),
    ("Worst period", "worst_period", pct),
    ("Probabilistic Sharpe", "probabilistic_sharpe_ratio", lambda v: f"{v:.3f}"),
]


def print_performance(output: dict[str, Any]) -> None:
    """Print an `analyze_performance` result's metrics and its minimum track record."""
    unit = {252: "daily", 12: "monthly"}.get(output["periods_per_year"], "")
    print(f"  {output['series_id']}: {output['periods']} {unit} returns")
    metrics = output["metrics"]
    for label, key, form in PERFORMANCE_ROWS:
        if key in metrics:
            print(f"  {label:<22}{form(metrics[key]):>9}")
    needed = metrics["minimum_track_record"]
    if needed is not None:
        years = needed / output["periods_per_year"]
        print(f"  Min track record      {needed:>6.0f} {unit} periods ({years:.1f} years) for 95%")
    footer(output)


def performance(platform: Any) -> None:
    """Tutorial 1: the flagship against its benchmark, the benchmark alone, then a 4% rate."""
    print_performance(
        call(
            platform,
            "analyze_performance",
            returns={"dataset": "flagship", "column": "flagship"},
            benchmark={"dataset": "flagship", "column": "benchmark"},
        )
    )
    output = call(
        platform, "analyze_performance", returns={"dataset": "flagship", "column": "benchmark"}
    )
    metrics = output["metrics"]
    print(
        f"  Benchmark alone: return {pct(metrics['annualized_return'])}, Sharpe "
        f"{num(metrics['sharpe_ratio'])}, max drawdown {pct(metrics['max_drawdown'])}"
    )
    print("  Conventions: sharpe_ratio = " + output["conventions"]["sharpe_ratio"])
    output = call(
        platform,
        "analyze_performance",
        returns={"dataset": "flagship", "column": "flagship"},
        risk_free=0.04,
    )
    print(f"  Sharpe ratio at a 4% risk-free rate: {num(output['metrics']['sharpe_ratio'])}")


def print_window(output: dict[str, Any]) -> None:
    """The figures tutorial 3's table compares, over the months the series was given."""
    metrics = output["metrics"]
    print(
        f"  {output['periods']} months: Sharpe {num(metrics['sharpe_ratio'])} (standard error "
        f"{num(metrics['sharpe_standard_error'])}), max drawdown {pct(metrics['max_drawdown'])}, "
        f"skew {num(metrics['skewness'])}, excess kurtosis {num(metrics['excess_kurtosis'])}"
    )
    needed = metrics["minimum_track_record"]
    print(
        f"  Probabilistic Sharpe {metrics['probabilistic_sharpe_ratio']:.3f}, minimum track record "
        + ("n/a" if needed is None else f"{needed:.0f} months")
    )


def managers(platform: Any) -> None:
    """Tutorial 3: Orrin and Calder, each on its own history and against the flagship's months.

    The client in tutorial 3 made only the last three calls; the first two, on each manager's
    whole history, show how much the window changes the figures.
    """
    for dataset, column in (("orrin_returns", "orrin"), ("calder", "calder")):
        print_performance(
            call(platform, "analyze_performance", returns={"dataset": dataset, "column": column})
        )
    for dataset, column in (("orrin_returns", "orrin"), ("calder", "calder")):
        output = call(
            platform,
            "analyze_performance",
            returns={"dataset": dataset, "column": column},
            benchmark={"dataset": "flagship_monthly", "column": "flagship"},
        )
        metrics = output["metrics"]
        print_window(output)
        print(
            f"  Against the flagship: correlation {num(metrics['correlation'])}, beta "
            f"{num(metrics['beta'])}, down capture {num(metrics['down_capture'])}"
        )
        print("  Warnings: " + "; ".join(output["warnings"]))
    flagship = call(
        platform,
        "analyze_performance",
        returns={"dataset": "flagship_monthly", "column": "flagship"},
    )
    print_window(flagship)
    print(f"  Volatility {pct(flagship['metrics']['annualized_volatility'])}")


def print_risk(output: dict[str, Any]) -> None:
    """Print an `analyze_risk` result: volatility, contributions, factors, and stress."""
    print(
        f"  Volatility {pct(output['volatility'])} a year; 95% one-day VaR "
        f"{pct(output['parametric_var'])}; expected shortfall "
        f"{pct(output['parametric_expected_shortfall'])}"
    )
    print(
        f"  Effective positions {num(output['effective_positions'])}; diversification ratio "
        f"{num(output['diversification_ratio'])}"
    )
    print("  Sleeve        weight   share of risk")
    ranked = sorted(
        output["contributions"].items(), key=lambda item: -item[1]["percent_contribution"]
    )
    for name, row in ranked:
        print(f"  {name:<12}{pct(row['weight']):>8}{pct(row['percent_contribution']):>14}")
    if output["factors"]:
        factors = output["factors"]
        exposures = ", ".join(f"{k} {num(v)}" for k, v in factors["exposures"].items())
        shares = ", ".join(f"{k} {pct(v)}" for k, v in factors["variance_shares"].items())
        print(f"  Factor exposures: {exposures}")
        print(f"  Share of variance: {shares}, specific {pct(factors['specific_share'])}")
    print("  Historical stress, these weights over each window:")
    for name, value in (output["historical_stress"] or {}).items():
        print(f"    {name:<30}{pct(value):>9}")
    if output["historical_stress_note"]:
        print(f"  {output['historical_stress_note']}")
    footer(output)


def risk(platform: Any) -> None:
    """Tutorial 4: today's book, its weights read from the risk system's export."""
    print_risk(
        call(
            platform,
            "analyze_risk",
            portfolio_id="harwick-flagship",
            weights_ref={"dataset": "book_weights", "column": "weight"},
            asset_returns={"dataset": "book_assets"},
            factor_returns={"dataset": "book_factors", "columns": FACTORS},
        )
    )


def what_if(platform: Any) -> None:
    """Tutorial 4: six points from tech to trend, as weights the client names."""
    print_risk(
        call(
            platform,
            "analyze_risk",
            portfolio_id="harwick-what-if",
            weights=WHAT_IF,
            asset_returns={"dataset": "book_assets"},
            factor_returns={"dataset": "book_factors", "columns": FACTORS},
        )
    )


def signal(platform: Any) -> None:
    """Tutorial 5: the score's information by horizon, then five backtests."""
    frames = {"signal": {"dataset": "signal_scores"}, "returns": {"dataset": "universe_returns"}}
    output = call(platform, "analyze_signal", **frames)
    print("  Horizon  rank IC  t-stat (Newey-West)  IC IR")
    for row in output["horizons"]:
        print(
            f"  {row['horizon']:>4}d   {row['mean_rank_ic']:>7.4f}  {row['rank_ic_t_stat']:>8.2f}"
            f"             {row['rank_ic_ir']:>5.2f}"
        )
    spread = output["quantile_returns"]
    print(
        f"  Top minus bottom quintile: {100 * spread['spread']:.3f}% a day "
        f"(t {spread['spread_t_stat']:.2f}); signal autocorrelation "
        f"{num(output['signal_autocorrelation'])}"
    )
    footer(output)
    print("\n  Backtest, long the top fifth and short the bottom fifth, traded a day late:")
    print("  Costs   Rebalance  Net return  Sharpe  Max DD   Turnover  Break-even  P(Sharpe>0)")
    variants: list[dict[str, Any]] = [
        {"cost_bps": 0},
        {"cost_bps": 10},
        {"cost_bps": 10, "rebalance": "W"},
        {"cost_bps": 10, "rebalance": "M"},
        {"cost_bps": 10, "rebalance": "Q"},
    ]
    for variant in variants:
        result = platform.call("run_backtest", weighting="long_short", **frames, **variant).result()
        summary, costs = result["summary"], result["costs"]
        print(
            f"  {variant['cost_bps']:>3} bp  {variant.get('rebalance', 'daily'):>9}"
            f"  {pct(summary['annualized_return']):>10}  {num(summary['sharpe_ratio']):>6}"
            f"  {pct(summary['max_drawdown']):>7}  {summary['annual_turnover']:>7.1f}x"
            f"  {costs['break_even_bps']:>7.1f} bp"
            f"  {result['sharpe_inference']['probabilistic_sharpe_ratio']:>11.3f}"
        )
    print(f"  Period: {summary['first_date']} to {summary['last_date']}, {summary['bars']} bars.")


STUDY = "revision-score"
IN_SAMPLE = {"start": "2021-01-04", "end": "2024-06-28"}


def study(platform: Any) -> None:
    """Tutorial 7: the search of tutorial 5 inside a study, one call refused, then the gate."""
    frames = {"signal": {"dataset": "signal_scores"}, "returns": {"dataset": "universe_returns"}}
    tagged = {"weighting": "long_short", "cost_bps": 10, "study": STUDY}
    show_call("run_backtest", **frames, **tagged, start="2021-01-04", end="2025-11-28")
    refused = platform.call(
        "run_backtest", **frames, **tagged, start="2021-01-04", end="2025-11-28"
    )
    print(f"  {refused.status}: {(refused.error or '').removeprefix('ValueError: ')}")

    print(f"\n  Backtests in study {STUDY}, {IN_SAMPLE['start']} to {IN_SAMPLE['end']}, at 10 bp:")
    print("  Rebalance  Net return  Sharpe  Max DD")
    for rebalance in ("daily", "W", "M", "Q"):
        variant = {} if rebalance == "daily" else {"rebalance": rebalance}
        result = platform.call("run_backtest", **frames, **tagged, **IN_SAMPLE, **variant).result()
        summary = result["summary"]
        print(
            f"  {rebalance:>9}  {pct(summary['annualized_return']):>10}"
            f"  {num(summary['sharpe_ratio']):>6}  {pct(summary['max_drawdown']):>7}"
        )

    report = call(platform, "selection_report", study=STUDY)
    trials = report["trials"]
    print(
        f"  Gate: {report['gate']}. Trials counted from the records: {trials['n']} "
        f"({trials['raw_calls']} calls, {trials['failed_calls']} failed)"
    )
    print(f"  Variance of the trials' Sharpe ratios: {num(report['sharpe_variance'])}")
    print(f"  PBO: {num(report['pbo'])} ({report['pbo_note']})")
    print("  Candidate     Rebalance  Sharpe  DSR    Passes  Fails")
    for candidate in report["candidates"]:
        failed = [name for name, ok in candidate["checks"].items() if not ok]
        print(
            f"  {candidate['candidate'][:12]}  "
            f"{candidate['arguments'].get('rebalance', 'daily'):>9}"
            f"  {num(candidate['sharpe_ratio']):>6}  {candidate['confidence']:.3f}"
            f"  {'yes' if candidate['passed'] else 'no':>6}  {', '.join(failed)}"
        )
    for statement in report["statements"]:
        print(f"  {statement}")
    print(f"  Holdout: {report['holdout']['statement']}")


SCENARIOS: dict[str, Callable[[Any], None]] = {
    "performance": performance,
    "managers": managers,
    "risk": risk,
    "what-if": what_if,
    "signal": signal,
    "study": study,
}


def main(argv: list[str]) -> int:
    """Run the scenario named in argv; return the exit code."""
    if len(argv) != 1 or argv[0] not in SCENARIOS:
        print(f"usage: walkthrough {{{','.join(SCENARIOS)}}}", file=sys.stderr)
        return 2
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # no knowledge store: these tutorials need none
        platform = open_platform()
    with platform:
        try:
            SCENARIOS[argv[0]](platform)
        except ToolCallError as failure:
            print(f"  {failure.status}: {failure}\n  Hint: {failure.hint}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
