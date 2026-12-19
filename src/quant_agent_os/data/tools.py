"""The read-only dataset tool, so a client can find a dataset and its columns before using it."""

from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel, Field

from quant_agent_os import __version__
from quant_agent_os.data.datasets import (
    DatasetError,
    DatasetInfo,
    DatasetStore,
    excel_serial_example,
)
from quant_agent_os.evidence import Evidence
from quant_agent_os.tools import Permission, ResourceSpec, ToolSpec, tool

LISTED_COLUMNS = 20
"""A listing names this many columns of each dataset; one dataset by id names them all."""
UNREADABLE_NAMED = 5
LISTING_BUDGET_SECONDS = 5.0
"""How long a listing reads datasets before it lists the rest by id: half the tool's limit, so a
cold mapped store with many tables still answers."""
"""A listing names this many unreadable datasets, each with its error, and counts the rest."""


class DatasetQuery(BaseModel):
    """Which dataset to describe; every dataset when omitted."""

    dataset_id: str | None = Field(default=None, description="One dataset's id, with all columns")
    prefix: str | None = Field(default=None, description="Only the datasets whose id starts so")


class DatasetList(BaseModel):
    """Datasets with their columns, size, index range, and fingerprint, but not their values."""

    datasets: list[DatasetInfo]
    unread: list[str] = Field(
        default_factory=list,
        description="Ids not read within the listing's time; pass dataset_id to read one",
    )
    warnings: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    data_versions: dict[str, str] = Field(default_factory=dict)


def dataset_tools(store: DatasetStore) -> list[ToolSpec[Any, Any]]:
    """Return `list_datasets` bound to ``store``."""

    @tool(
        name="list_datasets",
        description=(
            "List the datasets analytics tools can read by id, with their rows, dates, and first "
            f"{LISTED_COLUMNS} columns; pass dataset_id for one dataset's every column. Pass a "
            "dataset id and column to a tool instead of copying values."
        ),
        version=__version__,
        permissions=[Permission.READ_LOCAL_DATA],
    )
    def list_datasets(params: DatasetQuery) -> DatasetList:
        ids = [params.dataset_id] if params.dataset_id else store.ids()
        if params.prefix:
            ids = [dataset_id for dataset_id in ids if dataset_id.startswith(params.prefix)]
        unreadable: list[tuple[str, str]] = []
        serial: list[tuple[str, str]] = []
        unread: list[str] = []
        if params.dataset_id:
            dataset = store.get(params.dataset_id)
            infos = [dataset.info()]
            example = excel_serial_example(dataset.index)
            serial = [(dataset.id, example)] if example else []
        else:
            infos, unreadable, serial, unread = _readable(store, ids)
            infos = [
                info.model_copy(update={"columns": info.columns[:LISTED_COLUMNS]}) for info in infos
            ]
        warnings = [] if ids else ["No datasets have been added; see `qaos data add`."]
        if params.prefix and not ids:
            warnings = [f"No dataset id starts with '{params.prefix}'."]
        if unreadable:
            warnings += [
                f"Not listed, since it cannot be read: {error}"
                for _, error in unreadable[:UNREADABLE_NAMED]
            ]
            if len(unreadable) > UNREADABLE_NAMED:
                warnings.append(
                    f"{len(unreadable) - UNREADABLE_NAMED} more datasets cannot be read; pass "
                    "dataset_id for one dataset's error."
                )
        warnings += [
            f"Dataset '{dataset_id}' has dates that look like Excel serial numbers ({example}); "
            "write them as ISO dates (YYYY-MM-DD)."
            for dataset_id, example in serial
        ]
        if unread:
            warnings.append(
                f"{len(unread)} datasets were not read within {LISTING_BUDGET_SECONDS:g} s and are "
                "listed by id only: pass dataset_id to read one. Reading every dataset first (qaos "
                "mapping check, or the store's validate) makes the next listing quick."
            )
        shortened = [info.id for info in infos if len(info.columns) < info.column_count]
        if shortened:
            warnings.append(
                f"{len(shortened)} datasets have more than {LISTED_COLUMNS} columns, of which the "
                "first are listed; pass dataset_id for all of one dataset's columns."
            )
        return DatasetList(
            datasets=infos,
            unread=unread,
            warnings=warnings,
            data_versions={f"dataset:{info.id}": info.fingerprint for info in infos},
        )

    return [list_datasets]


def _readable(
    store: DatasetStore, ids: list[str], budget: float | None = None
) -> tuple[list[DatasetInfo], list[tuple[str, str]], list[tuple[str, str]], list[str]]:
    """Each readable dataset's description, each unreadable one's id and error, each dataset
    whose dates are Excel serial numbers, with an example, and the ids not read in ``budget``.

    One malformed file must not hide every other dataset: a listing names it instead, and a
    tool that reads it refuses with the same error. Once ``budget`` seconds (by default
    `LISTING_BUDGET_SECONDS`) have passed, the rest are listed by id, unread.
    """
    infos: list[DatasetInfo] = []
    unreadable: list[tuple[str, str]] = []
    serial: list[tuple[str, str]] = []
    limit = time.monotonic() + (LISTING_BUDGET_SECONDS if budget is None else budget)
    for at, dataset_id in enumerate(ids):
        if time.monotonic() > limit:
            return infos, unreadable, serial, ids[at:]
        try:
            dataset = store.get(dataset_id)
            info = dataset.info()
        except (DatasetError, OSError) as error:
            unreadable.append((dataset_id, str(error)))
            continue
        infos.append(info)
        example = excel_serial_example(dataset.index)
        if example:
            serial.append((dataset_id, example))
    return infos, unreadable, serial, []


def dataset_resources() -> list[ResourceSpec]:
    """Return the dataset resource, read through `list_datasets`."""
    return [
        ResourceSpec(
            uri_template="qaos://dataset/{dataset_id}",
            name="dataset",
            description="A dataset's columns, rows, index range, and fingerprint.",
            tool="list_datasets",
        )
    ]
