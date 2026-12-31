"""Builds the Wayloom server: the CommitmentOS core with the product-team pack."""

from __future__ import annotations

from typing import Any

from commitmentos.insights import customer_data
from commitmentos.org import Identities
from commitmentos.server import CommitmentServer
from commitmentos.store.base import GraphStore
from commitmentos_accounts import decision
from commitmentos_accounts.report import build_report_app, report_facts
from commitmentos_accounts.sheet import register_items
from commitmentos_accounts.usage import register_usage

from commitmentos_product.seed import ORG
from commitmentos_product.tools import PAUSE, register
from commitmentos_product.wording import OwnHints, OwnWords, reword

# What the head reads on a request to take the test site down.
decision.ASK[PAUSE] = "Take the test site down?"
decision.THEN[PAUSE] = ("The test site goes down, against {team}'s plan.", "It stays up. {team}'s plan stays as it is.")
decision.CROSSES.add(PAUSE)


def build_server(store: GraphStore, tokens: dict[str, str] | None = None) -> CommitmentServer:
    core = CommitmentServer(store, Identities(ORG, tokens), name="CommitmentOS (Wayloom)", public_url="http://localhost:8775")
    register(core)
    register_items(core)
    decision.register_decision(core)
    register_usage(core)
    core.mcp.instructions = reword(core.mcp.instructions)
    core.mcp.add_transform(OwnWords())
    core.mcp.add_middleware(OwnHints())

    def memory_app(subject_id: str, approver: Any = None, in_host: bool = False) -> tuple[Any, dict[str, Any]]:
        """The core's own screen is drawn for Ovenly, so Wayloom's show_memory sends the report instead."""
        facts = report_facts(core, subject_id)  # an unknown id is refused here
        with store.transaction() as tx:
            view = customer_data(tx, subject_id, core.affects)
        answered = [a for a in reversed(view["approvals"]) if a["status"] in ("approved", "declined")]
        for row, approval in zip(facts["decided"], answered, strict=True):
            if approval["action"] == PAUSE:
                row["what"] = f"taking the test site down, which goes against: {row['what']}"
        return build_report_app(facts, core.public_url if in_host else ""), view

    core.memory_app = memory_app  # type: ignore[method-assign]
    return core
