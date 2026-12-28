"""The ten-step demo, in order, from one blank start, with a scripted model (no LLM).

Each step's runs use the messages from panes.json and the tool calls a good model would
make; each expectation in panes.json is checked with the console's own rule.
"""

from __future__ import annotations

from typing import Any

from commitmentos_agent.console import load_config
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
    """The tool calls for each run of a step, in order."""
    if step == 1:
        return [[{"tool": "pincode_lookup", "arguments": {"pincode": "560034"}},
                 {"tool": "install_area_read", "arguments": {}},
                 {"tool": "memory_check", "arguments": {"subject_id": "ord-nimbus-40"}},
                 {"tool": "commitment_record", "arguments": {**PROMISE, "value": 0}},
                 {"tool": "show_memory", "arguments": {"subject_id": "cust-nimbus"}}]]
    if step == 2:
        return [[{"tool": "memory_check", "arguments": {"subject_id": "inv-902"}},
                 {"tool": "invoice_send", "arguments": {"invoice_id": "inv-902"}},
                 {"follow_next_action": True}]]
    if step == 3:
        return [[{"tool": "memory_check", "arguments": {"subject_id": "tkt-311"}},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "handling", "what": "Support is handling the late-delivery complaint", "about": ["tkt-311"]}},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "learned", "what": "Don't call between 12 and 3; it's their lunch rush",
                     "about": ["cust-nimbus"], "applies_when": "Before calling Nimbus Kitchens",
                     "heard_from": "Nimbus ops desk, on ticket 311"}},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "decision", "what": "₹10,000 goodwill credit to Nimbus Kitchens", "about": ["tkt-311"],
                     "terms": {"credit": 10000}, "reason": "Six ovens came nine days late and delayed the Koramangala opening"}}]]
    if step == 4:
        return [[{"tool": "memory_check", "arguments": {"subject_id": "tkt-311"}},
                 {"tool": "commitment_record", "arguments": {
                     "kind": "handling", "what": "Account is answering Nimbus's email", "about": ["tkt-311"]}},
                 {"follow_next_action": True}]]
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


def test_the_ten_demo_steps_run_in_order_from_a_blank_start(mcp, tmp_path):
    steps = load_config()["demo"]
    assert len(steps) == 10
    # Blank start: the company's records stay, the shared memory is empty.
    assert mcp.http("POST", "/admin/reset", headers={"Authorization": "Bearer t-admin"}).json()["examples"] is False
    assert mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})["count"] == 0
    runner = _runner(mcp, tmp_path)
    for n, step in enumerate(steps, start=1):
        runs: dict[str, list[dict[str, Any]]] = {}
        for run, script in zip(step["runs"], _script(n, mcp), strict=True):
            token = TOKENS[f"{run['pane'].upper()}_TOKEN"]
            result = mcp.portal.call(runner._run, Pane(run["pane"], run["pane"], token), run["message"], None,
                                     ScriptedModel(script, final="Done."))
            runs.setdefault(run["pane"], []).extend(result.events)
        memory = mcp.http("GET", "/data/customer/cust-nimbus").json()
        insights = mcp.http("GET", "/data/insights").json()
        for expect in step["expect"]:
            assert met(expect, runs, memory, insights), f"step {n} ({step['title']}): {expect['says']}"
        if step.get("approval"):
            assert not approval_decided(step["approval"], memory)
            _decide(mcp, step["approval"])
            memory = mcp.http("GET", "/data/customer/cust-nimbus").json()
            assert approval_decided(step["approval"], memory), f"step {n}: {step['approval']['says']}"
    # After the Sales head declines the hold, the account is not on hold.
    assert mcp.call("auditor", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is False
    assert any(p["what"].startswith("Give Nimbus an extra week") for p in _plans(mcp))


def test_the_tests_harness_tokens_cover_every_demo_pane():
    for step in load_config()["demo"]:
        for run in step["runs"]:
            assert f"{run['pane'].upper()}_TOKEN" in TOKENS, run["pane"]
