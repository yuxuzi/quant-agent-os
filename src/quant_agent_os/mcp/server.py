"""MCP server transport over stdio (optional extra ``quant-agent-os[mcp]``).

The server only forwards: ``tools/list`` to `tool_definitions` and ``tools/call`` to `call_tool`,
so MCP clients get exactly the executor's validation, permissions, limits, and records
(decision 0002). Input is validated by the executor's pydantic models, not by the SDK, so an
invalid call over MCP fails the same way as a direct call. Tool calls run on a worker thread
to keep the event loop responsive.

stdout carries the protocol, so nothing else may write to it while the server runs.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from quant_agent_os import __version__
from quant_agent_os.mcp.adapters import (
    UI_EXTENSION,
    ResourceReadError,
    call_result,
    call_tool,
    fixed_resources,
    get_prompt,
    prompt_definitions,
    read_resource,
    read_view,
    resource_templates,
    served_resources,
    served_views,
    tool_definitions,
    trace_of,
    view_resources,
)
from quant_agent_os.runs.recorder import RunRecorder
from quant_agent_os.runtime.call import ToolCall
from quant_agent_os.runtime.executor import ToolCallRecord, ToolExecutor
from quant_agent_os.serving import Surface
from quant_agent_os.tools.access import Caller, bind_caller
from quant_agent_os.tools.catalog import (
    PromptArgumentError,
    PromptSpec,
    ResourceSpec,
    ViewSpec,
)

if TYPE_CHECKING:
    from mcp.server.context import ServerRequestContext
    from mcp.server.lowlevel import Server

INSTALL_HINT = "install the quant-agent-os[server] extra"


class MCPUnavailableError(RuntimeError):
    """Raised when the MCP SDK (the ``mcp`` extra) is not installed."""


class AccessDeniedError(PermissionError):
    """Raised by a `Route` hook when the caller may not make a request."""


# Runs a call for one caller, opening an approval request if it waits for one (decision
# 0014); returns the record and, for a new request, its id and the approval page's address.
ApprovalGate = Callable[
    [ToolExecutor, ToolCall, RunRecorder], tuple[ToolCallRecord, tuple[str, str] | None]
]


@dataclass(frozen=True)
class Served:
    """What one request is served: its caller's surface, the recorder for that caller, and
    (over HTTP, with an approval page) the gate that turns a waiting call into a request, and
    who the caller is."""

    surface: Surface
    recorder: RunRecorder | None = None
    approvals: ApprovalGate | None = None
    caller: Caller | None = None


# Called with the transport's request and the scope a request needs ("tools:list" to list,
# "tools:call" to call a tool or read a resource); returns what the caller is served (its
# tenant's surface) or raises `AccessDeniedError`. stdio has no hook: the local user is trusted.
Route = Callable[[Any, str], Served]
FORBIDDEN = -32003  # JSON-RPC server error: authenticated, but not allowed this request


def build_server(
    executor: ToolExecutor | None,
    *,
    name: str,
    instructions: str | None = None,
    recorder: RunRecorder | None = None,
    resources: list[ResourceSpec] | None = None,
    prompts: list[PromptSpec] | None = None,
    views: list[ViewSpec] | None = None,
    route: Route | None = None,
) -> Server[Any]:
    """Return an MCP server whose tools are the executor's allowed tools.

    ``resources`` are served when their tool is; reading one calls that tool. ``prompts`` are
    offered as they are. ``views`` are served when one of their tools is, and reading one returns
    its static page, for clients that show MCP Apps (decision 0036). A server without any of these
    does not advertise them. With a ``recorder``, every tool call and resource read is persisted as
    a one-call run; a view read is not a call. Over HTTP, ``route`` replaces ``executor``,
    ``recorder``, ``resources``, ``prompts``, and ``views``: it checks each request's scope and
    returns its caller's tenant surface and recorder (decision 0013).

    The server speaks MCP 2026-07-28 and, for older clients, the 2025-11-25 handshake and the
    revisions before it (decision 0034). The handlers are the same for both.
    """
    try:
        import anyio
        import mcp_types as types
        from mcp.server.lowlevel import Server
        from mcp.shared.exceptions import MCPError, UrlElicitationRequiredError
    except ImportError as error:
        raise MCPUnavailableError(f"MCP support is not installed; {INSTALL_HINT}.") from error
    static: Served | None = None
    if route is None:
        if executor is None:
            raise ValueError("Give an executor, or a route for each request.")
        surface = Surface(
            executor,
            served_resources(executor, resources or []),
            prompts or [],
            views=served_views(executor, views or []),
        )
        static = Served(surface, recorder)

    def serve(ctx: ServerRequestContext[Any, Any], scope: str) -> Served:
        """Return what this request is served, after checking it against ``scope``."""
        if static is not None:
            return static
        assert route is not None
        try:
            served = route(ctx.request, scope)
        except AccessDeniedError as error:
            raise MCPError(code=FORBIDDEN, message=str(error)) from None
        # Every handler starts here, and each request's handler is its own task.
        bind_caller(served.caller)
        surface = served.surface
        return Served(
            Surface(
                surface.executor,
                served_resources(surface.executor, surface.resources),
                surface.prompts,
                surface.run_store,
                views=served_views(surface.executor, surface.views),
            ),
            served.recorder,
            served.approvals,
            served.caller,
        )

    async def list_tools(ctx: ServerRequestContext[Any, Any], params: Any) -> types.ListToolsResult:
        served = serve(ctx, "tools:list")
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=definition["name"],
                    title=definition["title"],
                    description=definition["description"],
                    inputSchema=definition["inputSchema"],
                    outputSchema=definition["outputSchema"],
                    annotations=types.ToolAnnotations(**definition["annotations"]),
                    _meta=definition["_meta"],
                )
                for definition in tool_definitions(served.surface.executor, served.surface.views)
            ]
        )

    async def handle_call(
        ctx: ServerRequestContext[Any, Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        try:
            served = serve(ctx, "tools:call")
        except MCPError as error:
            # A refused call is a result the client can show, as it has been since 0.1.
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=error.message)], isError=True
            )
        executor = served.surface.executor
        name, arguments = params.name, dict(params.arguments or {})
        trace_id = trace_of(params.meta)
        step = ToolCall(tool=name, arguments=arguments, trace_id=trace_id)
        if served.approvals is not None and served.recorder is not None:
            record, opened = await anyio.to_thread.run_sync(
                served.approvals, executor, step, served.recorder
            )
            if opened is not None:
                request_id, url = opened
                raise UrlElicitationRequiredError(
                    [
                        types.ElicitRequestURLParams(
                            message=f"{name} needs an approver's approval. Open {url}, then "
                            "run the same call again.",
                            url=url,
                            elicitationId=request_id,
                        )
                    ],
                    message=f"Approval needed: open {url}, then run the same call again.",
                )
            result = call_result(executor, record)
        else:
            result = await anyio.to_thread.run_sync(
                functools.partial(
                    call_tool,
                    executor,
                    name,
                    arguments,
                    recorder=served.recorder,
                    trace_id=trace_id,
                )
            )
        return types.CallToolResult(
            content=[
                types.TextContent(type="text", text=item["text"]) for item in result["content"]
            ],
            structuredContent=result.get("structuredContent"),
            isError=result["isError"],
        )

    async def list_resources(
        ctx: ServerRequestContext[Any, Any], params: Any
    ) -> types.ListResourcesResult:
        surface = serve(ctx, "tools:list").surface
        definitions = [
            *fixed_resources(surface.executor, surface.resources),
            *view_resources(surface.views),
        ]
        return types.ListResourcesResult(
            resources=[types.Resource(**definition) for definition in definitions]
        )

    async def list_templates(
        ctx: ServerRequestContext[Any, Any], params: Any
    ) -> types.ListResourceTemplatesResult:
        surface = serve(ctx, "tools:list").surface
        return types.ListResourceTemplatesResult(
            resourceTemplates=[
                types.ResourceTemplate(**definition)
                for definition in resource_templates(surface.executor, surface.resources)
            ]
        )

    async def handle_read(
        ctx: ServerRequestContext[Any, Any], params: types.ReadResourceRequestParams
    ) -> types.ReadResourceResult:
        served = serve(ctx, "tools:call")
        uri = str(params.uri)
        view = read_view(served.surface.views, uri)
        if view is not None:  # a static page: no tool is called, so no run is recorded
            return types.ReadResourceResult(
                contents=[
                    types.TextResourceContents(
                        uri=uri, mimeType=view["mimeType"], text=view["text"]
                    )
                ]
            )
        try:
            contents = await anyio.to_thread.run_sync(
                functools.partial(
                    read_resource,
                    served.surface.executor,
                    served.surface.resources,
                    uri,
                    recorder=served.recorder,
                )
            )
        except ResourceReadError as error:
            raise MCPError(code=types.INVALID_PARAMS, message=str(error)) from None
        return types.ReadResourceResult(
            contents=[
                types.TextResourceContents(
                    uri=uri, mimeType=contents["mimeType"], text=contents["text"]
                )
            ]
        )

    async def list_prompts(
        ctx: ServerRequestContext[Any, Any], params: Any
    ) -> types.ListPromptsResult:
        prompts = serve(ctx, "tools:list").surface.prompts
        return types.ListPromptsResult(
            prompts=[types.Prompt.model_validate(item) for item in prompt_definitions(prompts)]
        )

    async def handle_prompt(
        ctx: ServerRequestContext[Any, Any], params: types.GetPromptRequestParams
    ) -> types.GetPromptResult:
        prompts = serve(ctx, "tools:list").surface.prompts
        try:
            return types.GetPromptResult.model_validate(
                get_prompt(prompts, params.name, params.arguments)
            )
        except PromptArgumentError as error:
            raise MCPError(code=types.INVALID_PARAMS, message=str(error)) from None

    has_resources = route is not None or (
        static is not None and bool(static.surface.resources or static.surface.views)
    )
    has_prompts = route is not None or (static is not None and bool(static.surface.prompts))
    server: Server[Any] = Server(
        name,
        version=__version__,
        instructions=instructions,
        on_list_tools=list_tools,
        on_call_tool=handle_call,
        on_list_resources=list_resources if has_resources else None,
        on_list_resource_templates=list_templates if has_resources else None,
        on_read_resource=handle_read if has_resources else None,
        on_list_prompts=list_prompts if has_prompts else None,
        on_get_prompt=handle_prompt if has_prompts else None,
    )
    # A route serves each caller its own views, so it always says it may show them.
    if route is not None or (static is not None and static.surface.views):
        server.extensions[UI_EXTENSION] = {}
    return server


async def serve_stdio(
    executor: ToolExecutor,
    *,
    name: str,
    instructions: str | None = None,
    recorder: RunRecorder | None = None,
    resources: list[ResourceSpec] | None = None,
    prompts: list[PromptSpec] | None = None,
    views: list[ViewSpec] | None = None,
) -> None:
    """Serve the executor's tools (and any resources, prompts, and views) over stdin and stdout."""
    server = build_server(
        executor,
        name=name,
        instructions=instructions,
        recorder=recorder,
        resources=resources,
        prompts=prompts,
        views=views,
    )
    from mcp.server.stdio import stdio_server

    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def run_stdio(
    executor: ToolExecutor,
    *,
    name: str,
    instructions: str | None = None,
    recorder: RunRecorder | None = None,
    resources: list[ResourceSpec] | None = None,
    prompts: list[PromptSpec] | None = None,
    views: list[ViewSpec] | None = None,
) -> None:
    """Blocking entry point for console commands; raises `MCPUnavailableError` without the extra."""
    try:
        import anyio
    except ImportError as error:
        raise MCPUnavailableError(f"MCP support is not installed; {INSTALL_HINT}.") from error

    anyio.run(
        lambda: serve_stdio(
            executor,
            name=name,
            instructions=instructions,
            recorder=recorder,
            resources=resources,
            prompts=prompts,
            views=views,
        )
    )
