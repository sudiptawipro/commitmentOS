"""Neo4j GraphStore, used for the demo.

Every node carries the label :Node plus its own label (:Commitment, :Agent...),
and :Node(id) is unique. Neo4j can't store nested maps, so dict and list
values are saved as JSON strings and the names of those keys are kept in the
node's _json property.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from neo4j import GraphDatabase
from neo4j.exceptions import TransientError

from commitmentos.store.base import LIVE_STATUSES, GraphStore, GraphTx, Node, sort_rows

_NAME = re.compile(r"^[A-Z][A-Za-z_]*$")

_CHECK = """
MATCH (s:Node {id: $subject})
MATCH (s)-[:FOR*0..2]-(t:Node)
MATCH (t)<-[:ABOUT]-(c:Commitment)
WHERE c.status IN $statuses
WITH DISTINCT c
OPTIONAL MATCH (a:Agent)-[:MADE]->(c)
OPTIONAL MATCH (c)-[:OWNED_BY]->(team:Team)
OPTIONAL MATCH (c)-[:AGREED_BY]->(p:Person)
WITH c, collect(DISTINCT a.id) AS made, collect(DISTINCT team.id) AS owners,
     collect(DISTINCT p.id) AS agreed
RETURN c, made, owners, agreed
"""


def _safe(name: str) -> str:
    if not _NAME.match(name):
        raise ValueError(f"bad label or link name: {name!r}")
    return name


def _encode(props: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    json_keys: list[str] = []
    for key, value in props.items():
        if key in ("label", "_json", "_lock"):
            continue
        if isinstance(value, (dict, list, tuple)):
            out[key] = json.dumps(value, sort_keys=True)
            json_keys.append(key)
        else:
            out[key] = value
    out["_json"] = json_keys
    return out


def _decode(record_node: Any, label: str | None = None) -> Node:
    props = dict(record_node)
    json_keys = props.pop("_json", []) or []
    props.pop("_lock", None)
    for key in json_keys:
        if key in props and isinstance(props[key], str):
            props[key] = json.loads(props[key])
    if label is None:
        labels = [lab for lab in record_node.labels if lab != "Node"]
        label = labels[0] if labels else "Node"
    props["label"] = label
    return props


class Neo4jTx(GraphTx):
    def __init__(self, tx: Any) -> None:
        self.tx = tx

    def _one(self, query: str, **params: Any) -> Node | None:
        rec = self.tx.run(query, **params).single()
        return _decode(rec["n"]) if rec else None

    def _many(self, query: str, **params: Any) -> list[Node]:
        return [_decode(r["n"]) for r in self.tx.run(query, **params)]

    def get(self, node_id: str) -> Node | None:
        return self._one("MATCH (n:Node {id: $id}) RETURN n", id=node_id)

    def create(self, label: str, props: dict[str, Any]) -> Node:
        if self.get(props["id"]) is not None:
            raise KeyError(f"node {props['id']} already exists")
        node = self._one(
            f"CREATE (n:Node:{_safe(label)}) SET n = $props RETURN n", props=_encode(props)
        )
        assert node is not None
        return node

    def update(self, node_id: str, props: dict[str, Any]) -> Node:
        current = self.get(node_id)
        if current is None:
            raise KeyError(f"no node {node_id}")
        merged = {**current, **{k: v for k, v in props.items() if k not in ("id", "label")}}
        node = self._one(
            "MATCH (n:Node {id: $id}) SET n = $props RETURN n",
            id=node_id,
            props=_encode(merged),
        )
        assert node is not None
        return node

    def link(self, src: str, rel: str, dst: str) -> None:
        rec = self.tx.run(
            f"MATCH (a:Node {{id: $src}}), (b:Node {{id: $dst}}) "
            f"MERGE (a)-[:{_safe(rel)}]->(b) RETURN count(*) AS c",
            src=src,
            dst=dst,
        ).single()
        if not rec or rec["c"] == 0:
            raise KeyError(f"cannot link {src} -[{rel}]-> {dst}: missing node")

    def out(self, node_id: str, rel: str) -> list[Node]:
        return self._many(
            f"MATCH (:Node {{id: $id}})-[:{_safe(rel)}]->(n:Node) RETURN n ORDER BY n.id",
            id=node_id,
        )

    def into(self, node_id: str, rel: str) -> list[Node]:
        return self._many(
            f"MATCH (n:Node)-[:{_safe(rel)}]->(:Node {{id: $id}}) RETURN n ORDER BY n.id",
            id=node_id,
        )

    def find(self, label: str, **where: Any) -> list[Node]:
        conds = " AND ".join(f"n.{_safe_key(k)} = ${_safe_key(k)}" for k in where)
        query = f"MATCH (n:{_safe(label)})" + (f" WHERE {conds}" if conds else "")
        return self._many(query + " RETURN n ORDER BY n.id", **where)

    def lock(self, node_id: str) -> None:
        # Writing a property takes Neo4j's write lock on the node for the
        # rest of the transaction.
        self.tx.run(
            "MATCH (n:Node {id: $id}) SET n._lock = coalesce(n._lock, 0) + 1", id=node_id
        ).consume()

    def linked_commitments(
        self, subject_id: str, statuses: tuple[str, ...] = LIVE_STATUSES
    ) -> list[dict[str, Any]]:
        rows = []
        for rec in self.tx.run(_CHECK, subject=subject_id, statuses=list(statuses)):
            made = [m for m in rec["made"] if m]
            owners = [o for o in rec["owners"] if o]
            agreed = sorted(a for a in rec["agreed"] if a)
            rows.append(
                {
                    "commitment": _decode(rec["c"], "Commitment"),
                    "made_by": made[0] if made else None,
                    "owner": owners[0] if owners else None,
                    "agreed_by": agreed[0] if agreed else None,
                }
            )
        return sort_rows(rows)


_KEY = re.compile(r"^[a-z][a-z0-9_]*$")


def _safe_key(key: str) -> str:
    if not _KEY.match(key):
        raise ValueError(f"bad property name: {key!r}")
    return key


class Neo4jStore(GraphStore):
    name = "neo4j"
    transient_errors = (TransientError,)

    def __init__(self, uri: str, user: str, password: str, database: str | None = None) -> None:
        self._driver = GraphDatabase.driver(uri, auth=(user, password))
        self._database = database
        self._driver.verify_connectivity()
        with self._driver.session(database=self._database) as session:
            session.run(
                "CREATE CONSTRAINT node_id IF NOT EXISTS FOR (n:Node) REQUIRE n.id IS UNIQUE"
            ).consume()

    @contextmanager
    def transaction(self) -> Iterator[GraphTx]:
        with self._driver.session(database=self._database) as session:
            tx = session.begin_transaction()
            try:
                yield Neo4jTx(tx)
            except BaseException:
                tx.rollback()
                raise
            else:
                tx.commit()

    def wipe(self) -> None:
        with self._driver.session(database=self._database) as session:
            session.run("MATCH (n) DETACH DELETE n").consume()

    def close(self) -> None:
        self._driver.close()
