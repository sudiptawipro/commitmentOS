"""Every refusal has the envelope shape, including the ones FastMCP raises."""

from __future__ import annotations

from commitmentos.errors import CODES


def _shape(result):
    assert result["ok"] is False
    err = result["error"]
    assert set(err) == {"error_code", "message", "retryable", "next_action", "details"}
    assert err["error_code"] in CODES
    assert isinstance(err["next_action"]["instruction"], str) and err["next_action"]["instruction"]
    return err


def test_bad_arguments_get_the_envelope(mcp):
    err = _shape(mcp.call("sales", "commitment_update", {"commitment_id": "c-seed-plan-881"}))
    assert err["error_code"] == "VALIDATION_ERROR"


def test_unknown_ids_get_not_found(mcp):
    for tool, args in [
        ("memory_check", {"subject_id": "inv-000"}),
        ("customer_read", {"customer_id": "cust-none"}),
        ("invoice_send", {"invoice_id": "inv-000"}),
        ("install_area_remove", {"district": "Atlantis"}),
    ]:
        who = "install" if tool == "install_area_remove" else "billing"
        assert _shape(mcp.call(who, tool, args))["error_code"] == "NOT_FOUND"


def test_bad_pincode_is_a_validation_error(mcp):
    assert _shape(mcp.call("sales", "pincode_lookup", {"pincode": "56003"}))["error_code"] == "VALIDATION_ERROR"


def test_free_installation_needs_a_pincode(mcp):
    err = _shape(mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": "Free installation", "about": ["ord-nimbus-40"],
        "terms": {"waives": "installation"}, "ends_when": "done",
    }))
    assert err["error_code"] == "VALIDATION_ERROR" and err["next_action"]["tool"] == "pincode_lookup"


def test_every_write_leaves_one_event(mcp):
    store = mcp.core.store
    with store.transaction() as tx:
        before = len(tx.find("Event"))
    mcp.call("support", "commitment_record", {
        "kind": "learned", "what": "Prefers WhatsApp", "about": ["cust-nimbus"], "heard_from": "Nimbus ops desk", "applies_when": "Before messaging",
    })
    mcp.call("sales", "commitment_update", {"commitment_id": "c-seed-plan-881", "expected_version": 1, "changes": {"what": "Extra week on 881"}})
    with store.transaction() as tx:
        assert len(tx.find("Event")) == before + 2
