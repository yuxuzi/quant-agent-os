"""One call to a registered tool, as every interface hands it to the executor."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    """One call to a registered tool.

    ``trace_id`` is the client's own id for the task this call belongs to, kept on the call's
    record so a client's trace and the run records can be joined. The executor refuses one that
    is not 1 to 128 letters, digits, or ``.``, ``_``, ``:``, ``-``.
    """

    tool: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict)
    trace_id: str | None = None
