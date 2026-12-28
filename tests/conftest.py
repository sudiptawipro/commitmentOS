"""Shared fixtures.

Every test that takes the `store` fixture runs on the in-memory store by
default. `pytest -m neo4j` runs the same tests against Neo4j in Docker
(start it with `docker compose up -d` first).
"""

from __future__ import annotations

import os
from datetime import date

import pytest

from commitmentos.store import MemoryStore

TODAY = date(2027, 1, 4)  # a Monday


def _neo4j_store():
    from commitmentos.store.neo4j import Neo4jStore

    return Neo4jStore(
        uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        user=os.environ.get("NEO4J_USER", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", "ovenly-demo-pass"),
    )


@pytest.fixture(params=["memory", pytest.param("neo4j", marks=pytest.mark.neo4j)])
def store(request):
    if request.param == "memory":
        yield MemoryStore()
        return
    s = _neo4j_store()
    s.wipe()
    yield s
    s.wipe()
    s.close()


@pytest.fixture
def areas(tmp_path):
    from commitmentos_accounts.install_areas import InstallAreas

    a = InstallAreas(tmp_path / "install_areas.json")
    a.reset()
    return a


@pytest.fixture
def seeded(store, areas):
    from commitmentos_accounts.seed import seed

    seed(store, today=TODAY, areas=areas)
    return store
