"""Quant-Agent-OS platform server: every product's toolset behind one MCP server.

`compose` assembles the chosen toolsets' tools, resources, and prompts (`Catalog`), adding the
deterministic `research_report`. `qaos serve` serves them, a firm's own server does so with
`serve_apps` (or `serve_http` and its own catalog), `build_server_app` gives a firm's HTTP app
for testing in process, and `open_platform` opens them from a notebook. `SqlDatasetStore` reads a
firm's SQL databases as datasets (the ``sql`` extra). `MappedDatasetStore` serves the datasets
a mapping file fills from standard tables (decision 0037): `load_mapping` reads and checks the file,
and refuses it with `MappingError`. These load on first use, so importing this package needs no
extra.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from quant_platform.composition import TOOLSETS, Catalog, Toolset, compose
from quant_platform.notebook import NotebookPlatform, open_platform
from quant_platform.report import ReportRequest, ResearchReport, research_report_tool
from quant_platform.serve import build_server_app, serve_apps, serve_http, serve_stdio

if TYPE_CHECKING:
    from quant_platform.mapping import MappedDatasetStore, MappingError, load_mapping
    from quant_platform.sql_store import SqlDatasetStore

__all__ = [
    "TOOLSETS",
    "Catalog",
    "MappedDatasetStore",
    "MappingError",
    "NotebookPlatform",
    "ReportRequest",
    "ResearchReport",
    "SqlDatasetStore",
    "Toolset",
    "build_server_app",
    "compose",
    "load_mapping",
    "open_platform",
    "research_report_tool",
    "serve_apps",
    "serve_http",
    "serve_stdio",
]


_MAPPING = frozenset({"MappedDatasetStore", "MappingError", "load_mapping"})


def __getattr__(name: str) -> Any:
    """Load the SQL and mapping stores on first use: they need Quant Toolbox."""
    if name == "SqlDatasetStore":
        from quant_platform.sql_store import SqlDatasetStore

        return SqlDatasetStore
    if name in _MAPPING:
        from quant_platform import mapping

        return getattr(mapping, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
