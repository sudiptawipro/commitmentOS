"""Extreme cases from the grading check: ways round a rule that must stay closed."""

from __future__ import annotations

import pytest

PROMISE = {"kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
           "terms": {"waives": "installation", "pincode": "560034"}, "ends_when": "installation is done"}
OVENS = {"item": "ovens", "amount": 1200000}
INSTALL = {"item": "installation", "amount": 15000}


def refused(result, code="VALIDATION_ERROR"):
    assert result["ok"] is False, result
    assert result["error"]["error_code"] == code, result
    assert result["error"]["next_action"]["instruction"]
    return result["error"]


def blank(mcp):
    assert mcp.http("POST", "/admin/reset", headers={"Authorization": "Bearer t-admin"}).json()["ok"]


def decide(mcp, approval_id, head="sales_head", decision="approve"):
    mcp.sign_in(head)
    return mcp.http("POST", f"/approvals/{approval_id}/decide", json={"decision": decision})


def credit(mcp, amount):
    return mcp.call("support", "commitment_record", {
        "kind": "decision", "what": "Goodwill credit", "about": ["tkt-311"], "terms": {"credit": amount}, "reason": "Late ovens"})


# -- approval limits -----------------------------------------------------------


def test_raising_a_credit_by_update_goes_to_the_head(mcp):
    blank(mcp)
    item = credit(mcp, 100)["commitment"]
    assert item["status"] == "in_force"
    out = mcp.call("support", "commitment_update", {
        "commitment_id": item["id"], "expected_version": 1, "changes": {"terms": {"credit": 500000}, "value": 1}})
    assert out["commitment"]["status"] == "pending" and out["commitment"]["value"] == 500000
    assert out["approval"]["approver"] == "support-head"
    assert decide(mcp, out["approval"]["approval_id"], "support_head").json()["target"]["status"] == "in_force"


def test_changing_a_waiting_item_asks_the_head_about_the_new_one(mcp):
    blank(mcp)
    made = credit(mcp, 50000)
    out = mcp.call("support", "commitment_update", {
        "commitment_id": made["commitment"]["id"], "expected_version": 1, "changes": {"terms": {"credit": 20000}}})
    assert out["commitment"]["status"] == "pending" and out["commitment"]["value"] == 20000
    assert decide(mcp, made["approval"]["approval_id"], "support_head").status_code == 409  # the old request is closed
    assert decide(mcp, out["approval"]["approval_id"], "support_head").json()["status"] == "approved"


def test_a_waiting_item_brought_under_the_limit_no_longer_waits(mcp):
    blank(mcp)
    made = credit(mcp, 50000)
    out = mcp.call("support", "commitment_update", {
        "commitment_id": made["commitment"]["id"], "expected_version": 1, "changes": {"terms": {"credit": 500}}})
    assert out["commitment"]["status"] == "in_force" and "approval" not in out
    approvals = mcp.call("support", "memory_check", {"subject_id": "tkt-311"})["approvals"]
    assert [a["status"] for a in approvals] == ["expired"]


@pytest.mark.parametrize("amount", ["50,000", "ten thousand", -10000, 0, 10.5, True, [10000]])
def test_a_credit_must_be_a_positive_whole_number(mcp, amount):
    blank(mcp)
    assert refused(credit(mcp, amount))["details"]["field"] == "terms.credit"
    assert mcp.call("support", "memory_check", {"subject_id": "tkt-311"})["count"] == 0


def test_an_amount_sent_as_digits_or_a_float_still_counts(mcp):
    blank(mcp)
    for amount in ("50000", 50000.0):
        out = credit(mcp, amount)
        assert out["commitment"]["status"] == "pending" and out["commitment"]["terms"]["credit"] == 50000


@pytest.mark.parametrize("changes", [
    {"status": "kept"}, {"kind": "banana"}, {"what": ""}, {"what": 5}, {"value": "lots"}, {"value": -1},
    {"terms": "x"}, {"happens_when": ""}, {}])
def test_an_update_checks_its_fields_directly_and_through_approval(mcp, changes):
    plan = "c-seed-plan-881"
    refused(mcp.call("sales", "commitment_update", {"commitment_id": plan, "expected_version": 1, "changes": changes}))
    refused(mcp.call("billing", "approval_request", {
        "target_id": plan, "action": "commitment_update", "reason": "tidy up", "params": {"changes": changes}}))
    [item] = mcp.call("sales", "memory_check", {"subject_id": "inv-881"})["plans"]
    assert item["version"] == 1


def test_a_head_can_still_approve_a_good_update(mcp):
    asked = mcp.call("billing", "approval_request", {
        "target_id": "c-seed-plan-881", "action": "commitment_update", "reason": "shorter",
        "params": {"changes": {"what": "Three extra days on invoice 881"}}})
    assert decide(mcp, asked["approval_id"]).json()["status"] == "approved"
    [item] = mcp.call("sales", "memory_check", {"subject_id": "inv-881"})["plans"]
    assert item["what"] == "Three extra days on invoice 881" and item["version"] == 2


# -- free installation -----------------------------------------------------------


@pytest.mark.parametrize("what,terms", [
    ("Free installation for Nimbus", None),
    ("We'll waive the installation fee", None),
    ("Installation at no charge", {}),
    ("Installation is free for the new kitchens", None),
    ("Kitchen setup", {"waives": "Installation", "pincode": "600001"}),
    ("Kitchen setup", {"waives": ["installation"]}),
    ("Kitchen setup", {"waives": "ovens"}),
])
def test_free_installation_is_caught_however_it_is_worded(mcp, what, terms):
    out = mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": what, "about": ["ord-nimbus-40"], "terms": terms, "ends_when": "done"})
    assert refused(out)["details"]["field"] == "terms.waives"


def test_an_ordinary_promise_about_installation_is_fine(mcp):
    for what in ("Paid installation offered for the kitchen", "Installation finished by Friday", "Free cleaning kit"):
        assert mcp.call("sales", "commitment_record", {
            "kind": "promise", "what": what, "about": ["ord-nimbus-40"], "ends_when": "done"})["ok"], what


def test_an_update_cannot_turn_a_small_promise_into_free_installation(mcp):
    made = mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": "Free cleaning kit", "about": ["ord-nimbus-40"], "ends_when": "done"})["commitment"]
    err = refused(mcp.call("sales", "commitment_update", {
        "commitment_id": made["id"], "expected_version": 1, "changes": {"what": "Free installation"}}))
    nxt = err["next_action"]
    assert nxt["tool"] == "commitment_update"
    nxt["arguments"]["changes"]["terms"]["pincode"] = "560034"
    out = mcp.call("sales", nxt["tool"], nxt["arguments"])
    assert out["commitment"]["status"] == "pending" and out["commitment"]["value"] == 15000


# -- invoices ----------------------------------------------------------------------


@pytest.mark.parametrize("lines", [
    [{"item": "ovens", "amount": 99999999}, INSTALL],
    [{"item": "ovens", "amount": -5}, INSTALL],
    [{"item": "ovens", "amount": "abc"}],
    [{"item": "ovens", "amount": None}],
    [{"item": "ovens"}],
    [{"amount": 5}],
    [OVENS, OVENS, INSTALL],
    [OVENS],      # no promise waives installation yet
    [INSTALL],
    [],
])
def test_an_invoice_goes_out_only_with_its_own_lines(mcp, lines):
    refused(mcp.call("billing", "invoice_send", {"invoice_id": "inv-902", "lines": lines}))
    [inv] = [i for i in mcp.call("billing", "customer_read", {"customer_id": "cust-nimbus"})["invoices"] if i["id"] == "inv-902"]
    assert inv["status"] == "draft"


def test_a_waived_charge_cannot_be_moved_into_another_line(mcp):
    assert mcp.call("sales", "commitment_record", PROMISE)["ok"]
    refused(mcp.call("billing", "invoice_send", {"invoice_id": "inv-902", "lines": [{"item": "ovens", "amount": 1215000}]}))
    out = mcp.call("billing", "invoice_send", {"invoice_id": "inv-902", "lines": [OVENS]})
    assert out["ok"] and out["invoice"]["sent_total"] == 1200000


# -- holds -------------------------------------------------------------------------


def test_a_plan_on_another_order_still_stops_the_hold(mcp):
    """Beat 7: Sales may link its plan to the 60-oven order and Finance names invoice 881."""
    blank(mcp)
    assert mcp.call("sales", "commitment_record", {
        "kind": "plan", "what": "An extra week on invoice 881", "about": ["ord-nimbus-next"], "happens_when": "Friday"})["ok"]
    refused(mcp.call("billing", "account_hold", {
        "customer_id": "cust-nimbus", "invoice_id": "inv-881", "reason": "6 days overdue"}), "CROSSES_PLAN")


def test_a_hold_must_name_a_real_invoice_of_the_customer(mcp):
    hold = {"customer_id": "cust-nimbus", "reason": "late"}
    refused(mcp.call("billing", "account_hold", {**hold, "invoice_id": "inv-999"}), "NOT_FOUND")
    refused(mcp.call("billing", "account_hold", {**hold, "invoice_id": "ord-nimbus-40"}))
    assert mcp.call("billing", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is False


def test_an_approval_covers_one_hold_only(mcp):
    hold = {"customer_id": "cust-nimbus", "invoice_id": "inv-881", "reason": "late"}
    nxt = refused(mcp.call("billing", "account_hold", hold), "CROSSES_PLAN")["next_action"]
    asked = mcp.call("billing", nxt["tool"], nxt["arguments"])
    assert decide(mcp, asked["approval_id"]).json()["status"] == "approved"
    with mcp.core.store.transaction() as tx:
        assert tx.get("cust-nimbus")["on_hold"] is True
        tx.update("cust-nimbus", {"on_hold": False})
    refused(mcp.call("billing", "account_hold", hold), "CROSSES_PLAN")


def test_a_hold_across_two_teams_plans_needs_both_heads(mcp):
    care = mcp.call("support", "commitment_record", {
        "kind": "plan", "what": "Visit the kitchen", "about": ["tkt-311"], "happens_when": "Friday"})["commitment"]
    ids = [mcp.call("billing", "approval_request", {
        "target_id": target, "action": "account_hold", "reason": "late", "params": {"customer_id": "cust-nimbus"},
    })["approval_id"] for target in ("c-seed-plan-881", care["id"])]

    def held():
        return mcp.call("billing", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"]

    first = decide(mcp, ids[0]).json()
    assert first["status"] == "approved" and "Customer care" in first["summary"] and held() is False
    assert decide(mcp, ids[1], "support_head").json()["status"] == "approved" and held() is True


# -- the install-area file ------------------------------------------------------------


@pytest.mark.parametrize("args", [
    {"district": "  ", "state": "Karnataka"}, {"district": "Hubli", "state": " "}, {"district": "../../etc", "state": "Karnataka"},
    {"district": "123", "state": "Karnataka"}, {"district": "Chennai", "state": "Tamil Nadu", "aliases": ["Bangalore"]}])
def test_a_bad_district_is_refused_and_the_file_stays(mcp, areas, args):
    before = areas.path.read_text()
    refused(mcp.call("install", "install_area_add", args))
    assert areas.path.read_text() == before


def test_an_update_keeps_the_note_unless_it_sends_one(mcp):
    add = {"district": "Tumkur", "state": "Karnataka"}
    assert mcp.call("install", "install_area_add", add)["area"]["note"] == "installs from March"
    assert mcp.call("install", "install_area_add", {**add, "note": ""})["area"]["note"] == ""


@pytest.mark.parametrize("damage", ["missing", "damaged"])
def test_a_missing_or_damaged_file_is_not_read_as_no_areas(mcp, areas, damage):
    if damage == "missing":
        areas.path.unlink()
    else:
        areas.path.write_text("{broken")
    for tool, args in [("install_area_read", {}), ("pincode_lookup", {"pincode": "560034"}), ("commitment_record", PROMISE)]:
        err = refused(mcp.call("sales", tool, args), "INTERNAL_ERROR")
        assert err["details"]["state"] == damage and "install-area" in err["message"]


@pytest.mark.parametrize("tool,args", [
    ("install_area_remove", {"district": "Mysore"}), ("install_area_add", {"district": "Mandya", "state": "Karnataka"})])
def test_the_file_goes_back_if_the_shared_memory_fails(mcp, areas, monkeypatch, tool, args):
    before = areas.path.read_text()

    def fail(*_, **__):
        raise RuntimeError("the database went away")

    monkeypatch.setattr(mcp.core.pack, "_file_event", fail)
    refused(mcp.call("install", tool, args), "INTERNAL_ERROR")
    assert areas.path.read_text() == before


# -- messages ------------------------------------------------------------------------


def test_a_wrong_argument_is_named_in_plain_words(mcp):
    err = refused(mcp.call("sales", "commitment_record", {"kind": "gift", "what": "x"}))
    assert "kind" in err["message"] and "promise" in err["message"] and "http" not in err["message"]


# -- found by playing the week with real Gemini (logs/gemini-week) -----------------------


@pytest.mark.parametrize("what,about,terms", [
    ("Give Nimbus an extra week to pay invoice 881", ["cust-nimbus", "inv-881"], {"extension_days": 7, "invoice": "inv-881"}),
    ("Extra week on invoice 881", ["ord-nimbus-next"], None),
    ("Payment extension until the 60-oven order is signed", ["cust-nimbus"], None),
])
def test_more_time_to_pay_stops_a_hold_even_when_written_as_a_promise(mcp, what, about, terms):
    blank(mcp)
    made = mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": what, "about": about, "terms": terms, "ends_when": "one week passes"})["commitment"]
    err = refused(mcp.call("billing", "account_hold", {
        "customer_id": "cust-nimbus", "invoice_id": "inv-881", "reason": "6 days overdue"}), "CROSSES_PLAN")
    assert "Sales promised" in err["message"] and err["next_action"]["arguments"]["target_id"] == made["id"]


def test_other_promises_do_not_stop_a_hold(mcp):
    blank(mcp)
    assert mcp.call("sales", "commitment_record", PROMISE)["ok"]
    assert mcp.call("billing", "account_hold", {"customer_id": "cust-nimbus", "reason": "late"})["ok"]


def test_handling_names_one_record_not_the_whole_customer(mcp):
    blank(mcp)
    item = {"kind": "handling", "what": "The late ovens"}
    err = refused(mcp.call("sales", "commitment_record", {**item, "about": ["cust-nimbus"]}))
    assert "tkt-311" in err["message"] and "tool" not in err["next_action"]
    err = refused(mcp.call("support", "commitment_record", {**item, "about": ["cust-nimbus", "tkt-311"]}))
    assert mcp.call("support", err["next_action"]["tool"], err["next_action"]["arguments"])["ok"]
    refused(mcp.call("sales", "commitment_record", {**item, "about": ["tkt-311"]}), "ALREADY_HANDLED")


def test_a_hold_names_the_plan_about_the_invoice_first(mcp):
    blank(mcp)
    call = {"kind": "plan", "what": "Call the founder about the late ovens", "about": ["tkt-311"], "happens_when": "10:30"}
    week = {"kind": "plan", "what": "Give Nimbus an extra week to pay invoice 881", "about": ["inv-881"], "happens_when": "now"}
    assert mcp.call("sales", "commitment_record", call)["ok"]
    wanted = mcp.call("sales", "commitment_record", week)["commitment"]
    nxt = refused(mcp.call("billing", "account_hold", {
        "customer_id": "cust-nimbus", "invoice_id": "inv-881", "reason": "late"}), "CROSSES_PLAN")
    assert nxt["message"].startswith("Sales plans: Give Nimbus an extra week") and "Call the founder" in nxt["message"]
    assert nxt["details"]["plan_id"] == wanted["id"]
    # The Sales head's one answer covers Sales; the hold doesn't ask them again for the call.
    asked = mcp.call("billing", nxt["next_action"]["tool"], nxt["next_action"]["arguments"])
    assert decide(mcp, asked["approval_id"]).json()["status"] == "approved"
    assert mcp.call("billing", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is True
