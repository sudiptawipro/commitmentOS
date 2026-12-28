"""In-memory GraphStore, for the contract tests and for a quick try without Docker.

Transactions run one at a time under a lock and work on a copy, which replaces
the live graph only when the transaction ends without an error.
"""

from __future__ import annotations

import copy
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from commitmentos.store.base import LIVE_STATUSES, GraphStore, GraphTx, Node, sort_rows


class _Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self.edges: set[tuple[str, str, str]] = set()


class MemoryTx(GraphTx):
    def __init__(self, graph: _Graph) -> None:
        self.g = graph

    def get(self, node_id: str) -> Node | None:
        node = self.g.nodes.get(node_id)
        return copy.deepcopy(node) if node else None

    def create(self, label: str, props: dict[str, Any]) -> Node:
        node_id = props["id"]
        if node_id in self.g.nodes:
            raise KeyError(f"node {node_id} already exists")
        node = copy.deepcopy(props)
        node["label"] = label
        self.g.nodes[node_id] = node
        return copy.deepcopy(node)

    def update(self, node_id: str, props: dict[str, Any]) -> Node:
        node = self.g.nodes[node_id]
        for key, value in props.items():
            if key in ("id", "label"):
                continue
            node[key] = copy.deepcopy(value)
        return copy.deepcopy(node)

    def link(self, src: str, rel: str, dst: str) -> None:
        if src not in self.g.nodes or dst not in self.g.nodes:
            raise KeyError(f"cannot link {src} -[{rel}]-> {dst}: missing node")
        self.g.edges.add((src, rel, dst))

    def out(self, node_id: str, rel: str) -> list[Node]:
        ids = sorted(d for s, r, d in self.g.edges if s == node_id and r == rel)
        return [copy.deepcopy(self.g.nodes[i]) for i in ids]

    def into(self, node_id: str, rel: str) -> list[Node]:
        ids = sorted(s for s, r, d in self.g.edges if d == node_id and r == rel)
        return [copy.deepcopy(self.g.nodes[i]) for i in ids]

    def find(self, label: str, **where: Any) -> list[Node]:
        found = [
            n
            for n in self.g.nodes.values()
            if n["label"] == label and all(n.get(k) == v for k, v in where.items())
        ]
        return [copy.deepcopy(n) for n in sorted(found, key=lambda n: n["id"])]

    def lock(self, node_id: str) -> None:
        # Transactions already run one at a time.
        return None

    def linked_commitments(
        self, subject_id: str, statuses: tuple[str, ...] = LIVE_STATUSES
    ) -> list[dict[str, Any]]:
        if subject_id not in self.g.nodes:
            return []
        reach = {subject_id}
        frontier = {subject_id}
        for _ in range(2):
            nxt: set[str] = set()
            for s, r, d in self.g.edges:
                if r != "FOR":
                    continue
                if s in frontier and d not in reach:
                    nxt.add(d)
                if d in frontier and s not in reach:
                    nxt.add(s)
            reach |= nxt
            frontier = nxt
        rows: dict[str, dict[str, Any]] = {}
        for s, r, d in self.g.edges:
            if r != "ABOUT" or d not in reach:
                continue
            c = self.g.nodes[s]
            if c["label"] != "Commitment" or c.get("status") not in statuses:
                continue
            if s in rows:
                continue
            made = [s2 for s2, r2, d2 in self.g.edges if d2 == s and r2 == "MADE"]
            owner = [d2 for s2, r2, d2 in self.g.edges if s2 == s and r2 == "OWNED_BY"]
            agreed = [d2 for s2, r2, d2 in self.g.edges if s2 == s and r2 == "AGREED_BY"]
            rows[s] = {
                "commitment": copy.deepcopy(c),
                "made_by": made[0] if made else None,
                "owner": owner[0] if owner else None,
                "agreed_by": sorted(agreed)[0] if agreed else None,
            }
        return sort_rows(list(rows.values()))


class MemoryStore(GraphStore):
    name = "memory"

    def __init__(self) -> None:
        self._graph = _Graph()
        self._lock = threading.RLock()

    @contextmanager
    def transaction(self) -> Iterator[GraphTx]:
        with self._lock:
            working = copy.deepcopy(self._graph)
            yield MemoryTx(working)
            self._graph = working

    def wipe(self) -> None:
        with self._lock:
            self._graph = _Graph()
