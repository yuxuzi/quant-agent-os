"""Analytics tutorial 8, the strategy store: its commands run offline, and its output is quoted.

The test does what the chapter's steps do, in a temporary folder: render the store, copy the
strategy in, make the three edits to store.py, then run the contract test, the card, and the serve
check. Each quoted line in the chapter must be in what the commands print; the pytest timing line is
matched by its prefix. Everything runs from this checkout, with no network.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHAPTER = ROOT / "docs" / "tutorials" / "analytics" / "8-a-strategy-store.md"
SCRIPT = ROOT / "examples" / "analytics-tutorials" / "strategy_store.py"
DATA = ROOT / "examples" / "analytics-tutorials" / "data" / "universe_returns.csv"
STRATEGY = ROOT / "examples" / "analytics-tutorials" / "strategies" / "signal_trend_strategy.py"
PROJECT = "desk-strategies"
PACKAGE = "desk_strategies"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )


def _quoted(section: str) -> list[str]:
    """The lines of the first text block after a heading that names ``section``."""
    text = CHAPTER.read_text("utf-8")
    start = text.index(section)
    block = re.search(r"```text\n(.*?)```", text[start:], re.DOTALL)
    assert block is not None, section
    return [line for line in block.group(1).splitlines() if line]


@pytest.fixture(scope="module")
def store(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The store as the chapter leaves it after step 2: rendered, with the strategy added."""
    home = tmp_path_factory.mktemp("strategy-store")
    rendered = _run("render", str(home))
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    project = home / PROJECT
    package = project / PACKAGE
    (package / "strategies" / STRATEGY.name).write_text(STRATEGY.read_text("utf-8"), "utf-8")
    store_py = package / "store.py"
    text = store_py.read_text("utf-8")
    anchors = [
        "from .strategies import equal_weight, inverse_volatility, minimum_variance, momentum, "
        "risk_parity\n",
        "        risk_parity.STRATEGY,\n    ),\n",
        "BUILDERS: Mapping[str, Builder] = {}\n",
    ]
    for anchor in anchors:
        assert anchor in text, f"the store's template changed: {anchor!r}"
    text = text.replace(anchors[0], anchors[0] + "from .strategies import signal_trend_strategy\n")
    text = text.replace(
        anchors[1],
        "        risk_parity.STRATEGY,\n        signal_trend_strategy.STRATEGY,\n    ),\n",
    )
    text = text.replace(
        anchors[2],
        "BUILDERS: Mapping[str, Builder] = {\n"
        '    "signal_trend": signal_trend_strategy.signals,\n'
        "}\n",
    )
    store_py.write_text(text, "utf-8")
    return project


def test_the_contract_test_passes_for_the_store_with_the_new_strategy(store: Path) -> None:
    done = _run("contract", str(store))

    assert done.returncode == 0, done.stdout[-800:]
    lines = done.stdout.splitlines()
    assert any(line.startswith("6 passed in ") for line in lines), done.stdout[-400:]


def test_the_card_is_written(store: Path) -> None:
    done = _run("card", str(store))

    assert done.returncode == 0, done.stdout + done.stderr
    assert (store / "STRATEGIES.md").exists()
    for line in _quoted("## Step 4"):
        assert line in (done.stdout + done.stderr).splitlines()


def test_serving_prints_what_the_chapter_quotes(store: Path) -> None:
    done = _run("serve", str(store), str(DATA), "signal_trend")

    assert done.returncode == 0, done.stdout + done.stderr
    for line in _quoted("## Step 5"):
        assert line in done.stdout.splitlines(), (line, done.stdout)


def test_the_chapter_names_the_three_store_edits_it_asks_for(store: Path) -> None:
    """The chapter's edits are the ones the test makes: the import, the STORE line, the builder."""
    text = (store / PACKAGE / "store.py").read_text("utf-8")
    assert "from .strategies import signal_trend_strategy" in text
    assert "    signal_trend_strategy.STRATEGY," in text
    assert '"signal_trend": signal_trend_strategy.signals' in text
