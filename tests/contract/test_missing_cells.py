"""One reading of a missing value: the platform's datasets and Quant Toolbox's tables agree.

Core cannot import Quant Toolbox (AGENTS.md), so each keeps its own list; this keeps them equal, and
the toolbox's cleaning tools may read more (census scenario SC-10).
"""

from quant_agent_os.data.datasets import MISSING_CELLS
from quant_toolbox.cleaning._cells import MISSING_TOKENS
from quant_toolbox.data._tables import MISSING_CELLS as TOOLBOX_MISSING_CELLS


def test_the_datasets_and_the_toolbox_tables_read_the_same_missing_values() -> None:
    assert MISSING_CELLS == TOOLBOX_MISSING_CELLS


def test_the_cleaning_tools_read_at_least_those() -> None:
    assert MISSING_CELLS <= MISSING_TOKENS
