"""Usage counts for CommitmentOS: how much Ovenly's shared memory is used, never what it says.

The counting happens here, on Ovenly's own server, so no text, name or id leaves it: the answer holds only
numbers, the names of the core's kinds and rules, and the time this memory started."""

from __future__ import annotations

from collections import Counter
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from commitmentos.insights import MEMORY_RULES, started_at
from commitmentos.model import KINDS
from commitmentos.server import CommitmentServer
from commitmentos.store.base import GraphTx


def usage_counts(tx: GraphTx) -> dict[str, Any]:
    """Items ever saved, by kind; stops by rule, as Insights counts them; and approvals waiting now."""
    saved = Counter(c.get("kind") for c in tx.find("Commitment"))
    stopped = Counter(r.get("code") for r in tx.find("Refusal"))
    return {
        "ok": True,
        "since": started_at(tx),
        "saved": {kind: saved[kind] for kind in KINDS},
        "stopped": {code: stopped[code] for code in sorted(MEMORY_RULES) if stopped[code]},
        "waiting": len(tx.find("Approval", status="pending")),
    }


def register_usage(core: CommitmentServer) -> None:
    @core.mcp.custom_route("/data/usage", methods=["GET"])
    async def usage(request: Request) -> JSONResponse:
        def read() -> dict[str, Any]:
            with core.store.transaction() as tx:
                return usage_counts(tx)

        return JSONResponse(await run_in_threadpool(read), headers={"Cache-Control": "no-store"})
