"""Seed data: Ovenly, its teams and agents, and its customer Nimbus Kitchens.

Every company, person and number here is made up. Running the seed twice gives
the same graph; reset() wipes the graph and the install-area file first.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, UTC
from typing import Any

from commitmentos.commitments import write_event
from commitmentos.insights import mark_start
from commitmentos.org import AgentSpec, OrgSpec, TeamSpec, apply_org, upsert
from commitmentos.store.base import GraphStore, GraphTx

from commitmentos_accounts.install_areas import InstallAreas

ORG = OrgSpec(
    teams=(
        # Sales also looks after the account as a whole; Finance also chases late payments.
        TeamSpec("sales", "Sales", "sales-head", "Sales head", "SALES_HEAD_TOKEN", {"promise": 15000}),
        TeamSpec("support", "Customer care", "support-head", "Customer care head", "SUPPORT_HEAD_TOKEN", {"decision": 10000}),
        # Finance and Installation don't make promises to customers.
        TeamSpec("finance", "Finance", "finance-head", "Finance head", "FINANCE_HEAD_TOKEN",
                 kinds=("decision", "handling", "learned", "plan", "note")),
        TeamSpec("installation", "Installation", "install-lead", "Installation lead", "INSTALL_LEAD_TOKEN",
                 kinds=("handling", "learned", "plan", "note")),
        TeamSpec("audit", "Audit", "audit-lead", "Audit lead"),
    ),
    agents=(
        AgentSpec("sales-agent", "Sales agent", "sales", "SALES_TOKEN", "A sales rep asks it, or a customer's email"),
        AgentSpec("support-agent", "Customer care agent", "support", "SUPPORT_TOKEN", "A customer calls with a problem"),
        AgentSpec("billing-agent", "Finance agent", "finance", "BILLING_TOKEN",
                  "The Monday invoice run, an overdue invoice, or the finance lead", rights=("billing",)),
        AgentSpec(
            "install-agent", "Installation agent", "installation", "INSTALL_TOKEN",
            "The installation lead asks it", rights=("install_areas",),
        ),
        AgentSpec("auditor", "Auditor", "audit", "AUDITOR_TOKEN", "An auditor asks it", read_only=True),
        # Joins during the demo: it has no token until the Agents page makes one, so until then nobody can use it.
        AgentSpec("warranty-agent", "Warranty agent", "support", "WARRANTY_TOKEN", "A customer reports a fault under warranty"),
    ),
)

CUSTOMER_ID = "cust-nimbus"


def _at(day: date, hour: int = 10) -> str:
    return datetime.combine(day, time(hour, 0), tzinfo=UTC).isoformat()


def _subjects(today: date) -> list[tuple[str, dict[str, Any], list[str]]]:
    """(label, props, ids it is FOR)."""
    return [
        (
            "Customer",
            {
                "id": CUSTOMER_ID,
                "name": "Nimbus Kitchens",
                "about": "Cloud-kitchen brand opening new kitchens across Bengaluru",
                "city": "Bengaluru",
                "contact": {"name": "Operations desk", "phone": "+91 80 0000 0101", "email": "ops@nimbus.example"},
                "on_hold": False,
            },
            [],
        ),
        (
            "Order",
            {
                "id": "ord-nimbus-40",
                "name": "40-oven order",
                "what": "40 commercial ovens for new kitchens",
                "value": 2400000,
                "status": "confirmed",
            },
            [CUSTOMER_ID],
        ),
        (
            "Order",
            {
                "id": "ord-nimbus-next",
                "name": "60-oven order",
                "what": "Follow-on order: 60 ovens for 12 more kitchens",
                "value": 4000000,
                "status": "negotiating",
            },
            [CUSTOMER_ID],
        ),
        (
            "Invoice",
            {
                "id": "inv-881",
                "number": "881",
                "what": "Advance, half of the 40-oven order",
                "lines": [{"item": "advance", "what": "50% advance on 40 ovens", "amount": 1200000}],
                "status": "sent",
                "sent_lines": [{"item": "advance", "what": "50% advance on 40 ovens", "amount": 1200000}],
                "sent_total": 1200000,
                "paid": False,
                "due": (today - timedelta(days=6)).isoformat(),
            },
            ["ord-nimbus-40"],
        ),
        (
            "Invoice",
            {
                "id": "inv-902",
                "number": "902",
                "what": "Balance on the 40-oven order",
                "lines": [
                    {"item": "ovens", "what": "40 commercial ovens, balance 50%", "amount": 1200000},
                    {"item": "installation", "what": "Installation at the new kitchens", "amount": 15000},
                ],
                "status": "draft",
                "run": "Monday invoice run",
                "paid": False,
                "due": (today + timedelta(days=30)).isoformat(),
            },
            ["ord-nimbus-40"],
        ),
        (
            "Ticket",
            {
                "id": "tkt-311",
                "number": "311",
                "what": "6 ovens arrived 9 days late for the Koramangala kitchen",
                "status": "open",
                "opened": _at(today - timedelta(days=4), 9),
            },
            ["ord-nimbus-40"],
        ),
    ]


def _commitments(today: date) -> list[dict[str, Any]]:
    """What the agents already know when the demo starts."""
    return [
        {
            "id": "c-seed-handling-311",
            "kind": "handling",
            "what": "Customer care is handling the late-delivery complaint",
            "since": _at(today - timedelta(days=4), 9),
            "made_by": "support-agent",
            "owner": "support",
            "about": ["tkt-311"],
            "created_at": _at(today - timedelta(days=4), 9),
        },
        {
            "id": "c-seed-credit-311",
            "kind": "decision",
            "what": "₹10,000 goodwill credit to Nimbus Kitchens",
            "value": 10000,
            "terms": {"credit": 10000},
            "reason": "6 ovens arrived 9 days late for the Koramangala kitchen",
            "made_by": "support-agent",
            "owner": "support",
            "agreed_by": "support-head",
            "about": ["tkt-311"],
            "created_at": _at(today - timedelta(days=3), 11),
        },
        {
            "id": "c-seed-learned-calls",
            "kind": "learned",
            "what": "Don't call between 12 and 3; it's their lunch rush",
            "applies_when": "Before calling or messaging Nimbus Kitchens",
            "heard_from": "Nimbus ops desk, on the call about ticket 311",
            "made_by": "support-agent",
            "owner": "support",
            "about": [CUSTOMER_ID],
            "created_at": _at(today - timedelta(days=3), 12),
        },
        {
            "id": "c-seed-plan-881",
            "kind": "plan",
            "what": "Give Nimbus an extra week on invoice 881 as part of the ₹40 lakh follow-on order",
            "happens_when": "When the follow-on order is signed",
            "terms": {"invoice": "inv-881", "extra_days": 7},
            "made_by": "sales-agent",
            "owner": "sales",
            "about": ["inv-881", "ord-nimbus-next"],
            "created_at": _at(today - timedelta(days=2), 15),
        },
    ]


def seed_tx(tx: GraphTx, today: date | None = None, examples: bool = False) -> None:
    """The company's systems: teams, heads, agents, the customer, its orders, invoices and ticket.

    examples=True also writes four example commitments (Customer care handling ticket 311, its
    goodwill credit, the lunch-rush lesson and Sales's plan on invoice 881). The demo starts
    without them, from a blank shared memory; the tests use them."""
    today = today or date.today()
    apply_org(tx, ORG)
    mark_start(tx)
    for label, props, fors in _subjects(today):
        upsert(tx, label, props)
        for target in fors:
            tx.link(props["id"], "FOR", target)
    if not examples:
        return
    for c in _commitments(today):
        if tx.get(c["id"]) is not None:
            continue
        props = {
            k: v for k, v in c.items() if k not in ("made_by", "owner", "agreed_by", "about")
        }
        props.update({"status": "in_force", "version": 1, "about_ids": c["about"]})
        tx.create("Commitment", props)
        tx.link(c["made_by"], "MADE", c["id"])
        tx.link(c["id"], "OWNED_BY", c["owner"])
        for subject in c["about"]:
            tx.link(c["id"], "ABOUT", subject)
        if c.get("agreed_by"):
            tx.link(c["id"], "AGREED_BY", c["agreed_by"])
        write_event(
            tx,
            actor=c["made_by"],
            action=f"record_{c['kind']}",
            target=c["id"],
            summary=c["what"],
            subjects=c["about"],
            details={"seeded": True},
        )


def seed(store: GraphStore, today: date | None = None, areas: InstallAreas | None = None,
         examples: bool = False) -> None:
    with store.transaction() as tx:
        seed_tx(tx, today, examples)
    areas = areas or InstallAreas()
    if not areas.path.exists():
        areas.reset()


def reset(store: GraphStore, today: date | None = None, areas: InstallAreas | None = None,
          examples: bool = False) -> None:
    """Put the demo back to its start: a blank shared memory over the company's records,
    and the default install-area list. examples=True adds the four example commitments."""
    store.wipe()
    areas = areas or InstallAreas()
    areas.reset()
    seed(store, today, areas, examples)
