"""The Quant Toolbox tutorial's scripts and the output it quotes, so its doc stays true.

Each chapter of docs/tutorials/toolbox/README.md shows its script's output in text blocks; every
line of those blocks must be in what the script prints today. A line shortened with an ellipsis
holds a path or a time that differs between machines and is not checked.
"""

import re
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "examples" / "toolbox-tutorial"
DOC = ROOT / "docs" / "tutorials" / "toolbox" / "README.md"


def flat(text: str) -> str:
    """Text with its runs of whitespace as one space, as a terminal may wrap it."""
    return " ".join(text.split())


def quoted_lines() -> dict[int, list[str]]:
    """Each chapter's number, and the lines of its text blocks that a run must print."""
    chapters = re.split(r"(?m)^## (\d+)\. ", DOC.read_text(encoding="utf-8"))[1:]
    lines: dict[int, list[str]] = {}
    for number, body in zip(chapters[::2], chapters[1::2], strict=True):
        blocks = re.findall(r"(?ms)^```text\n(.*?)^```", body)
        lines[int(number)] = [
            flat(line) for block in blocks for line in block.splitlines() if line.strip()
        ]
        lines[int(number)] = [line for line in lines[int(number)] if "…" not in line]
    return lines


QUOTED = quoted_lines()


def test_every_chapter_has_a_script_and_quotes_its_output() -> None:
    scripts = sorted(path.name for path in SCRIPTS.glob("[0-9]*_*.py"))
    assert len(scripts) == len(QUOTED) == 10
    assert all(QUOTED.values())


@pytest.mark.parametrize("number", sorted(QUOTED))
def test_the_quoted_output_is_what_the_script_prints(
    number: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    (script,) = SCRIPTS.glob(f"{number}_*.py")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", [str(script), str(tmp_path / "out")])
    runpy.run_path(str(script), run_name="__main__")
    captured = capsys.readouterr()
    logged = "\n".join(record.getMessage() for record in caplog.records)  # the log channel
    printed = flat("\n".join((captured.out, captured.err, logged)))
    missing = [line for line in QUOTED[number] if line not in printed]
    assert missing == [], f"{script.name} no longer prints these lines of the tutorial"
