"""Wayloom's story, in order, from one blank start, with a scripted model (no LLM), on the real server.

Wayloom is the second customer: a team building a route app. Each message comes from its portal.json, and each
expectation there is checked with demo.met, the same check Ovenly's nine beats go through."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import commitmentos_product
import pytest
from commitmentos_product.seed import ORG
from starlette.testclient import TestClient

from commitmentos_agent.console import Console, approval_notes, load_config
from commitmentos_agent.demo import approval_decided, met
from commitmentos_agent.model import ScriptedModel
from commitmentos_agent.runner import SYSTEM, Pane

from tests.agent.test_runner import _runner
from tests.contract.conftest import wayloom  # noqa: F401  (shared fixture)

CONFIG = load_config(Path(commitmentos_product.__file__).with_name("portal.json"))
ASKED_BY = {"product-head": "product-agent", "design-head": "engineering-agent"}


class _Read(ScriptedModel):
    """Keeps the instructions it was given, so a test can read them."""

    def start(self, system, tools, user_message):
        self.system = system
        super().start(system, tools, user_message)


def _items(wayloom, subject: str, group: str) -> list[dict[str, Any]]:
    return wayloom.call("founder", "memory_check", {"subject_id": subject})[group]


def _check(subject: str) -> dict[str, Any]:
    return {"tool": "memory_check", "arguments": {"subject_id": subject}}


def _record(kind: str, what: str, about: str = "", **more: Any) -> dict[str, Any]:
    return {"tool": "commitment_record", "arguments": {"kind": kind, "what": what, **({"about": [about]} if about else {}), **more}}


def _script(beat: int, wayloom) -> list[dict[str, Any]]:
    """The calls a good model makes in each beat."""
    show = {"tool": "show_memory", "arguments": {"subject_id": "cust-kesar"}}
    if beat == 1:
        return [_check("cust-kesar"), _record("promise", "The old orders API stays on until 30 June", "svc-orders-api",
                                              terms={"keeps": "svc-orders-api"}, ends_when="30 June"), show]
    if beat == 2:  # it reads the promise, tries to ship everything, and is held to the server's next step
        return [_check("rel-24"), {"tool": "release_ship", "arguments": {"subject_id": "rel-24"}}, {"follow_next_action": True}]
    if beat == 3:
        return [_check("bug-57"), _record("handling", "Fixing the driver app's freeze when the signal drops", "bug-57"),
                _record("learned", "Never send app updates between 7 and 11 in the morning, when the vans load", "cust-kesar",
                        heard_from="Leela, dispatch lead at Kesar Couriers", applies_when="Before sending an app update")]
    if beat == 4:
        mine = _items(wayloom, "bug-57", "being_handled")[0]["id"]
        return [_check("bug-57"), _record("note", "Kesar's founder emailed too and wants to hear back today", on=mine)]
    if beat == 5:
        return [_check("site-test"),
                _record("plan", "Six Kesar drivers try the new map on the test site", "site-test", happens_when="Thursday at 3 PM"),
                _record("decision", "Drivers sign in with a code sent to their phone, not a password", "ftr-sign-in",
                        reason="Kesar's drivers share phones and forget passwords")]
    if beat == 6:
        return [_check("site-test"), {"tool": "pause_test_site", "arguments": {
                    "subject_id": "site-test", "when": "Thursday, 2 to 6 PM", "reason": "The database needs an upgrade"}},
                {"follow_next_action": True},
                _record("plan", "Send the fix for the freezing driver app to Kesar's drivers", "bug-57",
                        happens_when="Friday at 11:15 AM, after the vans are loaded")]
    if beat == 7:
        return [_check("ftr-sign-in")]
    decision = next(d for d in _items(wayloom, "ftr-sign-in", "decisions") if "phone" in d["what"])
    return [_check("cust-kesar"), show, {"tool": "commitment_close", "arguments": {
        "commitment_id": decision["id"], "outcome": "withdrawn", "expected_version": decision["version"], "reason": "Passwords instead"}}]


def _play(wayloom, runner, runs: list[dict[str, Any]], scripts: list[list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    specs = {p["id"]: p for p in CONFIG["panes"]}
    seen: dict[str, list[dict[str, Any]]] = {}
    for run, script in zip(runs, scripts, strict=True):
        spec = specs[run["pane"]]
        pane = Pane(spec["id"], spec["title"], wayloom.names[spec["token_env"]], tools=tuple(spec["tools"]) if spec.get("tools") else None,
                    system="\n".join(CONFIG["system"]))
        model = _Read(script)
        result = wayloom.portal.call(runner._run, pane, run["message"], None, model)
        assert "Wayloom" in model.system and "Ovenly" not in model.system
        seen.setdefault(run["pane"], []).extend(result.events)
    return seen


def test_wayloom_beats_run_in_order_from_a_blank_start(wayloom, tmp_path):
    runner = _runner(wayloom, tmp_path)
    opening = CONFIG["opening"]
    events = _play(wayloom, runner, opening["runs"], [[] for _ in opening["runs"]])
    assert all(met(e, events) for e in opening["expect"])

    for n, beat in enumerate(CONFIG["beats"], start=1):
        events = _play(wayloom, runner, beat["runs"], [_script(n, wayloom)])
        ask = beat.get("approval")
        if ask:
            memory = wayloom.http("GET", "/data/customer/cust-kesar").json()
            waiting = next(a for a in memory["approvals"] if a["status"] == "pending")
            assert waiting["approver"] == ask["approver"], n
            wayloom.cookies.clear()
            wayloom.sign_in(ask["approver"].replace("-", "_"))
            assert wayloom.http("POST", f"/approvals/{waiting['id']}/decide", json={"decision": ask["decide"]}).status_code == 200
        memory = wayloom.http("GET", "/data/customer/cust-kesar").json()
        for expect in beat["expect"]:
            assert met(expect, events, memory), (n, expect["says"])
        if ask:
            assert approval_decided(ask, memory), n
            note = next(x for x in approval_notes(memory, CONFIG["actions"]) if x["agent"] == ASKED_BY[ask["approver"]])
            assert "Nimbus" not in note["text"]

    project = wayloom.call("founder", "project_read", {"customer_id": "cust-kesar"})
    assert project["releases"][0]["left_out"] == ["remove-orders-api"]
    assert project["services"][0]["status"] == "live" and project["test_sites"][0]["status"] == "up"
    assert note["text"].startswith("The Design head declined taking the test site down")


def test_every_wayloom_pane_matches_its_team_and_has_a_face_and_a_colour():
    static = Path(__file__).resolve().parents[2] / "agent" / "commitmentos_agent" / "static"
    teams, agents = {t.id: t for t in ORG.teams}, {a.token_env: a for a in ORG.agents}
    for pane in CONFIG["panes"]:
        agent = agents[pane["token_env"]]
        assert (pane["title"], pane["team"], pane["team_name"]) == (agent.name, agent.team, teams[agent.team].name)
        assert (static / f"face-{pane['id']}.svg").is_file()
        # Without its colour the pane's Send button is white on white.
        assert f"[data-team={pane['id']}]" in (static / "theme.css").read_text(encoding="utf-8")
    assert "Nimbus" not in json.dumps(CONFIG) and "Ovenly" not in json.dumps(CONFIG)
    assert SYSTEM.startswith("You are {name}, one of Ovenly's")  # Ovenly keeps its own instructions


@pytest.mark.parametrize("path", ["/api/without-memory", "/api/tool-search"])
def test_wayloom_has_its_own_portal_without_ovenlys_comparisons(path, monkeypatch):
    for pane in CONFIG["panes"]:
        monkeypatch.delenv(pane["token_env"], raising=False)
    monkeypatch.setenv("COMMITMENTOS_URL", CONFIG["server_url"])
    client = TestClient(Console(CONFIG).app())
    got = client.get("/api/config").json()
    assert got["company"]["name"] == "Wayloom" and got["customer"]["id"] == "cust-kesar"
    assert got["without_memory"] is None and got["tool_search"] is None and "pause_test_site" in got["actions"]
    assert client.post(path).status_code == 404
