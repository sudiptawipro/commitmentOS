"""Tool search: an agent sees a few tools and looks the others up when it needs them.

Off by default. TOOL_SEARCH=on in the server's .env turns it on for every client; one
client can choose for itself with the header X-Tool-Search: on or off.

When on, the tool list holds memory_check (every agent calls it before it acts),
search_tools and call_tool. FastMCP's own BM25 transform does the ranking. A tool found
this way runs through the same path as any other, so the token, the team's rights and the
rules are checked as before. It changes what a model reads, not what an agent may do.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Annotated, Any

from fastmcp.server.context import Context
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.transforms import GetToolNext
from fastmcp.server.transforms.search import BM25SearchTransform
from fastmcp.tools.base import Tool, ToolResult
from fastmcp.utilities.versions import VersionSpec
from mcp.types import ToolAnnotations

from commitmentos.errors import envelope
from commitmentos.server import refusal_result

HEADER = "x-tool-search"
PINNED = ["memory_check"]
MAX_FOUND = 3


def wanted() -> bool:
    """This request's choice if it made one, otherwise the server's."""
    asked = get_http_headers(include={HEADER}).get(HEADER, "").strip().lower()
    if asked in ("on", "off"):
        return asked == "on"
    return os.environ.get("TOOL_SEARCH", "").strip().lower() == "on"


def _brief(tool: Tool) -> dict[str, Any]:
    """What a model needs to call it. The output schema is left out: it is long and only a client reads it."""
    return {"name": tool.name, "description": tool.description or "", "input_schema": tool.parameters}


class ToolSearch(BM25SearchTransform):
    def __init__(self) -> None:
        super().__init__(max_results=MAX_FOUND, always_visible=PINNED)

    async def transform_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return await super().transform_tools(tools) if wanted() else tools

    async def get_tool(self, name: str, call_next: GetToolNext, *, version: VersionSpec | None = None) -> Tool | None:
        return await super().get_tool(name, call_next, version=version) if wanted() else await call_next(name, version=version)

    def _make_search_tool(self) -> Tool:
        transform = self

        async def search_tools(
            query: Annotated[str, "What you need to do, in a few words, such as 'send an invoice', or a tool's name"],
            ctx: Context = None,  # type: ignore[assignment]
        ) -> dict[str, Any]:
            """Find the tools for a job. Returns the best matches, each with its description and the
            arguments it takes. Then run one with call_tool."""
            tools = await transform._get_visible_tools(ctx)
            exact = [t for t in tools if t.name == query.strip()]  # a tool's own name always finds it
            found = exact or await transform._search(tools, query)
            out: dict[str, Any] = {"ok": True, "count": len(found), "tools": [_brief(t) for t in found]}
            if not found:
                out["note"] = "Nothing matched. Search again in other words, such as the thing you want to read or change."
            return out

        return Tool.from_function(fn=search_tools, name=self._search_tool_name,
                                  annotations=ToolAnnotations(read_only_hint=True))

    def _make_call_tool(self) -> Tool:
        transform = self

        async def call_tool(
            name: Annotated[str, "The tool's name, as search_tools gave it"],
            arguments: Annotated[dict[str, Any] | None, "Its arguments, as its input_schema says"] = None,
            ctx: Context = None,  # type: ignore[assignment]
        ) -> ToolResult:
            """Run a tool that search_tools found. The server checks the call as it checks any other."""
            if name not in {t.name for t in await transform.get_tool_catalog(ctx)}:
                return refusal_result(envelope("NOT_FOUND", f"There is no tool called {name!r}.",
                                               instruction="Find the right one with search_tools, then call it by that name."))
            return await ctx.fastmcp.call_tool(name, arguments or {})

        return Tool.from_function(fn=call_tool, name=self._call_tool_name)
