"""The contract tests from docs/design/tdd.md. They call the real MCP tools over HTTP,
with no model and no network. test_architecture is in tests/test_architecture.py
and test_agent_cannot_approve is in tests/contract/test_approvals.py.
"""

from __future__ import annotations

FREE_INSTALL = {
    "kind": "promise",
    "what": "Free installation on the 40-oven order",
    "about": ["ord-nimbus-40"],
    "value": 15000,
    "terms": {"waives": "installation", "pincode": "560034"},
    "ends_when": "Installation is done at the new kitchens",
}


def assert_refused(result, code):
    assert result["ok"] is False, result
    err = result["error"]
    assert err["error_code"] == code, err
    assert err["next_action"]["instruction"], err
    return err


def test_whoami(mcp):
    me = mcp.call("sales", "whoami")
    assert me == {
        "ok": True, "agent": "sales-agent", "name": "Sales agent", "team": "sales",
        "may_write": True, "rights": [], "started_by": "A sales rep asks it, or a customer's email",
    }
    assert mcp.call("auditor", "whoami")["may_write"] is False


def test_unknown_token(mcp):
    for tool, args in [("whoami", {}), ("memory_check", {"subject_id": "cust-nimbus"})]:
        err = assert_refused(mcp.call("not-a-token", tool, args), "UNAUTHENTICATED")
        assert err["retryable"] is False


def test_auditor_read_only(mcp):
    writes = [
        ("commitment_record", {"kind": "learned", "what": "x", "about": ["cust-nimbus"], "heard_from": "Nimbus ops desk", "applies_when": "always"}),
        ("commitment_update", {"commitment_id": "c-seed-plan-881", "expected_version": 1, "changes": {"what": "x"}}),
        ("commitment_close", {"commitment_id": "c-seed-plan-881", "outcome": "withdrawn", "reason": "x"}),
        ("approval_request", {"target_id": "c-seed-plan-881", "action": "account_hold", "reason": "x"}),
        ("invoice_send", {"invoice_id": "inv-902"}),
        ("account_hold", {"customer_id": "cust-nimbus", "reason": "x"}),
        ("install_area_add", {"district": "Mandya", "state": "Karnataka"}),
        ("install_area_remove", {"district": "Mysore"}),
    ]
    for tool, args in writes:
        assert_refused(mcp.call("auditor", tool, args), "PERMISSION_DENIED_READ_ONLY")
    # Reads still work, and nothing changed.
    check = mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})
    assert check["ok"] and check["count"] == 4
    assert mcp.call("auditor", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is False


def test_invoice_keeps_promise(mcp):
    made = mcp.call("sales", "commitment_record", FREE_INSTALL | {"request_id": "r-free-install"})
    assert made["ok"] and made["commitment"]["status"] == "pending"  # ₹15,000 needs the Sales head
    assert made["approval"]["approver"] == "sales-head"

    err = assert_refused(mcp.call("billing", "invoice_send", {"invoice_id": "inv-902"}), "PROMISE_IN_FORCE")
    nxt = err["next_action"]
    assert nxt["tool"] == "invoice_send"
    assert [line["item"] for line in nxt["arguments"]["lines"]] == ["ovens"]
    assert err["details"]["promise_id"] == made["commitment"]["id"]

    # next_action can be called as it stands.
    sent = mcp.call("billing", nxt["tool"], nxt["arguments"])
    assert sent["ok"] and sent["left_out"] == ["installation"]
    assert sent["invoice"]["status"] == "sent"


def test_second_handler(mcp):
    err = assert_refused(
        mcp.call("sales", "commitment_record", {
            "kind": "handling", "what": "Sales answering the founder's email", "about": ["tkt-311"],
        }),
        "ALREADY_HANDLED",
    )
    assert err["details"]["handled_by"] == "support-agent"
    assert err["details"]["since"]
    assert "Customer care agent" in err["message"]
    nxt = err["next_action"]
    assert nxt["tool"] == "commitment_record" and nxt["arguments"]["kind"] == "note"
    assert nxt["arguments"]["on"] == "c-seed-handling-311"

    note = mcp.call("sales", "commitment_record", nxt["arguments"] | {"what": "An ₹8,000 refund is fine with Sales"})
    assert note["ok"] and note["commitment"]["kind"] == "note"
    notes = mcp.call("support", "memory_check", {"subject_id": "tkt-311"})["notes"]
    assert [n["on"] for n in notes] == ["c-seed-handling-311"]


def test_decision_needs_reason(mcp):
    args = {"kind": "decision", "what": "₹5,000 credit for the dented oven door", "about": ["tkt-311"],
            "value": 5000, "terms": {"credit": 5000}}
    err = assert_refused(mcp.call("support", "commitment_record", args), "REASON_REQUIRED")
    assert err["next_action"]["tool"] == "commitment_record"
    assert "reason" in err["next_action"]["arguments"]
    ok = mcp.call("support", "commitment_record", args | {"reason": "The door was dented on delivery"})
    assert ok["ok"] and ok["commitment"]["status"] == "in_force"


def test_other_team_needs_approval(mcp):
    # Gap 3: billing tries to reverse Customer care's goodwill credit.
    err = assert_refused(
        mcp.call("billing", "commitment_close", {
            "commitment_id": "c-seed-credit-311", "outcome": "withdrawn", "reason": "No reason found for this credit",
        }),
        "OWNER_APPROVAL_REQUIRED",
    )
    assert err["details"]["owner"] == "support"
    assert err["details"]["reason_on_record"] == "6 ovens arrived 9 days late for the Koramangala kitchen"
    assert err["next_action"]["tool"] == "approval_request"
    assert err["next_action"]["arguments"]["target_id"] == "c-seed-credit-311"
    # The credit is untouched.
    decisions = mcp.call("billing", "memory_check", {"subject_id": "tkt-311"})["decisions"]
    assert decisions[0]["status"] == "in_force"


def test_hold_crosses_plan(mcp):
    err = assert_refused(
        mcp.call("billing", "account_hold", {
            "customer_id": "cust-nimbus", "invoice_id": "inv-881", "reason": "Invoice 881 is 6 days overdue",
        }),
        "CROSSES_PLAN",
    )
    nxt = err["next_action"]
    assert nxt["tool"] == "approval_request"
    assert nxt["arguments"]["target_id"] == "c-seed-plan-881"
    assert err["details"]["owner"] == "sales"
    assert mcp.call("billing", "customer_read", {"customer_id": "cust-nimbus"})["customer"]["on_hold"] is False

    asked = mcp.call("billing", nxt["tool"], nxt["arguments"])
    assert asked["ok"] and asked["status"] == "pending" and asked["approver"] == "sales-head"


def test_version_conflict(mcp):
    plan = "c-seed-plan-881"
    first = mcp.call("sales", "commitment_update", {
        "commitment_id": plan, "expected_version": 1, "changes": {"happens_when": "When the follow-on order is signed this month"},
    })
    assert first["ok"] and first["commitment"]["version"] == 2
    err = assert_refused(
        mcp.call("sales", "commitment_update", {
            "commitment_id": plan, "expected_version": 1, "changes": {"what": "Extra two weeks on invoice 881"},
        }),
        "VERSION_CONFLICT",
    )
    assert err["details"]["current_version"] == 2
    assert err["next_action"]["tool"] == "memory_check"


def test_create_is_idempotent(mcp):
    args = {"kind": "learned", "what": "Deliveries go to the back gate", "about": ["cust-nimbus"],
            "heard_from": "Nimbus ops desk", "applies_when": "Before any delivery", "request_id": "r-back-gate"}
    first = mcp.call("support", "commitment_record", args)
    again = mcp.call("support", "commitment_record", args)
    assert first["ok"] and first["replayed"] is False
    assert again["ok"] and again["replayed"] is True
    assert again["commitment"]["id"] == first["commitment"]["id"]
    learned = mcp.call("support", "memory_check", {"subject_id": "cust-nimbus"})["learned"]
    assert [item["what"] for item in learned].count("Deliveries go to the back gate") == 1


def test_install_area_crud(mcp):
    # Create
    added = mcp.call("install", "install_area_add", {"district": "Mandya", "state": "Karnataka"})
    assert added["ok"] and added["created"] is True
    # Read
    names = [a["district"] for a in mcp.call("sales", "install_area_read")["areas"]]
    assert "Mandya" in names and "Mysore" in names
    # Update
    updated = mcp.call("install", "install_area_add", {"district": "Mandya", "state": "Karnataka", "note": "installs from March"})
    assert updated["ok"] and updated["created"] is False and updated["area"]["note"] == "installs from March"
    # Only the installation agent may change the file.
    assert_refused(mcp.call("sales", "install_area_remove", {"district": "Mysore"}), "PERMISSION_DENIED_READ_ONLY")
    # Delete, then a free-installation promise there is refused.
    assert mcp.call("install", "install_area_remove", {"district": "Mysore"})["ok"]
    assert mcp.call("sales", "pincode_lookup", {"pincode": "570001"})["installs"] is False
    err = assert_refused(
        mcp.call("sales", "commitment_record", FREE_INSTALL | {
            "what": "Free installation for the Mysuru kitchen", "terms": {"waives": "installation", "pincode": "570001"},
        }),
        "OUTSIDE_INSTALL_AREA",
    )
    paid = err["next_action"]
    assert paid["tool"] == "commitment_record" and "waives" not in paid["arguments"]["terms"]
    assert mcp.call("sales", paid["tool"], paid["arguments"])["ok"]


def test_pincode_timeout(mcp, india_post):
    india_post.timeout = True
    err = assert_refused(mcp.call("sales", "pincode_lookup", {"pincode": "560034"}), "UPSTREAM_TIMEOUT")
    assert err["retryable"] is True
    assert err["next_action"] == {
        "instruction": err["next_action"]["instruction"],
        "tool": "pincode_lookup",
        "arguments": {"pincode": "560034"},
    }
    india_post.timeout = False
    ok = mcp.call("sales", err["next_action"]["tool"], err["next_action"]["arguments"])
    assert ok["ok"] and ok["district"] == "Bangalore" and ok["installs"] is True


def test_a_lesson_must_come_from_a_person(mcp):
    base = {"kind": "learned", "about": ["cust-nimbus"], "applies_when": "When checking invoice status"}
    out = mcp.call("billing", "commitment_record", {**base, "what": "Invoice 902 was already sent"})
    assert out["ok"] is False and out["error"]["details"]["field"] == "heard_from"
    for source in ("billing agent", "the Monday invoice run", "system"):
        out = mcp.call("billing", "commitment_record", {**base, "what": "Invoice 902 was already sent",
                                                        "heard_from": source})
        assert out["ok"] is False and out["error"]["error_code"] == "VALIDATION_ERROR"
        assert "Don't write this lesson" in out["error"]["next_action"]["instruction"]
    ok = mcp.call("support", "commitment_record", {**base, "what": "Send invoices to accounts@ not ops@",
                                                   "heard_from": "Nimbus accounts team, by email"})
    assert ok["ok"] is True


def test_the_prompt_uses_the_internet_the_file_and_the_screen(mcp):
    prompts = mcp.prompts()
    assert "promise_free_installation" in [p["name"] for p in prompts]
    text = mcp.prompt("promise_free_installation", {"customer_id": "cust-nimbus", "order_id": "ord-nimbus-40", "pincode": "560034"})
    for tool in ("pincode_lookup", "install_area_read", "commitment_record", "show_memory"):
        assert tool in text
    assert "560034" in text and "ord-nimbus-40" in text


def test_a_second_offer_for_the_same_issue_is_sent_back_with_a_hint(mcp):
    # Blank memory: only the company's records.
    assert mcp.http("POST", "/admin/reset", headers={"Authorization": "Bearer t-admin"}).json()["ok"]
    # Customer care sets up the credit without writing that it's handling the ticket.
    credit = mcp.call("support", "commitment_record", {
        "kind": "decision", "what": "₹10,000 goodwill credit to Nimbus Kitchens", "about": ["tkt-311"],
        "terms": {"credit": 10000}, "reason": "Six ovens came nine days late"})
    assert credit["ok"], credit
    # The server writes down that Customer care is handling it, since whoever gives a credit owns the issue.
    handling = credit["also_recorded"]
    assert handling["kind"] == "handling"
    [held] = mcp.call("auditor", "memory_check", {"subject_id": "tkt-311"})["being_handled"]
    assert held["id"] == handling["id"] and held["made_by"] == "support-agent"
    # Sales then offers a discount for the same late ovens, about the next order: sent back with a hint.
    second = mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": "10% discount on the follow-on order to make up for the late ovens",
        "about": ["ord-nimbus-next"], "ends_when": "the 60-oven order is invoiced"})
    err = assert_refused(second, "ALREADY_HANDLED")
    assert "₹10,000" in err["message"] and "Customer care head" in err["message"]
    assert err["next_action"]["tool"] == "commitment_record"
    assert err["next_action"]["arguments"]["kind"] == "note" and err["next_action"]["arguments"]["on"] == handling["id"]
    # Nothing was written for Sales, and a promise that isn't compensation still goes through.
    assert not mcp.call("auditor", "memory_check", {"subject_id": "ord-nimbus-next"})["promises"]
    ok = mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": "Delivery of the 60 ovens in two batches", "about": ["ord-nimbus-next"],
        "ends_when": "both batches are delivered"})
    assert ok["ok"], ok


def test_taking_a_district_off_the_list_is_written_to_the_shared_memory(mcp):
    assert mcp.http("POST", "/admin/reset", headers={"Authorization": "Bearer t-admin"}).json()["ok"]
    out = mcp.call("install", "install_area_remove", {"district": "Mysore", "reason": "Our Mysuru crew moved to Hubballi"})
    assert out["ok"] and out["recorded"]["kind"] == "decision"
    # Sales sees it before promising anything, with Installation's reason.
    [decision] = mcp.call("sales", "memory_check", {"subject_id": "cust-nimbus"})["decisions"]
    assert decision["what"] == "Ovenly no longer installs in Mysore"
    assert decision["reason"] == "Our Mysuru crew moved to Hubballi" and decision["owner"] == "installation"
    # Putting the district back closes that decision, and the auditor can still read why it was closed.
    assert mcp.call("install", "install_area_add", {"district": "Mysore", "state": "Karnataka", "aliases": ["Mysuru"]})["ok"]
    assert mcp.call("sales", "memory_check", {"subject_id": "cust-nimbus"})["decisions"] == []
    [closed] = mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus", "include_closed": True})["closed"]
    assert closed["closed_reason"] == "Mysore is back on the install-area list"


def test_the_memory_rule_list_is_served_and_matches_the_server(mcp):
    from commitmentos.errors import CODES

    policy = mcp.http("GET", "/data/policy").json()
    assert policy["test"] == "Would another team act differently if they knew it?"
    fixed, judged, checks = policy["layers"]
    tools = set(mcp.tools())
    for rule in fixed["rules"]:  # every fixed rule names a real tool or the approvals screen
        assert rule["tool"] in tools or rule["tool"] == "approvals screen", rule
    assert len(judged["rules"]) >= 5
    for rule in checks["rules"]:  # every check names a real error code
        assert rule["code"] in CODES, rule
    assert any("crew note" in w for w in policy["own_work"])
