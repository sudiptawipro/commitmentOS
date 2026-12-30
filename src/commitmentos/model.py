"""The shared memory's vocabulary: kinds of commitment, their statuses and links.

Core nodes: Agent, Team, Person (a department head), Commitment, Approval, Event.
A pack adds its own subject nodes (Customer, Order, Invoice, Ticket...) and links
them to each other with FOR, so the check can walk from one to the next.

Links:
    (Agent)-[:MADE]->(Commitment)
    (Commitment)-[:ABOUT]->(subject)
    (Commitment)-[:OWNED_BY]->(Team)
    (Commitment)-[:AGREED_BY]->(Person)
    (Commitment note)-[:ON]->(Commitment)
    (Agent)-[:MEMBER_OF]->(Team)
    (Team)-[:HEADED_BY]->(Person)
    (Approval)-[:TARGETS]->(Commitment)
    (Approval)-[:ASSIGNED_TO]->(Person)
    (Approval)-[:DECIDED_BY]->(Person)
    (Event)-[:ON]->(any node)
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

KINDS = ("promise", "handling", "decision", "learned", "plan", "note")
Kind = Literal["promise", "handling", "decision", "learned", "plan", "note"]
Outcome = Literal["kept", "withdrawn"]

# Statuses a commitment can have. "pending" and "in_force" are live: the check
# returns them and the rules respect them.
STATUSES = ("pending", "in_force", "kept", "closed", "declined")
LIVE_STATUSES_SET = frozenset(("pending", "in_force"))

# What each kind must carry besides "what" (the plain-words summary).
MUST_CARRY: dict[str, tuple[str, ...]] = {
    "promise": ("ends_when",),
    "handling": (),  # "since" is set by the server
    "decision": ("reason",),
    "learned": ("applies_when", "heard_from"),
    "plan": ("happens_when",),
    "note": ("on",),
}

# An example for each field a kind must carry, used in next_action when it is missing.
FIELD_EXAMPLES: dict[str, str] = {
    "ends_when": "installation is completed",
    "applies_when": "before calling the customer",
    "heard_from": "Nimbus ops desk, on a call",
    "happens_when": "tomorrow at 4 PM",
    "on": "<the id of the item this note is left on>",
}

# Kinds that only one agent at a time may hold on a subject.
EXCLUSIVE_KINDS = ("handling",)

CLOSE_OUTCOMES = {"kept": "kept", "withdrawn": "closed"}
# Statuses a commitment ends in. memory_check returns them only when asked for history.
CLOSED_STATUSES = ("kept", "closed", "declined")


def now() -> str:
    """The current time as an ISO 8601 string in UTC, to the second."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"
