import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()[:50]}

import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from quant_app_factory import AppFactory, AppSpec, PytemplateUvScaffolder  # noqa: E402

PACKAGE = "fund_app"
EIGHT = (
    "eskerfield",
    "kittering",
    "lowther",
    "marlowe",
    "hartsdown",
    "juniper",
    "kelsall",
    "trevose",
)
SEVEN_CHECKED = ("eskerfield", "kittering", "marlowe", "hartsdown", "kelsall", "lowther", "juniper")
PROFILES = {
    "performance-report": "quant-apps",
    "fund-dashboard": "quant-apps",
    "risk-monitor": "quant-apps",
    "strategy-backtest": "quant-apps",
    "alpha-research": "quant-apps",
    "quant-lab": "quant-baseline",
}


@pytest.fixture(scope="module")
def census(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The eight census funds this group reads, built once."""
    base = tmp_path_factory.mktemp("census")
    for slug in EIGHT:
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


def _fund_row(work: Path) -> dict[str, float]:
    results = json.loads(next(work.glob("reports/*/results.json")).read_text())
    block = next(b for b in results["blocks"] if "Ann. return" in b.get("columns", []))
    row = next(r for r in block["rows"] if r[0] == "fund")
    return dict(zip(block["columns"], row, strict=True))


def _known(census: Path, slug: str) -> dict[str, float]:
    known: dict[str, float] = json.loads((census / slug / "known_answers.json").read_text())
    return known


def _exposures(work: Path) -> tuple[float, float]:
    text = next(work.glob("reports/*/report.md")).read_text()
    match = re.search(r"\| Gross \| Net \|[^\n]*\n\|[^\n]*\n\| (-?[\d.]+)% \| (-?[\d.]+)% \|", text)
    assert match, text[:400]
    return float(match.group(1)) / 100, float(match.group(2)) / 100


def _perf_config(work: Path, returns: str, extra: str = "") -> None:
    (work / "config.toml").write_text(
        f'returns = "{returns}"\nbasis = "net"\n{extra}', encoding="utf-8"
    )


# Performance report: the monthly, quarterly, and daily funds against their known answers


@pytest.mark.parametrize("slug", ["eskerfield", "marlowe", "hartsdown", "kelsall", "lowther"])
def test_performance_report_reproduces_known_answers_at_the_nav_file(
    apps: dict[str, Path], census: Path, tmp_path: Path, slug: str
) -> None:
    """The report's fund row matches the generator's return, volatility, and drawdown exactly."""
    _copy(census, slug, "nav", tmp_path)
    _perf_config(tmp_path, f"{slug}_nav.csv", 'benchmark = "benchmark"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    row, known = _fund_row(tmp_path), _known(census, slug)
    assert row["Ann. return"] == pytest.approx(known["annualized_return"], abs=1e-9)
    assert row["Ann. vol"] == pytest.approx(known["annualized_volatility"], abs=1e-9)
    assert row["Max drawdown"] == pytest.approx(known["max_drawdown"], abs=1e-9)


def test_kittering_calendar_days_are_annualised_on_365_periods(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.5 (P-2): 252 periods put the return 1.80 points high and the vol 6.13 low."""
    _copy(census, "kittering", "nav", tmp_path)
    _perf_config(tmp_path, "kittering_nav.csv", 'benchmark = "benchmark"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    text = next(tmp_path.glob("reports/*/report.md")).read_text()
    assert "365 periods a year (daily, calendar days, inferred from the dates)" in text
    row, known = _fund_row(tmp_path), _known(census, "kittering")
    assert known["periods_per_year"] == 365
    assert row["Ann. return"] == pytest.approx(known["annualized_return"], abs=1e-9)
    assert row["Ann. vol"] == pytest.approx(known["annualized_volatility"], abs=1e-9)


def test_kittering_periods_set_to_365_match_the_known_answers(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """The way out today: periods_per_year = 365 in config.toml, which the README requires."""
    _copy(census, "kittering", "nav", tmp_path)
    _perf_config(tmp_path, "kittering_nav.csv", 'benchmark = "benchmark"\nperiods_per_year = 365\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    row, known = _fund_row(tmp_path), _known(census, "kittering")
    assert row["Ann. return"] == pytest.approx(known["annualized_return"], abs=1e-9)
    assert row["Ann. vol"] == pytest.approx(known["annualized_volatility"], abs=1e-9)


def test_marlowe_plain_monthly_report_names_no_data_issue(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    _copy(census, "marlowe", "nav", tmp_path)
    _perf_config(tmp_path, "marlowe_nav.csv", 'benchmark = "benchmark"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    text = next(tmp_path.glob("reports/*/report.md")).read_text()
    assert "12 periods a year (monthly, inferred from the dates)" in text
    assert "## Data notes" not in text


def test_eskerfield_smoothing_is_named_in_the_data_notes(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.5 (P-5): appraisal smoothing understates volatility, and the report says so."""
    _copy(census, "eskerfield", "nav", tmp_path)
    _perf_config(tmp_path, "eskerfield_nav.csv", 'benchmark = "benchmark"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    text = next(tmp_path.glob("reports/*/report.md")).read_text()
    notes = text.split("## Data notes", 1)[1]
    assert "first-order autocorrelation of 0." in notes and "understate volatility" in notes


# Day-first dates: read since 1.0.5 (P-6), since only day first reads every date


def test_juniper_day_first_nav_is_read_by_the_report(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    _copy(census, "juniper", "nav", tmp_path)
    _perf_config(tmp_path, "juniper_nav.csv", 'benchmark = "benchmark"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    text = next(tmp_path.glob("reports/*/report.md")).read_text()
    assert "252 periods a year (daily, inferred from the dates)" in text
    row, known = _fund_row(tmp_path), _known(census, "juniper")
    assert row["Ann. return"] == pytest.approx(known["annualized_return"], abs=1e-9)
    assert row["Ann. vol"] == pytest.approx(known["annualized_volatility"], abs=1e-9)


def test_juniper_day_first_nav_is_read_by_the_dashboard(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    _copy(census, "juniper", "nav", tmp_path)
    (tmp_path / "config.toml").write_text(
        'returns = "juniper_nav.csv"\nbenchmark = "benchmark"\n', encoding="utf-8"
    )

    done = _run(apps["fund-dashboard"], tmp_path, "build")

    assert done.returncode == 0, done.stderr


def test_juniper_returns_file_is_read_as_252_daily_books(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """The asset-level returns file has ISO dates, so it is read; the nav file is refused."""
    _copy(census, "juniper", "returns", tmp_path)
    _perf_config(tmp_path, "juniper_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    text = next(tmp_path.glob("reports/*/report.md")).read_text()
    assert "252 periods a year (daily, inferred from the dates)" in text


def test_day_first_dates_are_read_with_a_date_format_setting(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.1 (P-6): config.toml documents date_format, and a day-first file reads with it."""
    config = (apps["performance-report"] / "config.toml").read_text(encoding="utf-8")
    loaders = (apps["performance-report"] / PACKAGE / "firm" / "loaders.py").read_text("utf-8")

    assert "date_format" in [line.split("=")[0].strip() for line in config.splitlines()]
    assert "takes priority over the built-in readers for that suffix" in " ".join(loaders.split())

    _copy(census, "juniper", "nav", tmp_path)
    _perf_config(tmp_path, "juniper_nav.csv", 'benchmark = "benchmark"\ndate_format = "%d/%m/%Y"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    text = next(tmp_path.glob("reports/*/report.md")).read_text()
    assert "252 periods a year (daily, inferred from the dates)" in text


# Outlier: a fat finger at 49.5%, under the 50% note, named since 1.0.5 (P-8)


def test_hartsdown_outlier_is_named_in_the_book_report(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """HAR040 has one return of -49.5% (a 100x fat finger) in a 29% vol book."""
    _copy(census, "hartsdown", "returns", tmp_path)
    _perf_config(tmp_path, "hartsdown_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    returns = pd.read_csv(census / "hartsdown" / "hartsdown_returns.csv", index_col=0)
    worst = returns.abs().max()
    assert worst["HAR040"] == pytest.approx(0.495087, abs=1e-6)
    assert worst.drop("HAR040").max() < 0.1
    text = next(tmp_path.glob("reports/*/report.md")).read_text()
    notes = text.split("## Data notes", 1)[1].split("## ", 1)[0] if "## Data notes" in text else ""
    assert "HAR040 has 1 return(s) more than 40 robust standard deviations" in notes
    assert "-49.51% on 2024-11-26 is the size of an unadjusted 2-for-1 split" in notes
    assert "HAR040 |" in text


def test_kelsall_delisting_is_named_in_data_notes_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds: a -100% last asset is named, with the date it ends."""
    _copy(census, "kelsall", "returns", tmp_path)
    _perf_config(tmp_path, "kelsall_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    text = next(tmp_path.glob("reports/*/report.md")).read_text()
    assert "KEL029 has 1 moves beyond 50% in one bar" in text
    assert "KEL029 ends 2025-03-31, before the as-of date" in text


# Weights as a column: no profile takes it (P-10, 1.1); since 1.0.5 the refusal says why (P-11)


def test_trevose_weights_column_is_read_by_risk_monitor_as_one_row_per_asset(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.1 (P-10): a file of asset and weight is one set of weights, held at one date."""
    _copy(census, "trevose", "weights", tmp_path)
    (tmp_path / "config.toml").write_text('positions = "trevose_weights.csv"\n', encoding="utf-8")

    undated = _run(apps["risk-monitor"], tmp_path, "report")
    assert undated.returncode == 1  # no prices and no --as-of: never dated today
    assert "pass --as-of with the date its weights were set" in _last_line(undated.stderr)

    done = _run(apps["risk-monitor"], tmp_path, "report", "--as-of", "2024-12-31")

    assert done.returncode == 0, done.stderr
    assert "TRE000" in next(tmp_path.glob("reports/*/report.md")).read_text()


def test_trevose_weights_column_is_read_by_strategy_backtest_as_one_row_per_asset(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.1 (P-10): the weights are held at every date of the prices."""
    _copy(census, "trevose", "weights", tmp_path)
    _prices(census, "trevose", tmp_path)
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")

    done = _run(
        apps["strategy-backtest"], tmp_path, "backtest", "--weights-file", "trevose_weights.csv"
    )

    assert done.returncode == 0, done.stderr


# Monthly and quarterly data on a daily application: refused since 1.0.5 (P-12), naming the fix


@pytest.mark.parametrize(
    ("slug", "named"), [("eskerfield", "monthly, 12 a year"), ("kelsall", "quarterly, 4 a year")]
)
def test_monthly_or_quarterly_prices_are_refused_by_a_daily_application(
    apps: dict[str, Path], census: Path, tmp_path: Path, slug: str, named: str
) -> None:
    """Before: a 252-bar lookback on 28 or 121 bars gave "Net Sharpe nan", exit 0, no warning."""
    _prices(census, slug, tmp_path)
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")

    done = _run(apps["strategy-backtest"], tmp_path, "backtest")

    assert done.returncode == 1
    line = _last_line(done.stderr)
    assert f"They look {named}." in line and "runs on 252 bars a year" in line
    assert "Set periods_per_year" not in line  # 1.0.6 (census 1.1c, P-17): no such setting here
    assert "Traceback" not in done.stderr


def test_kelsall_prices_that_end_in_zero_are_refused_naming_the_asset_and_date(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.0.5 (P-13): a price of 0 (a delisting written as zero) is named."""
    returns = pd.read_csv(census / "kelsall" / "kelsall_returns.csv", index_col=0)
    ((1 + returns).cumprod().where(returns.notna())).to_csv(tmp_path / "prices.csv")
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")

    done = _run(apps["strategy-backtest"], tmp_path, "backtest")

    assert done.returncode == 1
    line = _last_line(done.stderr)
    assert line.startswith("Prices must be positive: KEL029 is 0 on 2025-03-31")
    assert "A price of 0 is a total loss" in line
    assert "Traceback" not in done.stderr


def test_returns_file_given_as_prices_is_refused_as_a_file_of_returns(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Fixed in 1.1 (P-14): a file of returns given as data is refused, naming returns."""
    _copy(census, "kittering", "returns", tmp_path)
    (tmp_path / "config.toml").write_text('data = "kittering_returns.csv"\n', encoding="utf-8")

    for profile, args in (
        ("strategy-backtest", ("backtest",)),
        ("alpha-research", ("study",)),
        ("quant-lab", ("study",)),
    ):
        done = _run(apps[profile], tmp_path, *args)
        assert done.returncode == 1, profile
        line = _last_line(done.stderr)
        assert line.startswith("Prices must be positive: KIT"), (profile, line)
        assert "usually mean a file of returns" in line, profile
        assert 'set returns = "kittering_returns.csv" instead' in line, profile


@pytest.mark.parametrize(
    ("profile", "args"),
    [
        ("strategy-backtest", ("backtest",)),
        ("alpha-research", ("study",)),
        ("quant-lab", ("study",)),
    ],
)
def test_returns_file_given_as_returns_is_read_by_each_profile(
    apps: dict[str, Path], census: Path, tmp_path: Path, profile: str, args: tuple[str, ...]
) -> None:
    """Fixed in 1.1 (P-14): returns = "<returns csv>" builds the prices, one row more.

    juniper's returns are business-daily, which every profile runs on; kittering's are calendar
    days, which the daily profiles refuse on their frequency check, as they refuse its prices.
    """
    _copy(census, "juniper", "returns", tmp_path)
    (tmp_path / "config.toml").write_text('returns = "juniper_returns.csv"\n', encoding="utf-8")

    done = _run(apps[profile], tmp_path, *args)

    assert done.returncode == 0, (profile, done.stderr)


def test_returns_and_data_both_set_are_refused_naming_both_keys(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Both keys set is refused, naming data and returns, in every profile that reads returns."""
    _copy(census, "kittering", "returns", tmp_path)
    (tmp_path / "config.toml").write_text(
        'data = "demo"\nreturns = "kittering_returns.csv"\n', encoding="utf-8"
    )

    for profile, args in (
        ("strategy-backtest", ("backtest",)),
        ("alpha-research", ("study",)),
        ("quant-lab", ("study",)),
    ):
        done = _run(apps[profile], tmp_path, *args)
        assert done.returncode == 1, profile
        line = _last_line(done.stderr)
        assert "data" in line and "returns" in line and "not both" in line, (profile, line)


# Signal and quant-lab on the signal fund


def test_alpha_research_refuses_kittering_calendar_day_prices_on_252_bars(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """1.0.6 (census 1.1c, P-18): before, calendar-day prices ran on 252-bar lookbacks."""
    _copy(census, "kittering", "signal", tmp_path)
    _prices(census, "kittering", tmp_path)
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")

    done = _run(apps["alpha-research"], tmp_path, "study", "--signal-file", "kittering_signal.csv")

    assert done.returncode == 1
    line = _last_line(done.stderr)
    assert "The dates are daily on calendar days, 365 a year." in line
    assert "runs on 252 bars a year (PERIODS_PER_YEAR in config.py)" in line


def test_quant_lab_reads_kittering_momentum_that_alpha_research_refuses(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    _prices(census, "kittering", tmp_path)
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")

    alpha = _run(apps["alpha-research"], tmp_path, "study")
    lab = _run(apps["quant-lab"], tmp_path, "study")

    # 1.0.6: alpha-research refuses calendar-day prices on its 252 bars; quant-lab reads them.
    assert alpha.returncode == 1 and "365 a year" in _last_line(alpha.stderr)
    assert lab.returncode == 0, lab.stderr
    assert "Mean rank IC 0.0136 (Newey-West t 1.22)" in lab.stdout


# Risk monitor: exposures against the known answers


@pytest.mark.parametrize("slug", SEVEN_CHECKED)
def test_risk_monitor_exposures_match_known_answers(
    apps: dict[str, Path], census: Path, tmp_path: Path, slug: str
) -> None:
    _copy(census, slug, "weights", tmp_path)
    (tmp_path / "config.toml").write_text(f'positions = "{slug}_weights.csv"\n', encoding="utf-8")

    done = _run(apps["risk-monitor"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    gross, net = _exposures(tmp_path)
    known = _known(census, slug)
    assert gross == pytest.approx(known["gross_exposure"], abs=5e-5)
    assert net == pytest.approx(known["net_exposure"], abs=5e-5)


# Dashboard: the nav file builds; a failure is a message, not a traceback


@pytest.mark.parametrize("slug", ["eskerfield", "kittering", "lowther"])
def test_dashboard_builds_from_the_nav_file(
    apps: dict[str, Path], census: Path, tmp_path: Path, slug: str
) -> None:
    _copy(census, slug, "nav", tmp_path)
    (tmp_path / "config.toml").write_text(
        f'returns = "{slug}_nav.csv"\nbenchmark = "benchmark"\n', encoding="utf-8"
    )

    done = _run(apps["fund-dashboard"], tmp_path, "build")

    assert done.returncode == 0, done.stderr
    assert (tmp_path / "dashboard" / "index.html").is_file()


def test_every_refusal_above_is_a_message_not_a_traceback(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Measured across the refused cases: the stderr has no traceback, only a message."""
    cases = {
        "kittering-returns-as-prices": ("strategy-backtest", "kittering", "returns", "backtest"),
        "kittering-returns-as-prices-lab": ("quant-lab", "kittering", "returns", "study"),
    }
    for name, (profile, slug, suffix, command) in cases.items():
        work = tmp_path / name
        work.mkdir()
        _copy(census, slug, suffix, work)
        (work / "config.toml").write_text(f'data = "{slug}_{suffix}.csv"\n', encoding="utf-8")
        done = _run(apps[profile], work, command)
        assert done.returncode == 1, name
        assert "Traceback" not in done.stderr, name


def test_lowther_400_books_report_within_budget(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Measured: the report over lowther's 400 asset books, timed."""
    _copy(census, "lowther", "returns", tmp_path)
    _perf_config(tmp_path, "lowther_returns.csv")

    started = time.perf_counter()
    done = _run(apps["performance-report"], tmp_path, "report")
    seconds = time.perf_counter() - started

    assert done.returncode == 0, done.stderr
    assert seconds < 30, seconds
