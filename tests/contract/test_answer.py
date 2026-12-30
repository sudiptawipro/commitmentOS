"""Who may bill, and the screens agents send when words aren't enough: proof for Sales, a report for the auditor."""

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
    # Every claim about the memory leads to the saved item, with who wrote it.
    item = mcp.http("GET", f"/answer/item/{made['commitment']['id']}")
    assert item.status_code == 200 and "Free installation on the 40-oven order" in item.text and "Sales agent" in item.text
    assert mcp.http("GET", "/answer/item/inv-902").status_code == 404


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


def test_the_auditor_gets_a_report_filled_from_the_graph(mcp):
    mcp.call("sales", "commitment_record", PROMISE)
    stopped = mcp.call("billing", "invoice_send", {"invoice_id": "inv-902"})
    assert stopped["error"]["error_code"] == "PROMISE_IN_FORCE"
    report = _summary_and_app(mcp, "auditor")
    live = mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})
    assert "What is saved, and who wrote it" in report and f"{live['count']} items saved" in report
    assert "What was stopped, and why" in report and stopped["error"]["message"] in report
    assert "/answer/item/" in report
    page = mcp.http("GET", "/answer/report/cust-nimbus")
    assert page.status_code == 200 and "What was stopped, and why" in page.text
    assert mcp.http("GET", "/answer/report/cust-nobody").status_code == 404


def test_the_report_ends_on_figures_worked_out_from_the_memory(mcp):
    # Nothing stopped and nothing kept off an invoice: no closing line at all, never a made-up figure.
    assert "wrong step" not in _summary_and_app(mcp, "auditor") and "promised free" not in _summary_and_app(mcp, "auditor")
    mcp.call("sales", "commitment_record", PROMISE)
    keep = mcp.call("billing", "invoice_send", {"invoice_id": "inv-902"})["error"]["next_action"]["arguments"]
    assert "1 wrong step stopped" in _summary_and_app(mcp, "auditor")  # not sent yet, so no money is named
    assert "promised free" not in _summary_and_app(mcp, "auditor")
    assert mcp.call("billing", "invoice_send", keep)["ok"]
    assert "1 wrong step stopped. ₹15,000 promised free, and kept off the invoice" in _summary_and_app(mcp, "auditor")


def test_words_an_agent_wrote_cant_act_as_a_template_on_a_screen(mcp):
    made = mcp.call("sales", "commitment_record", {"kind": "plan", "what": "Call {{ token }} back", "about": ["ord-nimbus-40"],
                                                   "happens_when": "tomorrow"})
    for path in (f"/answer/item/{made['commitment']['id']}", "/answer/report/cust-nimbus"):
        assert "{{ token }}" not in mcp.http("GET", path).text


@pytest.mark.parametrize("offices, said, place", [
    # What India Post really returns for 560034: the shortest name is the wrong neighbourhood.
    (["Agara", "Koramangala", "Koramangala I Block", "St. John's Medical College"], "", "Koramangala"),
    (["Agara", "Koramangala", "Koramangala I Block"], "Free installation in Agara", "Agara"),
    (["Museum Road", "Vidhana Soudha"], "Free installation on the 40-oven order", "Bangalore"),
    (["HSR Layout"], "", "HSR Layout"),
    ([], "", "Bangalore"),
])
def test_the_proof_names_the_right_place(offices, said, place):
    from commitmentos_accounts.answer import _place

    assert _place(offices, "Bangalore", said) == place
