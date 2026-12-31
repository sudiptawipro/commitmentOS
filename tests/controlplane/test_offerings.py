"""Add a customer: every industry and group is shown, and only a company that can be set up says so."""

from __future__ import annotations

from starlette.testclient import TestClient

from commitmentos_controlplane.app import build_app
from commitmentos_controlplane.topics import COMPANIES


def test_only_a_ready_company_can_be_set_up_and_every_ready_one_has_a_card() -> None:
    got = TestClient(build_app()).get("/api/offerings").json()
    kinds = got["industries"] + got["groups"]
    ids = [k["id"] for k in kinds]
    assert len(set(ids)) == len(ids)
    assert {k["id"] for k in kinds if k["ready"]} == {c["id"] for c in COMPANIES if c["ready"]}
    assert all(k["company"] and k["admin"] for k in kinds if k["ready"])
    assert not any(k["company"] and k["id"] not in {c["id"] for c in COMPANIES} for k in kinds)


def test_every_kind_is_filled_in_and_a_known_company_keeps_its_own_topics() -> None:
    got = TestClient(build_app()).get("/api/offerings").json()
    known = {c["id"]: c["topics"] for c in COMPANIES}
    for kind in got["industries"] + got["groups"]:
        assert all(kind[k] for k in ("name", "line", "who", "without", "with"))
        assert len(kind["topics"]) == 5 and kind["topics"] == known.get(kind["id"], kind["topics"])


def test_the_page_loads_its_two_files() -> None:
    client = TestClient(build_app())
    page = client.get("/").text
    for name, kind in (("/offerings.js", "javascript"), ("/offerings.css", "css")):
        assert name in page
        resp = client.get(name)
        assert resp.status_code == 200 and kind in resp.headers["content-type"]
