"""Write every report scenario in every format: `python report_gallery.py OUT_DIR`.

A `Document` scenario is written as HTML (static charts; interactive charts as
``<name>.interactive.html``), Markdown, JSON, PDF, and Excel. A Markdown scenario is written as
``<name>.md``. Each format is tried on its own: an exception is printed for that file and the
gallery goes on.
"""

from __future__ import annotations

import sys
import traceback
from collections.abc import Callable
from functools import partial
from pathlib import Path

from report_scenarios import SCENARIOS

from quant_toolbox.report import Document, write_report

FORMATS = ("html", "md", "json", "pdf", "xlsx")


def _line(path: Path) -> str:
    return f"{path.name:<45} {path.stat().st_size:>10,d} bytes"


def _attempt(label: str, action: Callable[[], Path]) -> None:
    try:
        print(_line(action()))
    except Exception as error:  # the gallery records each failure and keeps going
        print(f"{label:<45} ERROR {type(error).__name__}: {str(error)[:200]}")
        traceback.print_exc(limit=2, file=sys.stdout)


def main(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, build in SCENARIOS.items():
        try:
            built = build()
        except Exception as error:
            print(f"{name:<45} BUILD ERROR {type(error).__name__}: {error}")
            continue
        if isinstance(built, str):
            target = out_dir / f"{name}.md"
            target.write_text(built, encoding="utf-8")
            print(_line(target))
            continue
        document: Document = built
        for suffix in FORMATS:
            path = out_dir / f"{name}.{suffix}"
            _attempt(path.name, partial(write_report, document, path))
        interactive = out_dir / f"{name}.interactive.html"
        _attempt(
            interactive.name,
            partial(write_report, document, interactive, charts="interactive"),
        )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python report_gallery.py OUT_DIR")
    main(Path(sys.argv[1]))
