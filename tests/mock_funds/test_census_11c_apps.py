import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402
from typing import Any  # noqa: E402

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder  # noqa: E402

PACKAGE = "fund_app"
SIX = ("beckhampton", "edgecote", "ickworth", "glenmorris", "carrowmore", "cotterstock")
PROFILES = {
    "performance-report": "quant-apps",
    "fund-dashboard": "quant-apps",
    "risk-monitor": "quant-apps",
    "strategy-backtest": "quant-apps",
    "alpha-research": "quant-apps",
    "quant-lab": "quant-baseline",
}
PR_BENCH = 'benchmark = "benchmark"\n'


@pytest.fixture(scope="module")
def census(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The six census funds this group reads, built once."""
    base = tmp_path_factory.mktemp("census")
    for slug in SIX:
        census_build.build_fund(FUNDS[slug], base)
    return base


@pytest.fixture(scope="module")
def apps(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Each profile this group runs, rendered offline once."""
    base = tmp_path_factory.mktemp("apps")
    projects: dict[str, Path] = {}
    for profile, template in PROFILES.items():
        out = base / profile
        out.mkdir()
        spec = AppSpec.model_validate(
            {
                "name": "fund-app",
                "template": template,
                "profile": profile,
                "description": "A fund application",
                "output_dir": str(out),
            }
        )
        report = AppFactory(PytemplateUvScaffolder()).create(spec, run_checks=False)
        projects[profile] = Path(report.project_path)
    return projects


def _run(project: Path, work: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(project)}
    return subprocess.run(
        [sys.executable, "-c", f"from {PACKAGE}.cli import app; app()", *args],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _last_line(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _copy(census: Path, slug: str, suffix: str, work: Path) -> str:
    name = f"{slug}_{suffix}.csv"
    (work / name).write_bytes((census / slug / name).read_bytes())
    return name


def _prices(census: Path, slug: str, work: Path) -> None:
    """A price file built from the fund's returns: a stopped asset's prices end, as a file would."""
    returns = pd.read_csv(census / slug / f"{slug}_returns.csv", index_col=0)
    stopped = (returns <= -1).cumsum() > 0
    prices = (1 + returns).cumprod().where(returns.notna() & ~stopped)
    prices.to_csv(work / "prices.csv")


def _pct_points(census: Path, work: Path) -> str:
    """The beckhampton NAV file as an administrator would send it: percent points, no Total row."""
    lines = (census / "beckhampton" / "beckhampton_nav.csv").read_text().splitlines()
    rows = []
    for line in lines[1:]:
        day, fund, bench = line.split(",")
        if day == "Total":
            continue
        rows.append(f"{day},{float(fund.rstrip('%'))},{float(bench.rstrip('%'))}")
    (work / "beckhampton_pct.csv").write_text("date,fund,benchmark\n" + "\n".join(rows) + "\n")
    return "beckhampton_pct.csv"


def _fund_row(work: Path) -> dict[str, Any]:
    results = json.loads(next(work.glob("reports/*/results.json")).read_text())
    block = next(b for b in results["blocks"] if "Ann. return" in b.get("columns", []))
    row = next((r for r in block["rows"] if r[0] == "fund"), None) or block["rows"][0]
    return dict(zip(block["columns"], row, strict=True))


def _known(census: Path, slug: str) -> dict[str, float]:
    known: dict[str, float] = json.loads((census / slug / "known_answers.json").read_text())
    return known


def _report(work: Path) -> str:
    text: str = next(work.glob("reports/*/report.md")).read_text()
    return text


def _notes(work: Path) -> str:
    text = _report(work)
    return text.split("## Data notes", 1)[1].split("\n## ", 1)[0] if "## Data notes" in text else ""


def _exposures(work: Path) -> tuple[float, float]:
    text = _report(work)
    match = re.search(r"\| Gross \| Net \|[^\n]*\n\|[^\n]*\n\| (-?[\d.]+)% \| (-?[\d.]+)% \|", text)
    assert match, text[:400]
    return float(match.group(1)) / 100, float(match.group(2)) / 100


def _perf_config(work: Path, returns: str, extra: str = "") -> None:
    (work / "config.toml").write_text(
        f'returns = "{returns}"\nbasis = "net"\n{extra}', encoding="utf-8"
    )


# Performance report: the monthly and calendar-day navs against their known answers


def test_carrowmore_month_start_nav_keeps_monthly_and_matches_known_answers(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds: month-start dates are still read as monthly, and the figures match exactly."""
    _copy(census, "carrowmore", "nav", tmp_path)
    _perf_config(tmp_path, "carrowmore_nav.csv", PR_BENCH)

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    assert "12 periods a year (monthly, inferred from the dates)" in _report(tmp_path)
    row, known = _fund_row(tmp_path), _known(census, "carrowmore")
    assert row["Ann. return"] == pytest.approx(known["annualized_return"], abs=1e-9)
    assert row["Ann. vol"] == pytest.approx(known["annualized_volatility"], abs=1e-9)
    assert row["Max drawdown"] == pytest.approx(known["max_drawdown"], abs=1e-9)


def test_glenmorris_calendar_day_nav_is_annualised_on_365_and_matches_known_answers(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds: the D365 fund is read as 365 periods, as the P-2 fix requires."""
    _copy(census, "glenmorris", "nav", tmp_path)
    _perf_config(tmp_path, "glenmorris_nav.csv", PR_BENCH)

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    assert "365 periods a year (daily, calendar days, inferred from the dates)" in _report(tmp_path)
    row, known = _fund_row(tmp_path), _known(census, "glenmorris")
    assert row["Ann. return"] == pytest.approx(known["annualized_return"], abs=1e-9)
    assert row["Ann. vol"] == pytest.approx(known["annualized_volatility"], abs=1e-9)


def test_beckhampton_nav_with_percent_signs_removed_reproduces_known_answers(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds on the maths: once a person strips the % and the Total row, the figures match.

    The NAV file keeps 4 decimals of percent, so the tolerance is 1e-4 (a basis point).
    """
    name = _pct_points(census, tmp_path)
    _perf_config(tmp_path, name, PR_BENCH + 'returns_unit = "percent"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    row, known = _fund_row(tmp_path), _known(census, "beckhampton")
    assert row["Ann. return"] == pytest.approx(known["annualized_return"], abs=1e-4)
    assert row["Ann. vol"] == pytest.approx(known["annualized_volatility"], abs=1e-4)


# Percent text and the Total row: refused, with messages that do not name the fix


def test_beckhampton_percent_text_nav_is_refused_and_says_it_is_percent_text(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.6 (P-1): before, "'1.4183%' is not a number." named no fix."""
    _copy(census, "beckhampton", "nav", tmp_path)
    _perf_config(tmp_path, "beckhampton_nav.csv", PR_BENCH)
    first = _run(apps["performance-report"], tmp_path, "report")
    assert first.returncode == 1
    assert _last_line(first.stderr).endswith(
        "'1.4183%' is not a number; it is percent text: write it as a number (1.5 for 1.5%), "
        "add a loader for the file, or, in Python, read it with load_csv(path, percent_text=True)."
    )
    assert "Traceback" not in first.stderr

    (tmp_path / "config.toml").write_text(
        f'returns = "beckhampton_nav.csv"\nreturns_unit = "percent"\n{PR_BENCH}', encoding="utf-8"
    )
    again = _run(apps["performance-report"], tmp_path, "report")
    assert again.returncode == 1
    assert "'1.4183%' is not a number" in _last_line(again.stderr)


def test_edgecote_total_row_is_refused_at_the_row_not_the_dates(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.6 (P-2): before, the refusal said 'Total' is not an ISO date, the wrong fix."""
    _copy(census, "edgecote", "nav", tmp_path)
    _perf_config(tmp_path, "edgecote_nav.csv", PR_BENCH)

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 1
    line = _last_line(done.stderr)
    assert line.startswith("'Total' is not a date; if it is a summary row (a total, an average)")
    assert "ISO date" not in line
    assert "Traceback" not in done.stderr


def test_beckhampton_total_row_is_refused_by_name_once_the_percent_signs_are_gone(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.6 (P-2): before, the same ISO-date advice came back once the % was gone."""
    (tmp_path / "bk_total.csv").write_text(
        (census / "beckhampton" / "beckhampton_nav.csv").read_text().replace("%", "")
    )
    _perf_config(tmp_path, "bk_total.csv", PR_BENCH + 'returns_unit = "percent"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 1
    assert _last_line(done.stderr).startswith("'Total' is not a date; if it is a summary row")


# Dashboard: percent points are read as fractions and the check still says ok


def test_dashboard_has_no_returns_unit_so_a_percent_file_cannot_be_declared_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds as a refusal: the message lists the keys, none of which says percent."""
    _copy(census, "beckhampton", "nav", tmp_path)
    (tmp_path / "config.toml").write_text(
        'returns = "beckhampton_nav.csv"\nreturns_unit = "percent"\n', encoding="utf-8"
    )

    done = _run(apps["fund-dashboard"], tmp_path, "build")

    assert done.returncode == 1
    assert "unknown keys returns_unit" in _last_line(done.stderr)


def test_dashboard_refuses_percent_points_below_minus_100_percent(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.6 (P-4): before, the page showed -1115.12% and check said ok."""
    name = _pct_points(census, tmp_path)
    (tmp_path / "config.toml").write_text(f'returns = "{name}"\n{PR_BENCH}', encoding="utf-8")

    checked = _run(apps["fund-dashboard"], tmp_path, "check")
    built = _run(apps["fund-dashboard"], tmp_path, "build")

    assert checked.returncode == 1
    assert "has a return below -100%; if the returns are in percent" in _last_line(checked.stderr)
    assert "0 of 1 books flagged" not in checked.stdout
    assert built.returncode == 1
    assert not (tmp_path / "dashboard" / "index.html").exists()


def test_the_report_refuses_the_percent_points_file_the_dashboard_reads_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds, the contrast: the report names the value and the setting."""
    name = _pct_points(census, tmp_path)
    _perf_config(tmp_path, name, PR_BENCH)

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 1
    assert 'set returns_unit = "percent"' in _last_line(done.stderr)


# Monthly prices into the strategy: the message names a setting the config refuses


def test_monthly_prices_refusal_says_monthly_12_a_year(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.6 (P-17): before, the refusal named periods_per_year, which config refuses."""
    _prices(census, "carrowmore", tmp_path)
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")

    first = _run(apps["strategy-backtest"], tmp_path, "backtest")

    assert first.returncode == 1
    line = _last_line(first.stderr)
    assert "They look monthly, 12 a year." in line
    assert "Set periods_per_year" not in line
    assert "runs on 252 bars a year (PERIODS_PER_YEAR in config.py)" in line

    (tmp_path / "config.toml").write_text(
        'data = "prices.csv"\nperiods_per_year = 12\n', encoding="utf-8"
    )
    second = _run(apps["strategy-backtest"], tmp_path, "backtest")

    assert second.returncode == 1
    assert "unknown keys periods_per_year" in _last_line(second.stderr)


# Calendar days into the strategy: annualised on 252, silently


def test_glenmorris_calendar_day_prices_are_refused_at_the_strategy_backtest(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.6 (P-18): before, D365 prices ran on 252 bars with no note at all."""
    _prices(census, "glenmorris", tmp_path)
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")

    done = _run(apps["strategy-backtest"], tmp_path, "backtest")

    assert done.returncode == 1
    assert "Traceback" not in done.stderr
    line = _last_line(done.stderr)
    assert "The dates are daily on calendar days, 365 a year." in line
    assert "runs on 252 bars a year (PERIODS_PER_YEAR in config.py)" in line
    assert not list(tmp_path.glob("results/*/returns.csv"))


# Habits the study and the backtest cannot name


def test_ickworth_split_and_ticker_change_are_named_by_the_alpha_study(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.1 (step 6): before, the study ran over the -50.35% bar (ICK001, 2023-06-12) and
    the id change (ICK149 to ICK149N) with no line about either."""
    _prices(census, "ickworth", tmp_path)
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")

    done = _run(apps["alpha-research"], tmp_path, "study")

    assert done.returncode == 0, done.stderr
    assert "Mean rank IC 0.0020, t-stat 1.01" in done.stdout
    said = done.stdout + done.stderr
    assert "ICK001 moves by a factor near a split ratio on 1 date(s), the first on 2023-06-12" in (
        said
    )
    assert "ICK149 ends 2024-02-09 and ICK149N starts 2024-02-12" in said


def test_quant_lab_agrees_with_alpha_research_on_ickworth_prices_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds: the two studies give the same rank IC on the same prices."""
    _prices(census, "ickworth", tmp_path)
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")

    alpha = _run(apps["alpha-research"], tmp_path, "study")
    lab = _run(apps["quant-lab"], tmp_path, "study")

    assert alpha.returncode == 0 and lab.returncode == 0, lab.stderr
    assert "Mean rank IC 0.0020, t-stat 1.01" in alpha.stdout
    assert "Mean rank IC 0.0020 (Newey-West t 1.01)" in lab.stdout


# Data notes: what a report names, and what it does not


def test_ickworth_split_is_named_as_a_split_to_check(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.6 (P-8): before, the -50.35% bar got only the 100x fat-finger advice."""
    _copy(census, "ickworth", "returns", tmp_path)
    _perf_config(tmp_path, "ickworth_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    notes = _notes(tmp_path)
    assert "ICK001 has 1 return(s) more than 40 robust standard deviations" in notes
    assert "-50.35% on 2023-06-12" in notes
    assert (
        "is the size of an unadjusted 2-for-1 split (or 1-for-2 reverse split): "
        "check the corporate actions" in notes
    )


def test_cotterstock_split_is_named_as_a_split_to_check(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.6 (P-9): before, the -49.74% bar got the same fat-finger advice."""
    _copy(census, "cotterstock", "returns", tmp_path)
    _perf_config(tmp_path, "cotterstock_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    notes = _notes(tmp_path)
    assert "COT001 has 1 return(s) more than 40 robust standard deviations" in notes
    assert "-49.74% on 2022-12-09" in notes
    assert (
        "is the size of an unadjusted 2-for-1 split (or 1-for-2 reverse split): "
        "check the corporate actions" in notes
    )


def test_ickworth_ticker_change_reads_as_one_asset_ending_and_another_starting_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Gap, medium: the notes say ICK149 'ends ... before the as-of date' and ICK149N 'starts
    after the file's first date'; nothing says the two are one asset."""
    _copy(census, "ickworth", "returns", tmp_path)
    _perf_config(tmp_path, "ickworth_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    notes = _notes(tmp_path)
    assert "ICK149 -\\> ICK149N: one asset whose identifier changed." in notes
    assert "ticker" not in notes.lower() and "same" not in notes.lower()


def test_cotterstock_ticker_change_reads_as_one_asset_ending_and_another_starting_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Gap, medium: COT034 ends 2023-09-18 and COT034N starts 2023-09-19, named as two assets."""
    _copy(census, "cotterstock", "returns", tmp_path)
    _perf_config(tmp_path, "cotterstock_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    notes = _notes(tmp_path)
    assert "COT034 -\\> COT034N: one asset whose identifier changed." in notes
    assert "ticker" not in notes.lower() and "same" not in notes.lower()


def test_cotterstock_stale_run_of_zeros_is_named_in_the_report(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.1 (step 6): before, COT000 was 0.0 on 104 of 2087 days, and the notes named COT001
    and COT034 only."""
    _copy(census, "cotterstock", "returns", tmp_path)
    returns = pd.read_csv(census / "cotterstock" / "cotterstock_returns.csv", index_col=0)
    assert int((returns["COT000"] == 0).sum()) == 104
    _perf_config(tmp_path, "cotterstock_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    assert "COT000 has 104 zero returns in a row, from 2021-07-30" in _notes(tmp_path)


def test_carrowmore_zeros_are_named_in_the_report(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.1 (step 6): before, CAR000 was 0.0 for 4 periods, and the notes named CAR014 and
    nothing else."""
    _copy(census, "carrowmore", "returns", tmp_path)
    returns = pd.read_csv(census / "carrowmore" / "carrowmore_returns.csv", index_col=0)
    assert int((returns["CAR000"] == 0).sum()) == 4
    _perf_config(tmp_path, "carrowmore_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    notes = _notes(tmp_path)
    assert "CAR014 has 1 moves beyond 50% in one bar" in notes
    assert "CAR000 has 4 exact zeros on dates when the other assets are not zero" in notes


def test_glenmorris_zeros_for_missing_are_named_in_the_report(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.1 (step 6, the quality checks): before, 322 of 15358 cells were 0.0 where the
    fund had no price, and no note said so."""
    _copy(census, "glenmorris", "returns", tmp_path)
    returns = pd.read_csv(census / "glenmorris" / "glenmorris_returns.csv", index_col=0)
    assert int((returns == 0).sum().sum()) == 322
    assert int(returns.isna().sum().sum()) == 0
    _perf_config(tmp_path, "glenmorris_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    notes = _notes(tmp_path)
    assert "GLE000 has 28 exact zeros on dates when the other assets are not zero" in notes
    assert "a missing value written as 0? Blank them." in notes


# Risk monitor: exposures against the known answers, and the new id after a ticker change


@pytest.mark.parametrize("slug", SIX)
def test_risk_monitor_exposures_match_known_answers_on_every_fund(
    apps: dict[str, Path], census: Path, tmp_path: Path, slug: str
) -> None:
    """Holds: the weights files of all six funds give 100% gross and net."""
    _copy(census, slug, "weights", tmp_path)
    (tmp_path / "config.toml").write_text(f'positions = "{slug}_weights.csv"\n', encoding="utf-8")

    done = _run(apps["risk-monitor"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    gross, net = _exposures(tmp_path)
    known = _known(census, slug)
    assert gross == pytest.approx(known["gross_exposure"], abs=5e-5)
    assert net == pytest.approx(known["net_exposure"], abs=5e-5)


def test_ickworth_weights_name_only_the_new_id_and_risk_says_nothing_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Gap, low: the weights carry ICK149N and no ICK149 column; the report has no Data notes."""
    _copy(census, "ickworth", "weights", tmp_path)
    (tmp_path / "config.toml").write_text('positions = "ickworth_weights.csv"\n', encoding="utf-8")

    done = _run(apps["risk-monitor"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    header = (tmp_path / "ickworth_weights.csv").read_text().splitlines()[0].split(",")
    assert "ICK149N" in header and "ICK149" not in header
    assert "## Data notes" not in _report(tmp_path)


# Refusals across the profiles: a message, never a traceback, and timing


def test_every_refusal_in_this_group_is_a_message_not_a_traceback(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Measured across the refused cases: none prints a traceback."""
    cases: dict[str, tuple[str, list[str]]] = {}
    for name, profile, slug, suffix, args in (
        ("bk-pct", "performance-report", "beckhampton", "nav", ["report"]),
        ("ed-total", "performance-report", "edgecote", "nav", ["report"]),
        ("bk-dash", "fund-dashboard", "beckhampton", "nav", ["build"]),
    ):
        work = tmp_path / name
        work.mkdir()
        _copy(census, slug, suffix, work)
        if profile == "performance-report":
            _perf_config(work, f"{slug}_{suffix}.csv", PR_BENCH)
        else:
            (work / "config.toml").write_text(
                f'returns = "{slug}_{suffix}.csv"\n{PR_BENCH}', encoding="utf-8"
            )
        cases[name] = (profile, args)
    for name, (profile, args) in cases.items():
        done = _run(apps[profile], tmp_path / name, *args)
        assert done.returncode == 1, name
        assert "Traceback" not in done.stderr, name


def test_ickworth_150_books_report_within_budget(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Measured: about 6 seconds for 151 books; the budget is 30."""
    _copy(census, "ickworth", "returns", tmp_path)
    _perf_config(tmp_path, "ickworth_returns.csv")

    started = time.perf_counter()
    done = _run(apps["performance-report"], tmp_path, "report")
    seconds = time.perf_counter() - started

    assert done.returncode == 0, done.stderr
    assert seconds < 30, seconds
