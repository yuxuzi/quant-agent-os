"""The notebooks: each percent-format script in notebooks/ written as a Jupyter notebook (.ipynb).

The percent scripts (``# %%`` cells) are the source: they diff and review like code, and the tests
run them. jupytext writes the ``.ipynb`` beside each one, with the kernel the project's own
environment provides (ipykernel, in the notebook group), so no kernel needs registering by hand.
"""

from __future__ import annotations

from pathlib import Path

from .config import Config

NOTEBOOKS = ("01_explore", "02_fix_and_save_rules", "03_compare_versions")
KERNEL = {"name": "python3", "display_name": "Python 3", "language": "python"}


class NotebookError(ValueError):
    """A notebook is refused; the message says what to install or name instead."""


def notebook_folder(config: Config) -> Path:
    """The folder that holds the percent scripts and the notebooks written from them."""
    return config.root / "notebooks"


def names(config: Config) -> list[str]:
    """The names of the percent scripts in notebooks/, sorted."""
    folder = notebook_folder(config)
    if not folder.is_dir():
        return []
    return sorted(path.stem for path in folder.glob("*.py"))


def write_notebook(config: Config, name: str) -> Path:
    """Write notebooks/NAME.ipynb from notebooks/NAME.py; return the path written."""
    if name not in names(config):
        known = ", ".join(names(config)) or "none"
        raise NotebookError(f"No notebook {name!r} in notebooks/; the notebooks are {known}.")
    try:
        import jupytext
    except ImportError:
        raise NotebookError(
            "jupytext is not installed. `uv sync` installs the notebook group that has it; "
            "`uv sync --no-group notebook` leaves it out, and then no .ipynb can be written."
        ) from None
    folder = notebook_folder(config)
    document = jupytext.read(folder / f"{name}.py", fmt="py:percent")
    document.metadata["kernelspec"] = dict(KERNEL)
    target = folder / f"{name}.ipynb"
    jupytext.write(document, target, fmt="ipynb")
    return target
