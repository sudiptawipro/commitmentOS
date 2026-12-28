"""Approvals: only a department head decides, over HTTP, never an agent."""

from __future__ import annotations

HOLD = {"customer_id": "cust-nimbus", "invoice_id": "inv-881", "reason": "Invoice 881 is 6 days overdue"}


def _ask_hold(mcp):
    refused = mcp.call("collections", "account_hold", HOLD)
    nxt = refused["error"]["next_action"]
    return mcp.call("collections", nxt["tool"], nxt["arguments"])


def test_agent_cannot_approve(mcp):
    asked = _ask_hold(mcp)
    approval_id = asked["approval_id"]
    # No MCP tool approves anything.
    assert not [t for t in mcp.tools() if "approve" in t and t != "approval_request"]
    # An agent's token can't sign in to the approvals screen...
    resp = mcp.sign_in("collections")
    assert resp.status_code == 403 and resp.json()["error_code"] == "AGENT_CANNOT_APPROVE"
    # ...and can't decide with its bearer token either.
    resp = mcp.http("POST", f"/approvals/{approval_id}/decide", json={"decision": "approve"},
                    headers={"Authorization": "Bearer t-collections"})
    assert resp.status_code == 403 and resp.json()["error_code"] == "AGENT_CANNOT_APPROVE"
    # The wrong head can't decide another team's request.
    assert mcp.sign_in("support_head").status_code == 200
    resp = mcp.http("POST", f"/approvals/{approval_id}/decide", json={"decision": "approve"})
    assert resp.status_code == 403 and resp.json()["error_code"] == "NOT_YOURS"
    # Still pending, account not held.
    approvals = mcp.call("collections", "memory_check", {"subject_id": "inv-881"})["approvals"]
    assert [a["status"] for a in approvals] == ["pending"]
    assert mcp.call("collections", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is False


def test_sales_head_declines_the_hold(mcp):
    approval_id = _ask_hold(mcp)["approval_id"]
    assert mcp.sign_in("sales_head").status_code == 200
    resp = mcp.http("POST", f"/approvals/{approval_id}/decide", json={"decision": "decline", "note": "The ₹40 lakh order closes this week"})
    assert resp.status_code == 200 and resp.json()["status"] == "declined"
    # Decline leaves the plan as it was, and the agent learns the outcome from memory_check.
    check = mcp.call("collections", "memory_check", {"subject_id": "inv-881"})
    assert check["plans"][0]["id"] == "c-seed-plan-881" and check["plans"][0]["status"] == "in_force"
    assert check["approvals"][0]["status"] == "declined"
    assert mcp.call("collections", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is False
    # A decided request can't be decided again.
    again = mcp.http("POST", f"/approvals/{approval_id}/decide", json={"decision": "approve"})
    assert again.status_code == 409


def test_approve_rechecks_the_version(mcp):
    approval_id = _ask_hold(mcp)["approval_id"]
    # Sales changes the plan after the request was made.
    mcp.call("sales", "commitment_update", {"commitment_id": "c-seed-plan-881", "expected_version": 1,
                                            "changes": {"what": "Extra two weeks on invoice 881"}})
    mcp.sign_in("sales_head")
    resp = mcp.http("POST", f"/approvals/{approval_id}/decide", json={"decision": "approve"})
    assert resp.status_code == 200 and resp.json()["status"] == "expired"
    assert mcp.call("collections", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is False


def test_approve_carries_out_the_action(mcp):
    approval_id = _ask_hold(mcp)["approval_id"]
    mcp.sign_in("sales_head")
    resp = mcp.http("POST", f"/approvals/{approval_id}/decide", json={"decision": "approve"})
    assert resp.json()["status"] == "approved"
    assert mcp.call("collections", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is True


def test_head_agrees_to_a_promise_over_the_limit(mcp):
    made = mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
        "value": 15000, "terms": {"waives": "installation", "pincode": "560034"}, "ends_when": "Installation done",
    })
    mcp.sign_in("sales_head")
    resp = mcp.http("POST", f"/approvals/{made['approval']['approval_id']}/decide", json={"decision": "approve"})
    assert resp.json()["target"]["status"] == "in_force"
    promise = mcp.call("billing", "memory_check", {"subject_id": "inv-902"})["promises"][0]
    assert promise["status"] == "in_force" and promise["agreed_by"] == "sales-head"


def test_admin_reset_puts_the_demo_back_and_needs_the_admin_token(mcp):
    mcp.call("support", "commitment_record", {"kind": "learned", "what": "Prefers WhatsApp", "about": ["cust-nimbus"],
                                              "heard_from": "Nimbus ops desk", "applies_when": "Before messaging"})
    assert mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})["count"] == 5
    for token in (None, "t-sales", "t-sales-head"):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        assert mcp.http("POST", "/admin/reset", headers=headers).status_code == 401
    assert mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})["count"] == 5
    resp = mcp.http("POST", "/admin/reset", headers={"Authorization": "Bearer t-admin"})
    assert resp.status_code == 200 and resp.json()["ok"] is True and resp.json()["examples"] is False
    assert mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})["count"] == 0
    assert mcp.call("auditor", "customer_read", {"customer_id": "cust-nimbus"})["ok"] is True
    resp = mcp.http("POST", "/admin/reset?examples=1", headers={"Authorization": "Bearer t-admin"})
    assert resp.json()["examples"] is True
    assert mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})["count"] == 4
    assert "admin" not in " ".join(mcp.tools())


def test_a_promise_sent_with_value_0_still_goes_to_approval(mcp):
    args = {"kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
            "terms": {"waives": "installation", "pincode": "560034"}, "ends_when": "installation is completed"}
    for value in (0, None):
        sent = {**args, "value": value} if value is not None else args
        out = mcp.call("sales", "commitment_record", sent)
        assert out["ok"] is True
        assert out["commitment"]["status"] == "pending" and out["commitment"]["value"] == 15000
        assert out["approval"]["approver"] == "sales-head"
        assert "₹15,000" in out["value_note"]


def test_billing_may_not_record_a_promise(mcp):
    out = mcp.call("billing", "commitment_record", {
        "kind": "promise", "what": "Sent invoice 902 without installation fee", "about": ["inv-902"],
        "ends_when": "invoice 902 is paid"})
    assert out["ok"] is False and out["error"]["error_code"] == "KIND_NOT_ALLOWED"
    assert "doesn't make promises" in out["error"]["next_action"]["instruction"]
    ok = mcp.call("billing", "commitment_record", {
        "kind": "plan", "what": "Chase invoice 881 on Thursday", "about": ["inv-881"], "happens_when": "Thursday 4 PM"})
    assert ok["ok"] is True


def test_a_missing_field_says_which_and_gives_an_example(mcp):
    out = mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
        "terms": {"waives": "installation", "pincode": "560034"}})
    nxt = out["error"]["next_action"]
    assert out["error"]["error_code"] == "VALIDATION_ERROR"
    assert nxt["instruction"].startswith("Add ends_when, such as 'installation is completed'")
    assert nxt["tool"] == "commitment_record" and nxt["arguments"]["ends_when"] == "installation is completed"
    assert nxt["arguments"]["terms"] == {"waives": "installation", "pincode": "560034"}


def test_a_head_decides_inside_the_console(mcp):
    """The console signs a head in once per browser session and decides through the server's own rules."""
    import httpx

    from commitmentos_agent.console import Console, load_config
    from tests.contract.conftest import TOKENS
    from commitmentos_agent.runner import Runner

    approval_id = _ask_hold(mcp)["approval_id"]
    console = Console(load_config(), runner=Runner("http://127.0.0.1:9/mcp", model_factory=lambda: None))
    console.http_client = lambda **kw: httpx.AsyncClient(transport=httpx.ASGITransport(app=mcp.app), **kw)
    console._get_now = lambda path: {"ok": True, "approvals": []}

    def run(coro_fn):
        return mcp.portal.call(coro_fn)

    # Not signed in, or signed in with an agent's token: nothing is decided.
    async def no_head():
        return await console.decide("tab-1", approval_id, "sales-head", "decline")
    assert run(no_head)["ok"] is False

    async def agent_sign_in():
        return await console.head_sign_in("tab-1", TOKENS["COLLECTIONS_TOKEN"])
    assert "agent's token" in run(agent_sign_in)["message"]

    async def head_sign_in():
        return await console.head_sign_in("tab-1", TOKENS["SALES_HEAD_TOKEN"])
    head = run(head_sign_in)["head"]
    assert head["name"] == "Sales head" and console.signed_in_heads("tab-1") == [head]
    assert console.signed_in_heads("tab-2") == []  # another browser is not signed in

    async def decline():
        return await console.decide("tab-1", approval_id, head["id"], "decline", "The 40-lakh order closes this week")
    out = run(decline)
    assert out["ok"] and out["result"]["status"] == "declined"
    check = mcp.call("collections", "memory_check", {"subject_id": "inv-881"})
    assert check["approvals"][0]["status"] == "declined"
    assert mcp.call("collections", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is False


def test_a_credit_cant_skip_the_head_by_being_written_as_a_promise(mcp):
    out = mcp.call("support", "commitment_record", {
        "kind": "promise", "what": "₹10,000 credit for the late Koramangala ovens", "about": ["tkt-311"],
        "terms": {"credit": 10000}, "ends_when": "the credit note is issued"})
    assert out["error"]["error_code"] == "VALIDATION_ERROR"
    nxt = out["error"]["next_action"]
    assert nxt["tool"] == "commitment_record" and nxt["arguments"]["kind"] == "decision"
    assert nxt["arguments"]["terms"]["credit"] == 10000
    # Following the hint, the credit waits on the Support head.
    args = {**nxt["arguments"], "reason": "Six ovens came nine days late"}
    args.pop("ends_when", None)
    made = mcp.call("support", "commitment_record", args)
    assert made["commitment"]["status"] == "pending" and made["approval"]["approver_name"] == "Support head"


def test_a_credit_decision_must_say_how_much(mcp):
    out = mcp.call("support", "commitment_record", {
        "kind": "decision", "what": "Goodwill credit for the late ovens", "about": ["tkt-311"],
        "reason": "Six ovens came nine days late"})
    assert out["error"]["error_code"] == "VALIDATION_ERROR" and out["error"]["details"]["field"] == "terms.credit"
