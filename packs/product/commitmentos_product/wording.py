"""Wayloom's words where the core's own examples come from Ovenly.

The core's tool descriptions and error hints still name ovens and Nimbus. An agent reads those, and may copy an
example, so this pack swaps the phrases on the way out. Only descriptions and refusals are touched, never what
is saved. When the core lets a pack bring its own examples, this file can go."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.server.transforms import GetToolNext, Transform
from fastmcp.tools.base import Tool, ToolResult
from fastmcp.utilities.versions import VersionSpec

from commitmentos.server import refusal_result

SWAPS: tuple[tuple[str, str], ...] = (
    ('Free installation: {"waives": "installation", "pincode": "560034"}. A credit: {"credit": 10000}',
     'Keeping a service running: {"keeps": "svc-orders-api"}'),
    ("Free installation on the 40-oven order", "The old orders API stays on until 30 June"),
    ("A promise is what Ovenly commits to a customer; Finance and Installation don't make them.",
     "A promise is what Wayloom commits to a customer; Engineering and Design don't make them."),
    ("Leave it out for a promise or a credit: the server works it out from terms", "Leave it out for a promise: the server works it out from terms"),
    ("The server works out a promise's or credit's value from its terms.", "The server works out a promise's value from its terms."),
    ("Promises and credits at or above", "Promises at or above"),
    ("customer, order, invoice or ticket", "customer, project, release, bug, feature, service or test site"),
    ("customer,\n            order, invoice or ticket", "customer,\n            project, release, bug, feature, service or test site"),
    ("customer,\norder, invoice or ticket", "customer,\nproject, release, bug, feature, service or test site"),
    ("Nimbus ops desk, on a call", "Leela, dispatch lead at Kesar Couriers"),
    ("installation is completed", "30 June"),
    ("installation is done", "30 June"),
    ("such as account_hold or commitment_close", "such as pause_test_site or commitment_close"),
    ("such as account_hold", "such as pause_test_site"),
    ("ord-nimbus-40", "prj-dispatch"),
    ("cust-nimbus", "cust-kesar"),
    ("inv-881", "rel-24"),
)


def reword(value: Any) -> Any:
    if isinstance(value, str):
        for old, new in SWAPS:
            value = value.replace(old, new)
        return value
    if isinstance(value, dict):
        return {k: reword(v) for k, v in value.items()}
    if isinstance(value, list):
        return [reword(v) for v in value]
    return value


def _reworded(tool: Tool) -> Tool:
    return tool.model_copy(update={"description": reword(tool.description), "parameters": reword(tool.parameters)})


class OwnWords(Transform):
    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return [_reworded(t) for t in tools]

    async def get_tool(self, name: str, call_next: GetToolNext, *, version: VersionSpec | None = None) -> Tool | None:
        return await call_next(name, version=version)


class OwnHints(Middleware):
    async def on_call_tool(self, context: MiddlewareContext, call_next: Any) -> ToolResult:
        result = await call_next(context)
        env = result.structured_content
        return refusal_result(reword(env)) if result.is_error and isinstance(env, dict) else result
