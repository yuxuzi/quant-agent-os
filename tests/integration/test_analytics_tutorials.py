"""The Quant Analytics tutorials' data, scripts, and figures, so their docs stay true.

Each tutorial shows `walkthrough` output in text blocks; every line of those blocks must be in what
`walkthrough` prints today. The answers quoted from an AI client are one run's words and are not
checked here. Figures in prose and tables are checked only where a test below names them.
"""

import json
import os
import re
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from quant_platform.cli import app

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / "examples" / "analytics-tutorials"
DATA = FILES / "data"
DOCS = ROOT / "docs" / "tutorials" / "analytics"
SETUP = (
    "flagship",
    "book_assets",
    "book_factors",
    "book_weights",
    "flagship_monthly",
    "orrin_returns",
    "signal_scores",
    "universe_returns",
)


def flat(text: str) -> str:
    """Text with its runs of whitespace as one space, as a terminal may wrap it."""
    return " ".join(text.split())


def qaos(*args: str) -> str:
    result = CliRunner().invoke(app, list(args))
    assert result.exit_code == 0, result.output
    return flat(result.output)


def cleaning(folder: Path, *args: str, exit_code: int = 0) -> str:
    """Run `python -m quant_toolbox.cleaning` in folder, as the tutorial's `cleaning` does.

    `check` exits 1 when it finds an error, as it does on the manager's file; pass that exit code.
    """
    result = subprocess.run(
        [sys.executable, "-m", "quant_toolbox.cleaning", *args],
        cwd=folder,
        capture_output=True,
        text=True,
    )
    assert result.returncode == exit_code, result.stdout + result.stderr
    return result.stdout


def add_setup_data() -> list[str]:
    return [qaos("data", "add", str(DATA / f"{name}.csv"), "--units", "decimal") for name in SETUP]


def clean_calder(inbox: Path) -> Path:
    """Tutorial 2, steps 1 to 4: check, enable keep_last, and fix; return version 1."""
    inbox.mkdir(parents=True, exist_ok=True)
    shutil.copy(DATA / "calder_returns.csv", inbox)
    cleaning(inbox, "check", "calder_returns.csv", "--plan", "calder-plan.json", exit_code=1)
    plan = inbox / "calder-plan.json"
    edited = json.loads(plan.read_text(encoding="utf-8"))
    for step in edited["steps"]:
        step["enabled"] = step["enabled"] or step["op"] == "keep_last"
    plan.write_text(json.dumps(edited), encoding="utf-8")
    cleaning(
        inbox,
        "fix",
        "calder_returns.csv",
        "--into",
        "calder-versions",
        "--plan",
        "calder-plan.json",
    )
    return inbox / "calder-versions" / "v1.csv"


def walkthrough(
    scenario: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> str:
    path = FILES / "walkthrough.py"
    monkeypatch.setattr(sys, "argv", [str(path), scenario])
    with pytest.raises(SystemExit) as finished:
        runpy.run_path(str(path), run_name="__main__")
    output = capsys.readouterr().out
    assert finished.value.code == 0, output
    return output


def shown_blocks(doc: str) -> list[list[str]]:
    """The text blocks of a tutorial that show `walkthrough` output."""
    text = (DOCS / doc).read_text(encoding="utf-8")
    blocks = re.findall(r"(?ms)^```text\n(.*?)^```", text)
    return [
        block.rstrip("\n").split("\n")
        for block in blocks
        if block.startswith(("> analyze", "  Backtest", "> run_backtest", "> selection_report"))
    ]


def assert_shown(doc: str, output: str) -> None:
    blocks = shown_blocks(doc)
    assert blocks, f"{doc} shows no walkthrough output"
    printed = set(output.splitlines())
    for block in blocks:
        missing = [line for line in block if line not in printed]
        assert missing == [], f"{doc} shows lines walkthrough no longer prints"


def test_the_generator_writes_the_committed_files(tmp_path: Path) -> None:
    runpy.run_path(str(FILES / "make_data.py"))["main"](tmp_path)

    written = sorted(path.name for path in tmp_path.iterdir())
    assert written == sorted(path.name for path in DATA.glob("*.csv"))
    for name in written:
        assert (tmp_path / name).read_bytes() == (DATA / name).read_bytes(), name


def test_the_setup_adds_the_datasets_the_readme_shows() -> None:
    added = add_setup_data()
    readme = flat((DOCS / "README.md").read_text(encoding="utf-8"))

    assert len(added) == len(SETUP)
    for shown in (
        "Added dataset flagship: 2064 rows, columns flagship, benchmark (sha256 4378f0117b74e97b).",
        "Added dataset book_weights: 10 rows, columns weight (sha256 5214fb81ebd19ed6).",
    ):
        assert shown in readme
        assert any(shown in line for line in added)


def test_performance_review_shows_what_the_tools_return(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    add_setup_data()

    output = walkthrough("performance", monkeypatch, capsys)

    assert_shown("1-performance-review.md", output)
    assert "Annualized return        10.48%" in output  # the README's check
    assert "Sharpe ratio at a 4% risk-free rate: 0.63" in output  # step 3's follow-up


def test_the_managers_file_is_refused_then_cleaned_as_shown(tmp_path: Path) -> None:
    doc = flat((DOCS / "2-the-managers-file.md").read_text(encoding="utf-8"))
    for line in (DATA / "calder_returns.csv").read_text(encoding="utf-8").splitlines()[:4]:
        assert line in doc  # step 1's `head -4`
    file = str(DATA / "calder_returns.csv")
    refused = CliRunner().invoke(app, ["data", "add", file, "--id", "calder"])
    assert refused.exit_code != 0
    message = flat(refused.output).split(": ", 1)[1]  # "Error:" in a terminal, "error:" in a pipe
    assert f"Error: {message}" in doc

    inbox = tmp_path / "inbox"
    inbox.mkdir()
    shutil.copy(DATA / "calder_returns.csv", inbox)
    checked = cleaning(
        inbox, "check", "calder_returns.csv", "--plan", "calder-plan.json", exit_code=1
    )
    for line in checked.splitlines()[:5]:
        assert flat(line) in doc

    version = clean_calder(tmp_path / "again")
    changes = (version.parent / "v1.changes.csv").read_text(encoding="utf-8").splitlines()
    restated = [line for line in changes if line.endswith(",keep_last")]
    for line in (*changes[:3], *restated):
        assert line in doc
    assert len(restated) == 1
    assert flat(qaos("data", "add", str(version), "--id", "calder", "--units", "decimal")) in doc


def test_manager_selection_shows_what_the_tools_return(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    add_setup_data()
    qaos("data", "add", str(clean_calder(tmp_path)), "--id", "calder", "--units", "decimal")

    assert_shown("3-manager-selection.md", walkthrough("managers", monkeypatch, capsys))


def test_risk_and_the_what_if_show_what_the_tools_return(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    add_setup_data()
    doc = (DOCS / "4-what-drives-risk.md").read_text(encoding="utf-8")

    assert_shown("4-what-drives-risk.md", walkthrough("risk", monkeypatch, capsys))
    what_if = walkthrough("what-if", monkeypatch, capsys)
    for figure in ("Volatility 8.69%", "-0.89%", "us_tech       10.00%        26.36%"):
        assert figure in what_if
    for row in ("| Volatility | 10.11% | 8.69% |", "| COVID crash | -18.41% | -15.94% |"):
        assert row in doc
        assert row.split(" | ")[-1].rstrip(" |") in what_if


def test_the_signal_study_shows_what_the_tools_return(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    add_setup_data()

    output = walkthrough("signal", monkeypatch, capsys)

    assert_shown("5-does-the-signal-pay.md", output)
    assert "   10 bp          Q       4.08%    0.69" in output  # the quarterly test the client ran


def test_the_study_refuses_counts_gates_and_opens_its_holdout_once_as_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = flat((DOCS / "7-is-the-best-one-real.md").read_text(encoding="utf-8"))
    contract = FILES / "studies" / "revision-score.toml"
    for name in ("signal_scores", "universe_returns"):
        qaos("data", "add", str(DATA / f"{name}.csv"), "--units", "decimal")
    assert qaos("study", "new", str(contract)) in doc
    assert contract.read_text(encoding="utf-8").strip() in (
        DOCS / "7-is-the-best-one-real.md"
    ).read_text(encoding="utf-8")

    output = walkthrough("study", monkeypatch, capsys)
    assert_shown("7-is-the-best-one-real.md", output)
    assert "  Backtests in study revision-score, 2021-01-04 to 2024-06-28, at 10 bp:" in output

    best = "c1b4e9ff2ac41e92f1ec6ee95c30e8549e0afac90251f4b420da1ce028085636"
    opened = qaos("study", "holdout", "revision-score", "--candidate", best, "--by", "cio")
    assert opened.split(" {")[0] in doc
    again = CliRunner().invoke(app, ["study", "holdout", "revision-score", "--candidate", best])
    assert again.exit_code == 1
    assert "It opens once." in again.output


def test_a_study_registered_after_tutorial_5_sees_its_reads_of_the_holdout(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    add_setup_data()
    walkthrough("signal", monkeypatch, capsys)
    qaos("study", "new", str(FILES / "studies" / "revision-score.toml"))

    shown = json.loads(CliRunner().invoke(app, ["study", "show", "revision-score"]).output)

    assert "holdout_unread_before_receipt" in shown["failed_checks"]
    statement = shown["holdout"]["statement"]
    assert statement.startswith("6 calls through this server read the holdout window before")
    assert statement.split(" (")[0] in (DOCS / "7-is-the-best-one-real.md").read_text(
        encoding="utf-8"
    )


def test_the_board_pack_writes_five_files_with_the_tools_figures(tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    pytest.importorskip("pygal")

    written = runpy.run_path(str(FILES / "board_pack.py"))["main"](tmp_path)

    assert [path.name for path in written] == [
        "tear_sheet.html",
        "tear_sheet.pdf",
        "risk_report.html",
        "board_deck.html",
        "board_deck.pdf",
    ]
    sheet = (tmp_path / "tear_sheet.html").read_text(encoding="utf-8")
    risk = (tmp_path / "risk_report.html").read_text(encoding="utf-8")
    doc = (DOCS / "6-board-pack.md").read_text(encoding="utf-8")
    for figure in ("10.48%", "21.48%", "20.69%", "-24.24%", "2019-12-26"):
        assert figure in sheet and figure in doc
    for figure in ("37.79%", "-18.41%"):
        assert figure in risk and figure in doc


@pytest.mark.skipif(sys.platform == "win32", reason="env.sh is for bash and zsh")
@pytest.mark.parametrize("shell", ["bash", "zsh"])
def test_env_sh_sets_the_folders_and_commands_from_any_folder(tmp_path: Path, shell: str) -> None:
    if shutil.which(shell) is None:
        assert not (shell == "zsh" and sys.platform == "darwin"), "zsh is missing on macOS"
        pytest.skip(f"{shell} is not installed")
    env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"]}
    script = (
        f"source {FILES / 'env.sh'} >/dev/null && "
        'echo "$DESK|$QUANT_AGENT_OS_HOME|$DATA" && type qaos cleaning walkthrough'
    )

    result = subprocess.run(
        [shell, "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True, check=True
    )

    folders = result.stdout.splitlines()[0].split("|")
    assert folders == [
        str(tmp_path / "qaos-analytics" / "desk"),
        str(tmp_path / "qaos-analytics" / "home"),
        str(DATA),
    ]
    assert (tmp_path / "qaos-analytics" / "desk").is_dir()
    assert result.stdout.count("function") == 3
