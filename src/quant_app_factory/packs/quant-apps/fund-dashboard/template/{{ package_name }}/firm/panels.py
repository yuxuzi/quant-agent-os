"""Your firm's own panels. This file is yours to change.

Add a function that takes the `View` and returns blocks, list it in ``PANELS``, and name it under
``panels`` in ``config.toml``. A panel with a built-in's name replaces it. For example::

    from quant_toolbox.report import Block, Column, TableBlock
    from ..dashboard import View


    def best_and_worst(view: View) -> list[Block]:
        \"\"\"Each book's best and worst period.\"\"\"
        rows = [
            [name, float(view.books.column(name).max()), float(view.books.column(name).min())]
            for name in view.books.columns
        ]
        columns = [Column("Book", "text"), Column("Best"), Column("Worst")]
        return [TableBlock("Best and worst", columns, rows)]


    PANELS = {"best_and_worst": best_and_worst}

A panel can read any file of yours, too: a limits sheet, a risk system's export, or the
results.json of another application's run.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

PANELS: dict[str, Callable[[Any], list[Any]]] = {}
