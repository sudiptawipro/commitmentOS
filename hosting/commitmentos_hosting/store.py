"""The Aura connection, opened on the first request that needs it."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from neo4j import GraphDatabase
from neo4j.exceptions import TransientError

from commitmentos.store.base import GraphStore, GraphTx
from commitmentos.store.neo4j import Neo4jStore


class AuraStore(Neo4jStore):
    """Neo4jStore with a small pool and connections that are checked before reuse:
    a paused function can come back to a connection Aura has already closed."""

    def __init__(self, uri: str, user: str, password: str, database: str | None = None) -> None:
        self._driver = GraphDatabase.driver(
            uri, auth=(user, password), max_connection_pool_size=10, connection_timeout=10,
            connection_acquisition_timeout=15, max_connection_lifetime=300, liveness_check_timeout=20,
        )
        self._database = database
        try:
            self._driver.verify_connectivity()
            with self._driver.session(database=database) as session:
                session.run("CREATE CONSTRAINT node_id IF NOT EXISTS FOR (n:Node) REQUIRE n.id IS UNIQUE").consume()
        except BaseException:
            self._driver.close()
            raise


class LazyStore(GraphStore):
    """Opens the real store when first used, so a sleeping database fails one request, not the server."""

    name = "neo4j"
    transient_errors = (TransientError,)

    def __init__(self, open_store: Callable[[], GraphStore], first_use: Callable[[GraphStore], None] | None = None) -> None:
        self._open = open_store
        self._first_use = first_use
        self._store: GraphStore | None = None
        self._lock = threading.Lock()

    def _ready(self) -> GraphStore:
        with self._lock:
            if self._store is None:
                store = self._open()
                if self._first_use:
                    try:
                        self._first_use(store)
                    except BaseException:
                        store.close()
                        raise
                self._store = store
            return self._store

    @contextmanager
    def transaction(self) -> Iterator[GraphTx]:
        with self._ready().transaction() as tx:
            yield tx

    def wipe(self) -> None:
        self._ready().wipe()

    def close(self) -> None:
        if self._store is not None:
            self._store.close()
