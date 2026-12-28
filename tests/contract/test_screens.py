"""show_memory returns the Prefab app and a link; the link serves live data."""

from __future__ import annotations


def test_show_memory_returns_app_and_link(mcp):
    result = mcp.call("sales", "show_memory", {"subject_id": "cust-nimbus"})
    # structured content is the Prefab app's wire format
    assert result.get("view") is not None
    page = mcp.http("GET", "/screens/customer/cust-nimbus")
    assert page.status_code == 200
    body = page.text
    assert "Nimbus Kitchens" in body and "lunch rush" in body
    assert "Extra" in body or "extra week" in body


def test_screen_numbers_match_memory_check(mcp):
    mcp.call("support", "commitment_record", {
        "kind": "learned", "what": "Prefers WhatsApp to calls", "about": ["cust-nimbus"], "applies_when": "Before messaging",
    })
    check = mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})
    _, view = mcp.core.memory_app("cust-nimbus")
    assert len(view["live"]) == check["count"] == 5
