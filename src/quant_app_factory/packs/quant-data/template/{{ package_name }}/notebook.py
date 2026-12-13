"""The notebooks: each percent-format script in notebooks/ written as a Jupyter notebook (.ipynb).

The percent scripts (``# %%`` cells) are the source: they diff and review like code, and the tests
run them. `write_notebook` converts one to an nbformat 4 notebook with the standard library, so it
needs no notebook group. The notebook group (JupyterLab, ipykernel, jupytext) is for opening the
scripts and the .ipynb files in Jupyter; the kernel is the project's own environment's python3.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .config import Config

NOTEBOOKS = ("01_explore", "02_fix_and_save_rules", "03_compare_versions")
KERNELSPEC = {"name": "python3", "display_name": "Python 3", "language": "python"}
MARKER = "# %%"


class NotebookError(ValueError):
    """A notebook is refused; the message says what to change instead."""


def notebook_folder(config: Config) -> Path:
    """The folder that holds the percent scripts and the notebooks written from them."""
    return config.root / "notebooks"


def names(config: Config) -> list[str]:
    """The names of the percent scripts in notebooks/, sorted."""
    folder = notebook_folder(config)
    if not folder.is_dir():
        return []
    return sorted(path.stem for path in folder.glob("*.py"))


def cells(script: str) -> list[tuple[str, list[str]]]:
    """The cells of a percent script as (kind, lines): markdown for ``# %% [markdown]``, else code.

    The script must begin with a cell marker; text before the first one is refused.
    """
    found: list[tuple[str, list[str]]] = []
    for line in script.splitlines():
        if line.startswith(MARKER):
            found.append(("markdown" if "[markdown]" in line else "code", []))
        elif found:
            found[-1][1].append(line)
        elif line.strip():
            raise NotebookError(
                f"A percent script begins with a {MARKER} cell marker; the line {line!r} "
                "comes before the first one."
            )
    return [(kind, _trimmed(lines)) for kind, lines in found]


def _trimmed(lines: list[str]) -> list[str]:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def _markdown_text(lines: list[str]) -> list[str]:
    """A markdown cell's text: its comment markers ``# `` removed."""
    text = []
    for line in lines:
        if line.startswith("# "):
            text.append(line[2:])
        elif line.strip() == "#":
            text.append("")
        else:
            text.append(line)
    return text


def _source(lines: list[str]) -> list[str]:
    """nbformat's source: a list of lines, each but the last ending in a newline."""
    return [line + "\n" for line in lines[:-1]] + ([lines[-1]] if lines else [])


def to_notebook(name: str, script: str) -> dict[str, Any]:
    """The nbformat 4.5 notebook of a percent script; the same script gives the same notebook."""
    document: list[dict[str, Any]] = []
    for index, (kind, lines) in enumerate(cells(script)):
        cell_id = hashlib.sha256(f"{name}:{index}".encode()).hexdigest()[:12]
        if kind == "markdown":
            document.append(
                {
                    "cell_type": "markdown",
                    "id": cell_id,
                    "metadata": {},
                    "source": _source(_markdown_text(lines)),
                }
            )
        else:
            document.append(
                {
                    "cell_type": "code",
                    "execution_count": None,
                    "id": cell_id,
                    "metadata": {},
                    "outputs": [],
                    "source": _source(lines),
                }
            )
    return {
        "cells": document,
        "metadata": {"kernelspec": dict(KERNELSPEC), "language_info": {"name": "python"}},
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def write_notebook(config: Config, name: str) -> Path:
    """Write notebooks/NAME.ipynb from notebooks/NAME.py; return the path written."""
    if name not in names(config):
        known = ", ".join(names(config)) or "none"
        raise NotebookError(f"No notebook {name!r} in notebooks/; the notebooks are {known}.")
    folder = notebook_folder(config)
    script = (folder / f"{name}.py").read_text("utf-8")
    target = folder / f"{name}.ipynb"
    text = json.dumps(to_notebook(name, script), indent=1, ensure_ascii=False) + "\n"
    target.write_text(text, "utf-8")
    return target
