"""Graph stores for the shared memory."""

from __future__ import annotations

import os

from commitmentos.store.base import LIVE_STATUSES, GraphStore, GraphTx, Node
from commitmentos.store.memory import MemoryStore

__all__ = ["LIVE_STATUSES", "GraphStore", "GraphTx", "MemoryStore", "Node", "open_store"]


def open_store(kind: str | None = None) -> GraphStore:
    """Open the store named by kind, or by COMMITMENTOS_STORE (neo4j or memory)."""
    kind = (kind or os.environ.get("COMMITMENTOS_STORE", "neo4j")).lower()
    if kind == "memory":
        return MemoryStore()
    if kind == "neo4j":
        from commitmentos.store.neo4j import Neo4jStore

        return Neo4jStore(
            uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
            user=os.environ.get("NEO4J_USER", "neo4j"),
            password=os.environ.get("NEO4J_PASSWORD", "ovenly-demo-pass"),
        )
    raise ValueError(f"unknown store {kind!r}: use neo4j or memory")
