"""Saved refusals, the customer story and the patterns: read only, over plain HTTP."""

from __future__ import annotations

PROMISE = {"kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
           "terms": {"waives": "installation", "pincode": "560034"}, "ends_when": "installation is completed"}


def test_a_refusal_is_saved_with_who_was_stopped_and_whose_item_was_in_the_way(mcp):
    mcp.call("sales", "commitment_record", PROMISE)
    out = mcp.call("billing", "invoice_send", {"invoice_id": "inv-902"})
    assert out["error"]["error_code"] == "PROMISE_IN_FORCE"
    data = mcp.http("GET", "/data/insights").json()
    assert data["stopped"] == 1
    assert data["by_rule"][0] == {"code": "PROMISE_IN_FORCE", "words": "A promise is in force", "count": 1}
    assert data["crossings"] == [{"stopped": "finance", "stopped_name": "Finance", "blocked_by": "sales",
                                  "blocked_by_name": "Sales", "count": 1}]
    recent = data["recent"][0]
    assert recent["agent"] == "billing-agent" and recent["subject_ids"] == ["inv-902"]
    assert recent["next_tool"] == "invoice_send"


def test_insights_show_what_waits_on_a_head_and_each_heads_answers(mcp):
    rec = mcp.call("sales", "commitment_record", PROMISE)
    data = mcp.http("GET", "/data/insights").json()
    assert [w["approver"] for w in data["waiting"]] == ["sales-head"]
    assert data["waiting"][0]["value"] == 15000 and data["waiting"][0]["waiting_minutes"] is not None
    mcp.sign_in("sales_head")
    resp = mcp.http("POST", f"/approvals/{data['waiting'][0]['id']}/decide", json={"decision": "approve"})
    assert resp.status_code == 200, resp.text
    data = mcp.http("GET", "/data/insights").json()
    assert data["waiting"] == []
    sales = next(h for h in data["heads"] if h["id"] == "sales-head")
    assert sales["approved"] == 1 and sales["declined"] == 0


def test_customer_story_tells_each_team_what_to_respect(mcp):
    mcp.call("sales", "commitment_record", PROMISE)
    mcp.call("billing", "invoice_send", {"invoice_id": "inv-902"})
    data = mcp.http("GET", "/data/customer/cust-nimbus").json()
    teams = {t["team"]: t["items"] for t in data["before_you_act"]}
    finance = [i["rule"] for i in teams["finance"]]
    assert any(r.startswith("Keep Sales's promise: Free installation") for r in finance)
    collections = [i["rule"] for i in teams["finance"]]
    assert "Don't work against Sales's plan" in collections
    assert any("lunch rush" in r for r in collections)
    assert not any(i["owner"] == "sales" for i in teams["sales"])  # a team isn't told about its own items
    assert data["counts"]["promise"] == 1 and data["counts"]["plan"] == 1
    kinds = [t["kind"] for t in data["timeline"]]
    assert "refusal" in kinds and "event" in kinds
    assert [t["at"] for t in data["timeline"]] == sorted(t["at"] for t in data["timeline"])
    inv = next(r for r in data["records"] if r["id"] == "inv-902")
    assert inv["for"] == ["ord-nimbus-40"]
    order = next(r for r in data["records"] if r["id"] == "ord-nimbus-40")
    assert any(i["kind"] == "promise" for i in order["items"])
    assert data["approvals"][0]["waiting_minutes"] is not None


def test_typos_are_saved_but_not_counted_as_stops(mcp):
    mcp.call("sales", "commitment_record", {"kind": "promise", "what": "x", "about": ["ord-nimbus-40"]})
    data = mcp.http("GET", "/data/insights").json()
    assert data["refusals"] == 1 and data["stopped"] == 0


def test_insights_do_not_add_a_tool_and_saving_a_refusal_changes_no_memory(mcp):
    before = mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})["count"]
    mcp.call("auditor", "commitment_close", {"commitment_id": "c-seed-credit-311", "outcome": "withdrawn",
                                             "expected_version": 1, "reason": "x"})
    assert mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})["count"] == before
    assert len(mcp.tools()) == 15
    data = mcp.http("GET", "/data/insights").json()
    assert data["recent"][0]["code"] == "PERMISSION_DENIED_READ_ONLY"
    assert mcp.http("GET", "/data/customer/nope").status_code == 404


def test_a_reset_starts_insights_from_nothing(mcp):
    out = mcp.call("sales", "commitment_record", {"kind": "handling", "what": "Account is answering Nimbus",
                                                     "about": ["tkt-311"]})
    assert out["error"]["error_code"] == "ALREADY_HANDLED"  # Customer care's seeded handling is in the way
    before = mcp.http("GET", "/data/insights").json()
    assert before["refusals"] >= 1 and before["since"]
    resp = mcp.http("POST", "/admin/reset", headers={"Authorization": "Bearer t-admin"})
    assert resp.json()["ok"]
    after = mcp.http("GET", "/data/insights").json()
    assert after["refusals"] == 0 and after["stopped"] == 0 and after["waiting"] == []
    assert after["since"] >= before["since"]


def test_insights_know_each_item_as_it_stands_now(mcp):
    assert mcp.http("POST", "/admin/reset", headers={"Authorization": "Bearer t-admin"}).json()["ok"]
    made = mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
        "terms": {"waives": "installation", "pincode": "560034"}, "ends_when": "installation is completed"})
    cid = made["commitment"]["id"]
    assert mcp.http("GET", "/data/insights").json()["items"][cid]["status"] == "pending"
    mcp.sign_in("sales_head")
    mcp.http("POST", f"/approvals/{made['approval']['approval_id']}/decide", json={"decision": "approve"})
    item = mcp.http("GET", "/data/insights").json()["items"][cid]
    assert item == {"what": "Free installation on the 40-oven order", "status": "in_force", "agreed_by": "Sales head"}


def test_usage_holds_counts_that_match_insights_and_no_text_from_the_memory(mcp):
    mcp.call("sales", "commitment_record", PROMISE)
    mcp.call("billing", "invoice_send", {"invoice_id": "inv-902"})  # stopped by the promise
    mcp.call("sales", "commitment_record", {"kind": "promise", "what": "x", "about": ["ord-nimbus-40"]})  # a typo, not a stop
    insights = mcp.http("GET", "/data/insights").json()
    usage = mcp.http("GET", "/data/usage").json()
    assert set(usage) == {"ok", "since", "saved", "stopped", "waiting"}
    assert usage["stopped"] == {"PROMISE_IN_FORCE": 1} and insights["stopped"] == 1 and insights["refusals"] == 2
    assert usage["waiting"] == len(insights["waiting"]) == 1
    assert sum(usage["saved"].values()) == len(insights["items"]) > 1
    assert usage["since"] == insights["since"]
    assert all(type(n) is int for n in [*usage["saved"].values(), *usage["stopped"].values(), usage["waiting"]])
