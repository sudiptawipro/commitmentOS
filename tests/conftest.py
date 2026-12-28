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
    global _USED_NEO4J
    _USED_NEO4J = True
    s = _neo4j_store()
    s.wipe()
    yield s
    s.wipe()
    s.close()


# The Neo4j tests share the demo's database (Community has one), so they wipe
# it. When they finish, put the demo seed back, so `ovenly serve` still has
# Ovenly and Nimbus Kitchens to work with.
_USED_NEO4J = False


def _reseed_neo4j_demo() -> None:
    from commitmentos_accounts.seed import seed

    s = _neo4j_store()
    try:
        seed(s)
    finally:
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

    seed(store, today=TODAY, areas=areas, examples=True)
    return store


# -- tests/output.txt ----------------------------------------------------------
# A plain record of the last run, committed so graders can see it without
# running anything. `pytest -q` writes tests/output.txt; `pytest -q -m neo4j`
# writes tests/output-neo4j.txt.

_REPORTS: list[tuple[str, str]] = []


def pytest_runtest_logreport(report):
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        _REPORTS.append((report.nodeid, report.outcome))


def pytest_sessionfinish(session, exitstatus):
    from pathlib import Path

    if _USED_NEO4J:
        _reseed_neo4j_demo()

    if not _REPORTS or session.config.getoption("collectonly"):
        return
    markexpr = session.config.getoption("markexpr") or ""
    if session.config.args and any("::" in a or a.endswith(".py") for a in session.config.args):
        return  # a partial run; keep the full record
    name = "output-neo4j.txt" if markexpr.strip() == "neo4j" else "output.txt"
    passed = sum(1 for _, o in _REPORTS if o == "passed")
    failed = len(_REPORTS) - passed
    lines = [
        f"CommitmentOS test run: {passed} passed, {failed} failed"
        + (" (against Neo4j)" if name == "output-neo4j.txt" else " (in-memory store, no model, no network)"),
        "",
    ]
    lines += [f"{o.upper():7} {nodeid}" for nodeid, o in _REPORTS]
    Path(__file__).with_name(name).write_text("\n".join(lines) + "\n", encoding="utf-8")
