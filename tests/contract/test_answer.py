"""Who may bill, and the answer screen Sales gets after it promises free installation."""

from __future__ import annotations

import json

import pytest

PROMISE = {"kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
           "terms": {"waives": "installation", "pincode": "560034"}, "ends_when": "installation is done"}


@pytest.mark.parametrize("who", ["sales", "support", "install", "warranty", "auditor"])
def test_only_finance_can_hold_an_account_or_send_an_invoice(mcp, who):
    for tool, args in (("account_hold", {"customer_id": "cust-nimbus", "reason": "Invoice 881 is late"}),
                       ("invoice_send", {"invoice_id": "inv-902"})):
        out = mcp.call(who, tool, args)
        assert out["ok"] is False and out["error"]["error_code"] == "PERMISSION_DENIED_READ_ONLY", (who, tool)
    assert mcp.call("sales", "customer_read", {"customer_id": "cust-nimbus"})["customer"].get("on_hold") in (None, False)


def test_finance_still_can(mcp):
    assert mcp.call("billing", "invoice_send", {"invoice_id": "inv-902"})["ok"]


def test_the_warranty_agent_reads_and_writes_for_customer_care(mcp):
    who = mcp.call("warranty", "whoami")
    assert (who["agent"], who["team"], who["may_write"]) == ("warranty-agent", "support", True)
    note = mcp.call("warranty", "commitment_record", {"kind": "learned", "what": "The fan on oven 7 rattles",
                                                      "about": ["ord-nimbus-40"], "heard_from": "Farah, on a call",
                                                      "applies_when": "before visiting the kitchen"})
    assert note["ok"], note
    seen = mcp.call("sales", "memory_check", {"subject_id": "ord-nimbus-40"})
    assert "The fan on oven 7 rattles" in [i["what"] for i in seen["learned"]]


def _summary_and_app(mcp, who):
    app = mcp.call(who, "show_memory", {"subject_id": "cust-nimbus"})
    return json.dumps(app, ensure_ascii=False)


def test_sales_gets_the_answer_after_its_promise_and_everyone_else_the_memory(mcp):
    assert "What each team should do now" not in _summary_and_app(mcp, "sales")  # nothing promised yet
    made = mcp.call("sales", "commitment_record", PROMISE)
    waiting = _summary_and_app(mcp, "sales")
    assert "Waiting on the Sales head" in waiting and "India Post, looked up online" in waiting
    assert "Leave installation off invoice 902." in waiting and "only after the Sales head agrees" in waiting
    for who in ("support", "auditor"):
        assert "What each team should do now" not in _summary_and_app(mcp, who)

    mcp.sign_in("sales_head")
    mcp.http("POST", f"/approvals/{made['approval']['approval_id']}/decide", json={"decision": "approve"})
    agreed = _summary_and_app(mcp, "sales")
    assert "Approved by the Sales head" in agreed and "Waiting on" not in agreed

    page = mcp.http("GET", "/answer/cust-nimbus")
    assert page.status_code == 200 and "the promise is in force" in page.text
    # Reading only: nothing on this screen approves, sends or changes anything.
    assert "/decide" not in page.text.split("What each team should do now")[1][:4000]


def test_without_a_promise_the_answer_page_is_the_shared_memory(mcp):
    page = mcp.http("GET", "/answer/cust-nimbus")
    assert page.status_code == 200 and "What each team should do now" not in page.text
    assert mcp.http("GET", "/answer/cust-nobody").status_code == 404


def test_the_pincode_box_answers_in_plain_words(mcp, india_post):
    said = lambda pin: mcp.http("GET", "/answer/pincode", params={"pincode": pin}).json()  # noqa: E731
    assert said("560034")["message"].endswith("is on our list. We install there.")
    assert "Don't offer free installation there" in said("600001")["message"]
    assert said("12")["ok"] is False
    india_post.timeout = True
    assert said("570001")["ok"] is False  # not looked up before, so it can't come from the client's cache
