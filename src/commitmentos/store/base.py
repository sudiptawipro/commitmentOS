"""The GraphStore interface.

Every read and write of the shared memory goes through a transaction:

    with store.transaction() as tx:
        tx.create("Commitment", {...})
        tx.link("c-1", "ABOUT", "ord-1")

A transaction either commits all of its writes or none of them. Nodes are
plain dicts with an "id" and a "label". Ids are unique across all labels.

Two adapters implement it: MemoryStore (tests, quick tries) and Neo4jStore
(the demo). Both must pass tests/store.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

Node = dict[str, Any]

LIVE_STATUSES = ("pending", "in_force")


class GraphTx(ABC):
    """One unit of work on the graph."""

    @abstractmethod
    def get(self, node_id: str) -> Node | None:
        """The node with this id, or None."""

    @abstractmethod
    def create(self, label: str, props: dict[str, Any]) -> Node:
        """Create a node. props must hold a unique "id"."""

    @abstractmethod
    def update(self, node_id: str, props: dict[str, Any]) -> Node:
        """Set these properties on an existing node and return it."""

    @abstractmethod
    def link(self, src: str, rel: str, dst: str) -> None:
        """Add (src)-[rel]->(dst) once; adding it again does nothing."""

    @abstractmethod
    def out(self, node_id: str, rel: str) -> list[Node]:
        """Nodes reached by (node)-[rel]->(x)."""

    @abstractmethod
    def into(self, node_id: str, rel: str) -> list[Node]:
        """Nodes reached by (x)-[rel]->(node)."""

    @abstractmethod
    def find(self, label: str, **where: Any) -> list[Node]:
        """Nodes with this label whose properties equal every value in where."""

    @abstractmethod
    def lock(self, node_id: str) -> None:
        """Hold a write lock on this node until the transaction ends.

        Two transactions that lock the same node run one after the other,
        so a check followed by a write cannot interleave.
        """

    @abstractmethod
    def linked_commitments(
        self, subject_id: str, statuses: tuple[str, ...] = LIVE_STATUSES
    ) -> list[dict[str, Any]]:
        """The check before acting: "what is linked to this?".

        Walks from the subject over FOR links (either way, up to two hops), so
        an invoice reaches its customer and the customer's orders, and returns
        every Commitment ABOUT any of them whose status is in statuses.

        Each row: {"commitment": Node, "made_by": str, "owner": str,
        "agreed_by": str | None}. Sorted by created_at, then id.
        """


class GraphStore(ABC):
    """A place to keep the shared memory."""

    name: str = "graph"
    # Errors after which the whole transaction can safely run again (deadlocks).
    transient_errors: tuple[type[BaseException], ...] = ()

    @abstractmethod
    @contextmanager
    def transaction(self) -> Iterator[GraphTx]:
        """Open a transaction; commit on success, roll back on error."""

    @abstractmethod
    def wipe(self) -> None:
        """Delete every node and link. Used by reset and by tests."""

    def close(self) -> None:  # pragma: no cover - adapters may override
        """Release connections."""


def sort_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        rows,
        key=lambda r: (r["commitment"].get("created_at", ""), r["commitment"]["id"]),
    )
