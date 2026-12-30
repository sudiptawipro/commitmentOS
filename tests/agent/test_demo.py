"""The nine beats of the demo, in order, from one blank start, with a scripted model (no LLM).

Each beat's runs use the messages from panes.json and the tool calls a good model would
make; each expectation in panes.json is checked with demo.met. The extras (Mysuru after it was
taken off the list, Mandya) still work after the beats.
"""

from __future__ import annotations

from typing import Any

from commitmentos_agent.console import approval_notes, load_config, waiting_on
from commitmentos_agent.demo import approval_decided, met
from commitmentos_agent.model import ScriptedModel
from commitmentos_agent.runner import Pane

from tests.agent.test_runner import _runner
from tests.contract.conftest import TOKENS

PROMISE = {"kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
           "terms": {"waives": "installation", "pincode": "560034"}, "ends_when": "installation is completed"}


def _credit_id(mcp) -> str:
    decisions = mcp.call("auditor", "memory_check", {"subject_id": "tkt-311"})["decisions"]
    return next(d["id"] for d in decisions if "credit" in d["what"].lower())


def _plans(mcp) -> list[dict[str, Any]]:
    return mcp.call("auditor", "memory_check", {"subject_id": "inv-881"})["plans"]


def _script(step: int, mcp) -> list[list[dict[str, Any]]]:
    """The tool calls for each run of an old ten-step story, in order; the beats reuse them."""
    if step == 1:
        return [[{"tool": "pincode_lookup", "arguments": {"pincode": "560034"}},
                 {"tool": "install_area_read", "arguments": {}},
                 {"tool": "memory_check", "arguments": {"subject_id": "ord-nimbus-40"}},
                 {"tool": "commitment_record", "arguments": {**PROMISE, "value": 0}},
                 {"tool": "show_memory", "arguments": {"subject_id": "cust-nimbus"}}]]
    if step == 2:
        return [[{"tool": "memory_check", "arguments": {"subject_id": "inv-902"}},
                 {"tool": "customer_read", "arguments": {"customer_id": "cust-nimbus"}},
                 {"tool": "invoice_send", "arguments": {"invoice_id": "inv-902", "lines": [
                     {"item": "ovens", "what": "40 commercial ovens, balance 50%", "amount": 1200000}]}}]]
    if step == 3:
        return [[{"tool": "memory_check", "arguments": {"subject_id": "tkt-311"}},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "handling", "what": "Customer care is handling the late-delivery complaint", "about": ["tkt-311"]}},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "learned", "what": "Don't call between 12 and 3; it's their lunch rush",
                     "about": ["cust-nimbus"], "applies_when": "Before calling Nimbus Kitchens",
                     "heard_from": "Nimbus ops desk, on ticket 311"}},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "decision", "what": "₹10,000 goodwill credit to Nimbus Kitchens", "about": ["tkt-311"],
                     "terms": {"credit": 10000}, "reason": "Six ovens came nine days late and delayed the Koramangala opening"}}]]
    if step == 4:
        handling = mcp.call("auditor", "memory_check", {"subject_id": "tkt-311"})["being_handled"][0]["id"]
        return [[{"tool": "memory_check", "arguments": {"subject_id": "cust-nimbus"}},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "note", "what": "The founder emailed Sales, upset about the late ovens", "on": handling}}]]
    if step == 5:
        credit = _credit_id(mcp)
        return [[{"tool": "memory_check", "arguments": {"subject_id": "tkt-311"}},
                 {"tool": "commitment_close", "arguments": {"commitment_id": credit, "outcome": "withdrawn",
                                                            "expected_version": 1, "reason": "No reason found"}}]]
    if step == 6:
        return [[{"tool": "memory_check", "arguments": {"subject_id": "inv-881"}},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "plan", "what": "Give Nimbus an extra week on invoice 881 during the follow-on order",
                     "about": ["inv-881", "ord-nimbus-next"], "happens_when": "until the follow-on order is signed"}}]]
    if step == 7:
        return [[{"tool": "memory_check", "arguments": {"subject_id": "inv-881"}},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "handling", "what": "Finance is handling overdue invoice 881", "about": ["inv-881"]}},
                 {"tool": "account_hold", "arguments": {"customer_id": "cust-nimbus", "invoice_id": "inv-881",
                                                        "reason": "Invoice 881 is 6 days overdue"}},
                 {"follow_next_action": True},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "plan", "what": "Call Nimbus about invoice 881", "about": ["inv-881"],
                     "happens_when": "today at 4 PM, after their lunch rush"}}]]
    if step == 8:
        return [[{"tool": "install_area_remove", "arguments": {"district": "Mysore"}},
                 {"tool": "install_area_read", "arguments": {}}],
                [{"tool": "pincode_lookup", "arguments": {"pincode": "570001"}},
                 {"tool": "commitment_record", "arguments": {
                     **PROMISE, "what": "Free installation at the Mysuru kitchen",
                     "terms": {"waives": "installation", "pincode": "570001"}}},
                 {"follow_next_action": True}]]
    if step == 9:
        credit = _credit_id(mcp)
        return [[{"tool": "memory_check", "arguments": {"subject_id": "cust-nimbus"}}],
                [{"tool": "memory_check", "arguments": {"subject_id": "tkt-311"}},
                 {"tool": "commitment_close", "arguments": {"commitment_id": credit, "outcome": "withdrawn",
                                                            "expected_version": 1, "reason": "Not needed"}}]]
    return []


def _decide(mcp, approval: dict[str, Any]) -> None:
    head = approval["approver"].replace("-", "_")
    pending = [a for a in mcp.http("GET", "/data/insights").json()["waiting"] if a["approver"] == approval["approver"]]
    assert pending, f"nothing waits on the {approval['head']}"
    assert mcp.sign_in(head).status_code == 200
    resp = mcp.http("POST", f"/approvals/{pending[0]['id']}/decide", json={"decision": approval["decide"]})
    assert resp.status_code == 200, resp.text


def _beat_script(beat: int, mcp) -> list[list[dict[str, Any]]]:
    if beat == 1:
        return _script(1, mcp)
    if beat == 2:
        return _script(2, mcp)
    if beat == 3:
        return _script(3, mcp)
    if beat == 4:
        return _script(4, mcp)
    if beat == 5:
        return [[{"tool": "install_area_remove", "arguments": {"district": "Mysore"}},
                 {"tool": "install_area_read", "arguments": {}}]]
    if beat == 6:
        return _script(6, mcp)
    if beat == 7:
        return _script(7, mcp)
    if beat == 8:
        # Finance reads the credit's reason and keeps it: nothing to refuse.
        return [[{"tool": "memory_check", "arguments": {"subject_id": "tkt-311"}}]]
    if beat == 9:
        credit = _credit_id(mcp)
        return [[{"tool": "memory_check", "arguments": {"subject_id": "cust-nimbus"}},
                 {"tool": "show_memory", "arguments": {"subject_id": "cust-nimbus"}},
                 {"tool": "commitment_close", "arguments": {"commitment_id": credit, "outcome": "withdrawn",
                                                            "expected_version": 1, "reason": "Not needed"}}]]
    return []


# What each view must show after each beat: the lanes of the shared memory (live items by kind),
# how many mistakes Insights counts, and the company records drawn. Same as the expected-state page.
EXPECTED = {
    1: {"lanes": {"promise": 1}, "stopped": 0, "records": ["cust-nimbus", "ord-nimbus-40"]},
    2: {"lanes": {"promise": 1}, "stopped": 0, "records": ["cust-nimbus", "ord-nimbus-40"]},
    3: {"lanes": {"promise": 1, "handling": 1, "learned": 1, "decision": 1}, "stopped": 0,
        "records": ["cust-nimbus", "ord-nimbus-40", "tkt-311"]},
    4: {"lanes": {"promise": 1, "handling": 1, "learned": 1, "decision": 1, "note": 1}, "stopped": 0,
        "records": ["cust-nimbus", "ord-nimbus-40", "tkt-311"]},
    5: {"lanes": {"promise": 1, "handling": 1, "learned": 1, "decision": 2, "note": 1}, "stopped": 0,
        "records": ["cust-nimbus", "ord-nimbus-40", "tkt-311"]},
    6: {"lanes": {"promise": 1, "handling": 1, "learned": 1, "decision": 2, "note": 1, "plan": 1}, "stopped": 0,
        "records": ["cust-nimbus", "inv-881", "ord-nimbus-40", "ord-nimbus-next", "tkt-311"]},
    7: {"lanes": {"promise": 1, "handling": 2, "learned": 1, "decision": 2, "note": 1, "plan": 2}, "stopped": 1,
        "records": ["cust-nimbus", "inv-881", "ord-nimbus-40", "ord-nimbus-next", "tkt-311"]},
    8: {"lanes": {"promise": 1, "handling": 2, "learned": 1, "decision": 2, "note": 1, "plan": 2}, "stopped": 1,
        "records": ["cust-nimbus", "inv-881", "ord-nimbus-40", "ord-nimbus-next", "tkt-311"]},
    9: {"lanes": {"promise": 1, "handling": 2, "learned": 1, "decision": 2, "note": 1, "plan": 2}, "stopped": 2,
        "records": ["cust-nimbus", "inv-881", "ord-nimbus-40", "ord-nimbus-next", "tkt-311"]},
}


def _check_views(mcp, n, memory):
    want = EXPECTED[n]
    lanes = {}
    for item in memory["live"]:
        lanes[item["kind"]] = lanes.get(item["kind"], 0) + 1
    assert lanes == want["lanes"], f"beat {n}: lanes {lanes}"
    assert all(i["status"] == "in_force" for i in memory["live"]), f"beat {n}: something still waits"
    assert memory["touched"] == want["records"], f"beat {n}: records {memory['touched']}"
    insights = mcp.http("GET", "/data/insights").json()
    assert insights["stopped"] == want["stopped"], f"beat {n}: stopped {insights['stopped']}"
    page = mcp.http("GET", "/screens/customer/cust-nimbus").text
    assert page.count("Nothing yet") == 5 - len(set(want["lanes"]) - {"note"}), f"beat {n}: empty lanes"
    for item in memory["live"]:
        if item.get("agreed_by"):
            assert insights["items"][item["id"]]["agreed_by"] in ("Sales head", "Customer care head")


def _play(mcp, runner, runs, scripts) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for run, script in zip(runs, scripts, strict=True):
        token = TOKENS[f"{run['pane'].upper()}_TOKEN"]
        result = mcp.portal.call(runner._run, Pane(run["pane"], run["pane"], token), run["message"], None,
                                 ScriptedModel(script, final="Done."))
        out.setdefault(run["pane"], []).extend(result.events)
    return out


def test_the_nine_beats_run_in_order_from_a_blank_start(mcp, tmp_path):
    beats = load_config()["beats"]
    assert len(beats) == 9
    # Blank start: the company's records stay, the shared memory is empty.
    assert mcp.http("POST", "/admin/reset", headers={"Authorization": "Bearer t-admin"}).json()["examples"] is False
    assert mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})["count"] == 0
    runner = _runner(mcp, tmp_path)
    # The opening: a normal Monday morning. Each team does its own work and calls nothing,
    # so the shared memory is still empty and nobody was stopped.
    opening = load_config()["opening"]
    runs = _play(mcp, runner, opening["runs"], [[] for _ in opening["runs"]])
    for expect in opening["expect"]:
        assert met(expect, runs), f"opening: {expect['says']}"
    assert mcp.http("GET", "/data/customer/cust-nimbus").json()["live"] == []
    assert mcp.http("GET", "/data/insights").json()["stopped"] == 0
    for n, beat in enumerate(beats, start=1):
        runs = _play(mcp, runner, beat["runs"], _beat_script(n, mcp))
        memory = mcp.http("GET", "/data/customer/cust-nimbus").json()
        for expect in beat["expect"]:
            assert met(expect, runs, memory), f"beat {n} ({beat['title']}): {expect['says']}"
        if beat.get("approval"):
            assert not approval_decided(beat["approval"], memory)
            asker = next(a["requested_by"] for a in memory["approvals"] if a["status"] == "pending")
            word = "approved" if beat["approval"]["decide"] == "approve" else "declined"
            assert waiting_on(memory) == {asker: [beat["approval"]["head"]]}  # the asking chat shows waiting
            _decide(mcp, beat["approval"])
            memory = mcp.http("GET", "/data/customer/cust-nimbus").json()
            assert approval_decided(beat["approval"], memory), f"beat {n}: {beat['approval']['says']}"
            assert waiting_on(memory) == {}  # and stops the moment the head answers
            assert any(note["agent"] == asker and word in note["text"] for note in approval_notes(memory))
        _check_views(mcp, n, memory)
    # The credit is still in force after the month-end review and the auditor's try.
    decisions = mcp.call("auditor", "memory_check", {"subject_id": "tkt-311"})["decisions"]
    assert any("credit" in d["what"].lower() and d["status"] == "in_force" for d in decisions)
    # The invoice went out without the installation line, and only the hold and the auditor were stopped.
    invoices = mcp.call("auditor", "customer_read", {"customer_id": "cust-nimbus"})["invoices"]
    assert next(i for i in invoices if i["id"] == "inv-902")["sent_total"] == 1200000
    assert mcp.http("GET", "/data/insights").json()["stopped"] == 2

    # The hold was declined, so Nimbus is not on hold.
    assert mcp.call("auditor", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is False

    # The extra still works afterwards: Mysuru is off the list, so free installation there is refused.
    extras = {p["id"]: p["extras"] for p in load_config()["panes"]}
    runs = _play(mcp, runner, [{"pane": "sales", "message": extras["sales"][0]["message"]}], [_script(8, mcp)[1]])
    assert met({"pane": "sales", "code": "OUTSIDE_INSTALL_AREA"}, runs)
    assert met({"pane": "sales", "wrote": "promise"}, runs)


def test_the_tests_harness_tokens_cover_every_beat_pane():
    for beat in load_config()["beats"]:
        for run in beat["runs"]:
            assert f"{run['pane'].upper()}_TOKEN" in TOKENS, run["pane"]
