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
        "kind": "learned", "what": "Prefers WhatsApp to calls", "about": ["cust-nimbus"], "heard_from": "Nimbus ops desk", "applies_when": "Before messaging",
    })
    check = mcp.call("auditor", "memory_check", {"subject_id": "cust-nimbus"})
    _, view = mcp.core.memory_app("cust-nimbus")
    assert len(view["live"]) == check["count"] == 5


def test_link_view_shows_records_and_live_items(mcp):
    _, view = mcp.core.memory_app("cust-nimbus")
    chart = view["chart"]
    assert chart.startswith("graph LR")
    for record in ("Nimbus Kitchens", "invoice", "order", "ticket"):
        assert record in chart
    # every live item is a node, with its owner team
    assert chart.count(":::record") >= 6
    for item in view["live"]:
        assert item["id"].replace("-", "_") in chart
    before = chart.count("-.->")
    mcp.call("support", "commitment_record", {
        "kind": "learned", "what": "Prefers WhatsApp to calls", "about": ["cust-nimbus"], "heard_from": "Nimbus ops desk", "applies_when": "Before messaging",
    })
    _, after = mcp.core.memory_app("cust-nimbus")
    assert after["chart"].count("-.->") == before + 1
    assert "WhatsApp" in after["chart"]


def test_memory_screen_tells_each_team_what_to_respect(mcp):
    page = mcp.http("GET", "/screens/customer/cust-nimbus").text
    for words in ("Before you act", "Timeline", "How it connects", "Don't work against Sales's plan",
                  "Heard from Nimbus ops desk"):
        assert words in page
    assert "#D97757" in page  # Claude's clay accent, light and dark
