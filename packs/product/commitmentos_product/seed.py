"""Seed data: Wayloom, its teams and agents, and its customer Kesar Couriers.

Wayloom builds a route app for delivery teams. Every company, person and number here is made up.
"""

from __future__ import annotations

from typing import Any

from commitmentos.insights import mark_start
from commitmentos.org import AgentSpec, OrgSpec, TeamSpec, apply_org, upsert
from commitmentos.store.base import GraphStore

RELEASE_RIGHT = "release"
NO_PROMISES = ("decision", "handling", "learned", "plan", "note")

ORG = OrgSpec(
    teams=(
        TeamSpec("product", "Product", "product-head", "Product head", "WAYLOOM_PRODUCT_HEAD_TOKEN", {"promise": 50000}),
        TeamSpec("success", "Customer success", "success-head", "Customer success head", "WAYLOOM_SUCCESS_HEAD_TOKEN",
                 {"promise": 50000}),
        # Engineering and Design don't make promises to customers.
        TeamSpec("engineering", "Engineering", "engineering-head", "Engineering head", "WAYLOOM_ENGINEERING_HEAD_TOKEN",
                 kinds=NO_PROMISES),
        TeamSpec("design", "Design", "design-head", "Design head", "WAYLOOM_DESIGN_HEAD_TOKEN", kinds=NO_PROMISES),
        # The core leaves the team called audit out of "before you act": it reads, and never acts.
        TeamSpec("audit", "Founder", "founder", "Founder"),
    ),
    agents=(
        AgentSpec("product-agent", "Product agent", "product", "WAYLOOM_PRODUCT_TOKEN", "The product manager asks it"),
        AgentSpec("engineering-agent", "Engineering agent", "engineering", "WAYLOOM_ENGINEERING_TOKEN",
                  "An engineer asks it, or a release is ready", rights=(RELEASE_RIGHT,)),
        AgentSpec("design-agent", "Design agent", "design", "WAYLOOM_DESIGN_TOKEN", "A designer asks it"),
        AgentSpec("success-agent", "Customer success agent", "success", "WAYLOOM_SUCCESS_TOKEN",
                  "A customer writes or calls"),
        AgentSpec("founder-agent", "Founder's agent", "audit", "WAYLOOM_FOUNDER_TOKEN", "The founder asks it", read_only=True),
    ),
)

CUSTOMER_ID = "cust-kesar"
PROJECT_ID = "prj-dispatch"

# (label, props, the id it is FOR)
SUBJECTS: tuple[tuple[str, dict[str, Any], str | None], ...] = (
    ("Customer", {"id": CUSTOMER_ID, "name": "Kesar Couriers", "about": "Same-day courier in Pune, with 120 vans",
                  "city": "Pune", "contact": {"name": "Leela, dispatch lead", "email": "dispatch@kesar.example"}}, None),
    ("Project", {"id": PROJECT_ID, "name": "Route app for Kesar", "status": "live",
                 "what": "The route app Kesar's drivers and dispatch desk use every day"}, CUSTOMER_ID),
    ("Service", {"id": "svc-orders-api", "name": "Old orders API", "status": "live", "keep_cost": 60000,
                 "what": "Kesar's own order system still sends its orders through it"}, PROJECT_ID),
    ("Release", {"id": "rel-24", "name": "Release 2.4", "number": "2.4", "status": "ready",
                 "what": "Faster map, offline mode, and the old orders API removed",
                 "changes": [{"item": "faster-map", "what": "The map opens in half the time"},
                             {"item": "offline-mode", "what": "Routes stay on the phone without a signal"},
                             {"item": "remove-orders-api", "what": "Removes the old orders API",
                              "retires": "svc-orders-api"}]}, PROJECT_ID),
    ("Bug", {"id": "bug-57", "name": "Bug 57", "number": "57", "status": "open",
             "what": "The driver app freezes when the phone loses its signal"}, PROJECT_ID),
    ("Feature", {"id": "ftr-sign-in", "name": "Driver sign-in", "status": "in design",
                 "what": "How drivers sign in to the app"}, PROJECT_ID),
    ("TestSite", {"id": "site-test", "name": "Test site", "status": "up",
                  "what": "A copy of the app where new work is tried before it goes live"}, PROJECT_ID),
)


def seed(store: GraphStore) -> None:
    """Wayloom's teams, heads, agents and records. The shared memory itself stays empty."""
    with store.transaction() as tx:
        apply_org(tx, ORG)
        mark_start(tx)
        for label, props, target in SUBJECTS:
            upsert(tx, label, props)
            if target:
                tx.link(props["id"], "FOR", target)


def reset(store: GraphStore) -> None:
    """A blank shared memory over Wayloom's records. Refuses a database that holds another company's memory."""
    ours = {a.id for a in ORG.agents}
    with store.transaction() as tx:
        others = [a["id"] for a in tx.find("Agent") if a["id"] not in ours]
    if others:
        raise RuntimeError("This database holds another company's shared memory, so nothing was emptied. "
                           "WAYLOOM_NEO4J_URI must point to Wayloom's own database.")
    store.wipe()
    seed(store)
