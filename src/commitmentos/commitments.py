"""Writing commitments and events, and the check before acting.

These helpers run inside a store transaction and apply no rules; the rules
live in commitmentos.rules and call these once a write is allowed.
"""

from __future__ import annotations

from typing import Any

from commitmentos.model import KINDS, new_id, now
from commitmentos.store.base import LIVE_STATUSES, GraphTx, Node

# Fields every commitment reply shows, in this order, when they are set.
_PUBLIC_FIELDS = (
    "id",
    "kind",
    "what",
    "status",
    "version",
    "value",
    "terms",
    "reason",
    "ends_when",
    "applies_when",
    "heard_from",
    "happens_when",
    "since",
    "on",
    "created_at",
    "updated_at",
    "closed_reason",
    "closed_by",
    "closed_at",
)


def create_commitment(
    tx: GraphTx,
    *,
    kind: str,
    what: str,
    made_by: str,
    owner: str,
    about: list[str],
    status: str = "in_force",
    agreed_by: str | None = None,
    request_id: str | None = None,
    fields: dict[str, Any] | None = None,
) -> Node:
    """Create one Commitment with its MADE, OWNED_BY, ABOUT and AGREED_BY links."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    props: dict[str, Any] = {
        "id": new_id("c"),
        "kind": kind,
        "what": what,
        "status": status,
        "version": 1,
        "request_id": request_id,
        "created_at": now(),
        "about_ids": list(about),
    }
    for key, value in (fields or {}).items():
        if value is not None:
            props[key] = value
    node = tx.create("Commitment", props)
    tx.link(made_by, "MADE", node["id"])
    tx.link(node["id"], "OWNED_BY", owner)
    for subject in about:
        tx.link(node["id"], "ABOUT", subject)
    if agreed_by:
        tx.link(node["id"], "AGREED_BY", agreed_by)
    if fields and fields.get("on"):
        tx.link(node["id"], "ON", fields["on"])
    return node


def write_event(
    tx: GraphTx,
    *,
    actor: str,
    action: str,
    target: str | None,
    summary: str,
    subjects: list[str] | None = None,
    details: dict[str, Any] | None = None,
) -> Node:
    """Record one Event in History, in the same transaction as the write it describes."""
    event = tx.create(
        "Event",
        {
            "id": new_id("evt"),
            "at": now(),
            "actor": actor,
            "action": action,
            "target": target,
            "summary": summary,
            "subject_ids": list(subjects or []),
            "details": details or {},
        },
    )
    if target:
        tx.link(event["id"], "ON", target)
    return event


def public(node: Node, row: dict[str, Any] | None = None) -> dict[str, Any]:
    """A commitment as tools return it."""
    out = {k: node[k] for k in _PUBLIC_FIELDS if node.get(k) is not None}
    if node.get("about_ids"):
        out["about"] = list(node["about_ids"])
    if row:
        out["made_by"] = row.get("made_by")
        out["owner"] = row.get("owner")
        if row.get("agreed_by"):
            out["agreed_by"] = row["agreed_by"]
    return out


def owner_of(tx: GraphTx, commitment_id: str) -> str | None:
    owners = tx.out(commitment_id, "OWNED_BY")
    return owners[0]["id"] if owners else None


def maker_of(tx: GraphTx, commitment_id: str) -> str | None:
    makers = tx.into(commitment_id, "MADE")
    return makers[0]["id"] if makers else None


def check(
    tx: GraphTx, subject_id: str, statuses: tuple[str, ...] = LIVE_STATUSES
) -> list[dict[str, Any]]:
    """Every live commitment linked to the subject, ready to return to an agent."""
    return [public(r["commitment"], r) for r in tx.linked_commitments(subject_id, statuses)]


def group_by_kind(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {k: [] for k in KINDS}
    for item in items:
        groups[item["kind"]].append(item)
    return groups
