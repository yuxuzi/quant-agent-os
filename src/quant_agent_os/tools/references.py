"""Valid data references by construction (1.1 plan, C10): a tool's input schema lists them.

A tool whose inputs name datasets can declare ``references``: the dataset ids, with their columns,
served to the current caller. When its definition is listed, every ``dataset`` property in its
input schema gets those ids as an ``enum``, and every ``column`` property (and each item of a
``columns`` list) the columns of them all, so any client, including one routed to a smaller
model, chooses from valid references instead of guessing them. The executor still checks every
call against the dataset store: the enum guides, it does not authorize.

It fails closed: a dataset the caller is refused is not in the references, the same as a missing
one, and a references function that fails lists nothing. Above `MAX_DATASETS` ids or
`MAX_COLUMNS` columns the enum is left out, never truncated, and clients call ``list_datasets``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

logger = logging.getLogger("quant_agent_os.tools")

MAX_DATASETS = 100
"""The most dataset ids an input schema lists; with more, it lists none."""
MAX_COLUMNS = 300
"""The most distinct column names an input schema lists; with more, it lists none."""

References = Callable[[], Mapping[str, Sequence[str]]]
"""Returns the dataset ids served to the current caller, each with its column names."""


def served_references(references: References) -> Mapping[str, Sequence[str]] | None:
    """Call ``references`` for the current caller; None when it fails, so nothing is listed."""
    try:
        return references()
    except Exception as error:  # fail closed: a schema without enums names no dataset
        logger.warning("Could not list the data references for a tool schema: %s", error)
        return None


def with_references(schema: Any, served: Mapping[str, Sequence[str]]) -> Any:
    """Return ``schema`` with ``served`` dataset ids and columns as enums, within the caps."""
    ids = sorted(served)
    columns = sorted({name for names in served.values() for name in names})
    # No served dataset lists nothing: an empty enum would make every value invalid.
    id_enum = ids if 0 < len(ids) <= MAX_DATASETS else None
    column_enum = columns if id_enum is not None and 0 < len(columns) <= MAX_COLUMNS else None
    return _annotate(schema, id_enum, column_enum)


def _annotate(schema: Any, ids: list[str] | None, columns: list[str] | None) -> Any:
    if isinstance(schema, list):
        return [_annotate(item, ids, columns) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result = {key: _annotate(value, ids, columns) for key, value in schema.items()}
    properties = result.get("properties")
    if isinstance(properties, dict):
        result["properties"] = {
            name: _listed(name, value, ids, columns) for name, value in properties.items()
        }
    return result


def _listed(name: str, schema: Any, ids: list[str] | None, columns: list[str] | None) -> Any:
    if not isinstance(schema, dict):
        return schema
    if name == "dataset" and ids is not None and schema.get("type") == "string":
        return {**schema, "enum": ids}
    if name == "column" and columns is not None and schema.get("type") == "string":
        return {**schema, "enum": columns}
    if name == "columns" and columns is not None:
        return _items_listed(schema, columns)
    return schema


def _items_listed(schema: dict[str, Any], columns: list[str]) -> dict[str, Any]:
    """Return a ``columns`` property whose string items, in any branch, are ``columns``."""
    if schema.get("type") == "array" and isinstance(schema.get("items"), dict):
        items = schema["items"]
        if items.get("type") == "string":
            return {**schema, "items": {**items, "enum": columns}}
        return schema
    if isinstance(schema.get("anyOf"), list):
        return {**schema, "anyOf": [_items_listed(branch, columns) for branch in schema["anyOf"]]}
    return schema
