import sys
from pathlib import Path

ROOT = Path(__file__).parents[2] / "examples" / "mock-funds" / "census"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import census_build  # type: ignore[import-not-found]  # noqa: E402

FUNDS = {spec.slug: spec for spec in census_build.load_funds()}

import datetime as dt  # noqa: E402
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
SIX = ("barnack", "dunsford", "eyam", "orford", "wendens", "zelston")
PROFILES = {
    "performance-report": "quant-apps",
    "fund-dashboard": "quant-apps",
    "risk-monitor": "quant-apps",
    "strategy-backtest": "quant-apps",
    "alpha-research": "quant-apps",
    "quant-lab": "quant-baseline",
}
PR_BENCH = 'benchmark = "benchmark"\n'
EXCEL_EPOCH = dt.date(1899, 12, 30)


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


def _nav_lines(census: Path, slug: str) -> list[str]:
    return (census / slug / f"{slug}_nav.csv").read_text().splitlines()


def _body(census: Path, slug: str) -> list[str]:
    """The NAV file's data rows: from below its header, without a Source line."""
    lines = _nav_lines(census, slug)
    start = next(i for i, line in enumerate(lines) if line.startswith("date,")) + 1
    return [line for line in lines[start:] if not line.lower().startswith("source")]


def _percent(text: str) -> float:
    """A percent text or an accounting negative as a number in percent points."""
    text = text.strip()
    negative = text.startswith("(") and text.endswith(")")
    value = float(text.strip("()").rstrip("%"))
    return -value if negative else value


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


# Barnack: NAV levels, read as returns, crash the report and the dashboard


def test_barnack_nav_levels_crash_the_report_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Bug, high: 'a traceback instead of a message is a bug'. The NAV file holds levels
    (100.9142, 101.8415, ...), so the report reads them as returns and the chart step overflows."""
    _copy(census, "barnack", "nav", tmp_path)
    _perf_config(tmp_path, "barnack_nav.csv", PR_BENCH)

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 1
    # A terminal (CI) renders the traceback with rich, wrapping and colouring it; the words stay.
    plain = " ".join(re.sub(r"\x1b\[[0-9;]*m|[│╭╮╰╯─]", " ", done.stderr).split())
    assert "OverflowError" in plain and "infinity" in plain
    assert not list(tmp_path.glob("reports/*/report.md"))


def test_barnack_nav_levels_crash_the_dashboard_build_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Bug, high: the same overflow in the dashboard's build, with no page written."""
    _copy(census, "barnack", "nav", tmp_path)
    (tmp_path / "config.toml").write_text(
        f'returns = "barnack_nav.csv"\n{PR_BENCH}', encoding="utf-8"
    )

    done = _run(apps["fund-dashboard"], tmp_path, "build")

    assert done.returncode == 1
    # A terminal (CI) renders the traceback with rich, wrapping and colouring it; the words stay.
    plain = " ".join(re.sub(r"\x1b\[[0-9;]*m|[│╭╮╰╯─]", " ", done.stderr).split())
    assert "OverflowError" in plain and "infinity" in plain
    assert not (tmp_path / "dashboard" / "index.html").exists()


@pytest.mark.parametrize("slug", ["barnack", "dunsford"])
@pytest.mark.parametrize("profile", ["alpha-research", "strategy-backtest"])
def test_monthly_and_weekly_prices_are_refused_naming_a_constant_not_a_setting_today(
    apps: dict[str, Path], census: Path, tmp_path: Path, profile: str, slug: str
) -> None:
    """Gap, medium: the refusal says to change PERIODS_PER_YEAR in config.py, the only
    place to do it. Neither config accepts periods_per_year, so the user must edit code or
    resample. Release 1.1: a periods setting is a new application setting."""
    _prices(census, slug, tmp_path)
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")
    command = "study" if profile == "alpha-research" else "backtest"

    done = _run(apps[profile], tmp_path, command)

    assert done.returncode == 1
    line = _last_line(done.stderr)
    assert "runs on 252 bars a year (PERIODS_PER_YEAR in config.py)" in line
    assert "They look monthly, 12 a year." in line or "They look weekly, 52 a year." in line
    assert "Traceback" not in done.stderr

    (tmp_path / "config.toml").write_text(
        'data = "prices.csv"\nperiods_per_year = 12\n', encoding="utf-8"
    )
    again = _run(apps[profile], tmp_path, command)
    assert again.returncode == 1
    assert "unknown keys periods_per_year" in _last_line(again.stderr)


def test_quant_lab_names_a_periods_setting_its_config_refuses_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Bug, medium: quant-lab's refusal says 'Set periods_per_year = 12 (monthly)', but its
    config.toml refuses that key. 1.0.6's P-17 fixed this message for strategy-backtest only;
    the same advice still comes back here. Release 1.0.7: the message changes, no name does."""
    _prices(census, "barnack", tmp_path)
    (tmp_path / "config.toml").write_text('data = "prices.csv"\n', encoding="utf-8")

    done = _run(apps["quant-lab"], tmp_path, "study")

    assert done.returncode == 1
    line = _last_line(done.stderr)
    assert "Set periods_per_year = 12 (monthly), or auto to infer it." in line
    assert "Traceback" not in done.stderr

    (tmp_path / "config.toml").write_text(
        'data = "prices.csv"\nperiods_per_year = 12\n', encoding="utf-8"
    )
    again = _run(apps["quant-lab"], tmp_path, "study")
    assert again.returncode == 1
    assert "unknown keys periods_per_year" in _last_line(again.stderr)


def test_barnack_weights_give_exposures_matching_known_answers(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds: the weights of barnack, a NAV-levels fund, give 100% gross and net."""
    _copy(census, "barnack", "weights", tmp_path)
    (tmp_path / "config.toml").write_text('positions = "barnack_weights.csv"\n', encoding="utf-8")

    done = _run(apps["risk-monitor"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    gross, net = _exposures(tmp_path)
    known = _known(census, "barnack")
    assert gross == pytest.approx(known["gross_exposure"], abs=5e-5)
    assert net == pytest.approx(known["net_exposure"], abs=5e-5)


# Dunsford: percent text, accounting negatives, a Total row


def test_dunsford_percent_text_is_refused_with_the_percent_advice_in_both_reports(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds: 1.0.6's P-1 message reaches the report and the dashboard."""
    _copy(census, "dunsford", "nav", tmp_path)
    _perf_config(tmp_path, "dunsford_nav.csv", PR_BENCH)
    report = _run(apps["performance-report"], tmp_path, "report")
    (tmp_path / "config.toml").write_text(
        f'returns = "dunsford_nav.csv"\n{PR_BENCH}', encoding="utf-8"
    )
    dashboard = _run(apps["fund-dashboard"], tmp_path, "build")

    for done in (report, dashboard):
        assert done.returncode == 1
        assert _last_line(done.stderr).endswith(
            "'0.6089%' is not a number; it is percent text: write it as a number (1.5 for 1.5%), "
            "add a loader for the file, or, in Python, read it with "
            "load_csv(path, percent_text=True)."
        )


def test_dunsford_accounting_negatives_are_refused_without_a_hint_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Gap, medium: once the % is stripped, '(0.6432)' (a negative in parentheses) is refused
    with the bare 'is not a number' and no advice. The percent hint is only for a trailing %.
    Release 1.0.7: _number in data/_tables.py could name the parentheses."""
    body = [line for line in _body(census, "dunsford") if not line.startswith("Total")]
    text = "\n".join(["date,fund,benchmark"] + [line.replace("%", "") for line in body])
    (tmp_path / "dun_no_pct.csv").write_text(text + "\n")
    _perf_config(tmp_path, "dun_no_pct.csv", PR_BENCH + 'returns_unit = "percent"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 1
    assert _last_line(done.stderr).endswith("'(0.6432)' is not a number.")
    assert "parenthes" not in _last_line(done.stderr).lower()
    assert "Traceback" not in done.stderr


def test_dunsford_total_row_is_refused_by_name(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds: 1.0.6's P-2 names the Total row, not the dates."""
    rows = ["date,fund,benchmark"]
    for line in _nav_lines(census, "dunsford")[1:]:
        day, fund, bench = line.split(",")
        rows.append(f"{day},{_percent(fund)},{_percent(bench)}")
    (tmp_path / "dun_total.csv").write_text("\n".join(rows) + "\n")
    _perf_config(tmp_path, "dun_total.csv", PR_BENCH + 'returns_unit = "percent"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 1
    assert _last_line(done.stderr).startswith("'Total' is not a date; if it is a summary row")


def test_dunsford_converted_by_hand_matches_known_answers(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds on the maths: with the parentheses and % converted by hand and Total removed, the
    figures match. The NAV file keeps 4 decimals of percent, so the tolerance is 1e-4."""
    rows = ["date,fund,benchmark"]
    for line in _body(census, "dunsford"):
        if line.startswith("Total"):
            continue
        day, fund, bench = line.split(",")
        rows.append(f"{day},{_percent(fund)},{_percent(bench)}")
    (tmp_path / "dun_clean.csv").write_text("\n".join(rows) + "\n")
    _perf_config(tmp_path, "dun_clean.csv", PR_BENCH + 'returns_unit = "percent"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    row, known = _fund_row(tmp_path), _known(census, "dunsford")
    assert row["Ann. return"] == pytest.approx(known["annualized_return"], abs=1e-4)
    assert row["Ann. vol"] == pytest.approx(known["annualized_volatility"], abs=1e-4)
    assert row["Max drawdown"] == pytest.approx(known["max_drawdown"], abs=1e-4)


# Eyam: Excel serial dates and percent points


def _eyam_iso(census: Path, scale: float = 1.0) -> list[str]:
    """The eyam NAV file with serial dates turned into ISO dates; values scaled by `scale`."""
    rows = ["date,fund,benchmark"]
    for line in _nav_lines(census, "eyam")[1:]:
        serial, fund, bench = line.split(",")
        day = EXCEL_EPOCH + dt.timedelta(days=int(float(serial)))
        rows.append(f"{day},{float(fund) * scale:.6f},{float(bench) * scale:.6f}")
    return rows


def test_eyam_serial_dates_are_misdiagnosed_as_one_row_per_asset_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Bug, medium: the dates are Excel serials (42704 is 2016-11-30), and the refusal says the
    file has 'one row per asset rather than one per date' and tells the user to use
    load_cross_section. Both are wrong: the file has one row per date. Release 1.0.7."""
    _copy(census, "eyam", "nav", tmp_path)
    _perf_config(tmp_path, "eyam_nav.csv", PR_BENCH)

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 1
    line = _last_line(done.stderr)
    assert "the first column holds '42704', not a date" in line
    assert "has one row per asset rather than one per date" in line
    assert "Traceback" not in done.stderr


def test_eyam_iso_dates_with_percent_unit_match_known_answers(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds: once the dates are ISO and returns_unit is percent, the figures match exactly."""
    (tmp_path / "eyam_iso.csv").write_text("\n".join(_eyam_iso(census)) + "\n")
    _perf_config(tmp_path, "eyam_iso.csv", PR_BENCH + 'returns_unit = "percent"\n')

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    row, known = _fund_row(tmp_path), _known(census, "eyam")
    assert row["Ann. return"] == pytest.approx(known["annualized_return"], abs=1e-9)
    assert row["Ann. vol"] == pytest.approx(known["annualized_volatility"], abs=1e-9)


def test_eyam_percent_points_are_refused_when_a_loss_passes_minus_one_percent(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Holds: the -2.139 percent point loss in eyam is refused as 'below -100%', with the unit."""
    (tmp_path / "eyam_iso.csv").write_text("\n".join(_eyam_iso(census)) + "\n")
    _perf_config(tmp_path, "eyam_iso.csv", PR_BENCH)

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 1
    assert _last_line(done.stderr).endswith('set returns_unit = "percent".')


def test_eyam_percent_points_all_within_one_percent_are_read_as_fractions_silently_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Gap, high: the file's values are percent points, all inside -1 to 1 (scaled by 0.4 here),
    so the refusal never fires. The report reads them as fractions and prints an annual return of
    about 90% and a volatility of about 140%, with no note. Release 1.0.7: the unit check could
    name a file whose values are all percent-sized."""
    (tmp_path / "eyam_small.csv").write_text("\n".join(_eyam_iso(census, 0.4)) + "\n")
    _perf_config(tmp_path, "eyam_small.csv", PR_BENCH)

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    row = _fund_row(tmp_path)
    assert row["Ann. return"] > 0.8
    assert row["Ann. vol"] > 1.0
    assert "percent" not in _notes(tmp_path).lower()


# Orford: title lines, and a restated row


def test_orford_title_lines_are_refused_with_a_header_message_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Gap, medium: the NAV file has two title lines above its header. The refusal says it 'needs
    a header with a date column', which the header has; it does not name the title line. Release
    1.0.7: load_csv in data/_tables.py could name the first line that is not the header."""
    _copy(census, "orford", "nav", tmp_path)
    _perf_config(tmp_path, "orford_nav.csv", PR_BENCH)

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 1
    line = _last_line(done.stderr)
    assert line.endswith("orford_nav.csv needs a header with a date column and at least one row.")
    assert "Orford Merger Arbitrage" not in done.stderr
    assert "Traceback" not in done.stderr


def test_orford_restated_row_is_refused_by_date_without_advice_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Gap, low: with the title lines removed, the repeated 2023-06-01 row (the wrong value, then
    the administrator's restatement) is refused as 'not ascending'. The line names the date but
    not which row to keep. Release 1.0.7: the message in the dates check could say so."""
    text = "\n".join(_body(census, "orford"))
    (tmp_path / "orford_clean_header.csv").write_text("date,fund,benchmark\n" + text + "\n")
    _perf_config(tmp_path, "orford_clean_header.csv", PR_BENCH)

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 1
    assert _last_line(done.stderr) == (
        "Dates must be unique and ascending: 2023-06-01 follows 2023-06-01."
    )
    assert "Traceback" not in done.stderr


# Wendens: a reverse split and a ticker change, read through the returns file


def test_wendens_reverse_split_is_advised_as_a_percent_not_a_split_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Gap, medium: 1.0.6's P-8 names a split only for a drop ('is the size of a split (a 2-for-1
    split left unadjusted reads as -50%)'). The 1-for-10 reverse split on WEN002 (+906.89% on
    2022-12-15) gets the percent-among-fractions advice instead. Release 1.0.7: the split rule in
    the report's data notes could cover a rise too. The per-book figures are still computed."""
    _copy(census, "wendens", "returns", tmp_path)
    _perf_config(tmp_path, "wendens_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    notes = _notes(tmp_path)
    assert "WEN002 has 1 return(s) more than 40 robust standard deviations" in notes
    assert "the largest 906.89% on 2022-12-15" in notes
    assert "a value 100 times too large is a percent among fractions" in notes
    assert "split" not in notes.lower()


@pytest.mark.parametrize("slug", SIX)
def test_risk_monitor_exposures_match_known_answers_on_every_fund(
    apps: dict[str, Path], census: Path, tmp_path: Path, slug: str
) -> None:
    """Holds: the weights of all six funds give 100% gross and net, including the reverse-split
    and ticker-change funds, whose weights name the newest id."""
    _copy(census, slug, "weights", tmp_path)
    (tmp_path / "config.toml").write_text(f'positions = "{slug}_weights.csv"\n', encoding="utf-8")

    done = _run(apps["risk-monitor"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    gross, net = _exposures(tmp_path)
    known = _known(census, slug)
    assert gross == pytest.approx(known["gross_exposure"], abs=5e-5)
    assert net == pytest.approx(known["net_exposure"], abs=5e-5)


# Zelston: a ticker chain of two changes, and zeros written for blanks


def test_zelston_ticker_chain_reads_as_four_ids_today(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Gap, medium: ZEL039 changes to ZEL039N and then to ZEL039NN. The notes give four lines,
    two ends and two starts, and never say one asset is behind them. The weights name ZEL039NN.
    Release 1.0.7: the ticker-change note in the report could group a chain. (The zeros written
    for blanks are glenmorris's 1.1c finding, unchanged, and are not repeated here.)"""
    _copy(census, "zelston", "returns", tmp_path)
    _perf_config(tmp_path, "zelston_returns.csv")

    done = _run(apps["performance-report"], tmp_path, "report")

    assert done.returncode == 0, done.stderr
    notes = _notes(tmp_path)
    assert "ZEL039 ends 2023-04-24, before the as-of date." in notes
    assert "ZEL039N starts 2023-04-25, after the file's first date." in notes
    assert "ZEL039N ends 2025-02-10, before the as-of date." in notes
    assert "ZEL039NN starts 2025-02-11, after the file's first date." in notes
    assert "ticker" not in notes.lower() and "same" not in notes.lower()


# Timing: the apps run in seconds, not minutes


def test_the_group_renders_and_runs_within_budget(
    apps: dict[str, Path], census: Path, tmp_path: Path
) -> None:
    """Measured: one report and one risk run each take well under a second; the budget is 30."""
    _copy(census, "wendens", "returns", tmp_path)
    _perf_config(tmp_path, "wendens_returns.csv")
    started = time.perf_counter()
    done = _run(apps["performance-report"], tmp_path, "report")
    seconds = time.perf_counter() - started

    assert done.returncode == 0, done.stderr
    assert seconds < 30, seconds
