"""Which tools each agent may use, enforced on the server.

On a laptop the console gives each agent its own tools, and the server trusts
that. Online, anyone holding a token can call the server directly, so the
server checks. The lists match agent/commitmentos_agent/panes.json, plus whoami.
An agent that isn't listed here may use nothing.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from fastmcp.server.middleware import Middleware, MiddlewareContext
from starlette.concurrency import run_in_threadpool

from commitmentos.errors import envelope
from commitmentos.insights import record_refusal
from commitmentos.server import CommitmentServer, _bearer, refusal_result

_EVERYONE = {"whoami", "memory_check", "show_memory"}
_COMMITMENTS = {"commitment_record", "commitment_update", "commitment_close", "approval_request"}

TOOLS: dict[str, frozenset[str]] = {
    "sales-agent": frozenset(_EVERYONE | _COMMITMENTS | {"customer_read", "pincode_lookup", "install_area_read"}),
    "support-agent": frozenset(_EVERYONE | _COMMITMENTS | {"customer_read"}),
    "billing-agent": frozenset(_EVERYONE | _COMMITMENTS | {"customer_read", "invoice_send", "account_hold"}),
    "install-agent": frozenset(_EVERYONE | {"commitment_record", "pincode_lookup", "install_area_read",
                                            "install_area_add", "install_area_remove"}),
    # Joins from the portal. account_hold is let through so that the server's own rule, Finance only, refuses it.
    "warranty-agent": frozenset(_EVERYONE | _COMMITMENTS | {"customer_read", "account_hold"}),
    # The auditor sees the writing tools, as on the laptop, and the server's own read-only rule refuses each one.
    "auditor": frozenset(_EVERYONE | _COMMITMENTS | {"customer_read"}),
}


class ToolLimits(Middleware):
    def __init__(self, core: CommitmentServer) -> None:
        self.core = core

    def _allowed(self) -> tuple[Any, frozenset[str]]:
        caller = self.core.identities.agent(_bearer())
        return caller, TOOLS.get(caller.agent_id, frozenset()) if caller else frozenset()

    async def on_list_tools(self, context: MiddlewareContext, call_next: Any) -> Sequence[Any]:
        _, allowed = self._allowed()
        return [tool for tool in await call_next(context) if tool.name in allowed]

    async def on_call_tool(self, context: MiddlewareContext, call_next: Any) -> Any:
        caller, allowed = self._allowed()
        name = context.message.name
        if caller is None:
            return refusal_result(envelope("UNAUTHENTICATED", "This token is not known to the server."))
        if name not in allowed:
            env = envelope("PERMISSION_DENIED_READ_ONLY", f"{caller.name} may not use {name}.",
                           details={"agent": caller.agent_id, "tool": name})
            await run_in_threadpool(record_refusal, self.core.store, caller, name,
                                    dict(context.message.arguments or {}), env)
            return refusal_result(env)
        return await call_next(context)
