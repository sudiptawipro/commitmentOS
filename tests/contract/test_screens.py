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
    # only the records the shared memory touches, and the records above them: invoice 902 has nothing on it
    assert chart.count(":::record") == 5 and "n_inv_902" not in chart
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
    for words in ("Ovenly", "Commercial ovens", "Nimbus Kitchens", "Columns", "Approvals (", "Map",
                  "Nimbus ops desk", "Refresh"):
        assert words in page
    assert "#D97757" in page  # Claude's clay accent, light and dark


def test_graph_lines_are_well_formed_for_every_kind_and_a_pending_approval(mcp):
    import re

    mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": 'Free installation {{ on }} the "40-oven" order [kitchen #3]',
        "about": ["ord-nimbus-40"], "terms": {"waives": "installation", "pincode": "560034"},
        "ends_when": "installation is completed"})
    handling = next(i for i in mcp.call("auditor", "memory_check", {"subject_id": "tkt-311"})["being_handled"])
    mcp.call("sales", "commitment_record", {"kind": "note", "what": "Nimbus emailed too", "on": handling["id"]})
    _, view = mcp.core.memory_app("cust-nimbus")
    chart = view["chart"]
    assert "{{" not in chart and "}}" not in chart  # Prefab would treat these as a template
    node = re.compile(r'^  n_[A-Za-z0-9_]+(\["[^"\[\]{}]*"\]|\(\["[^"\[\]{}]*"\]\)|\[\["[^"\[\]{}]*"\]\]):::(\w+)$')
    edge = re.compile(r"^  n_[A-Za-z0-9_]+ (---|-\.->|==>|-\. note on \.->) n_[A-Za-z0-9_]+$")
    kinds = set()
    for line in chart.splitlines()[1:]:
        if line.startswith("  classDef "):
            continue
        m = node.match(line)
        assert m or edge.match(line), line
        if m:
            kinds.add(m.group(2))
    assert kinds >= {"record", "promise", "handling", "decision", "learned", "plan", "note", "approval"}


def test_after_beat_one_the_picture_is_the_promise_on_the_order_approved(mcp):
    """From a blank start, the Sales promise hangs off the 40-oven order, the only company
    records drawn are the ones it touches, and it shows as approved by the Sales head."""
    assert mcp.http("POST", "/admin/reset", headers={"Authorization": "Bearer t-admin"}).json()["ok"]
    made = mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
        "terms": {"waives": "installation", "pincode": "560034"}, "ends_when": "installation is completed"})
    assert made["commitment"]["status"] == "pending"
    assert mcp.sign_in("sales_head").status_code == 200
    resp = mcp.http("POST", f"/approvals/{made['approval']['approval_id']}/decide", json={"decision": "approve"})
    assert resp.status_code == 200
    _, view = mcp.core.memory_app("cust-nimbus")
    chart = view["chart"]
    assert chart.count(":::record") == 2  # Nimbus Kitchens and the 40-oven order, nothing else
    assert "n_cust_nimbus" in chart and "n_ord_nimbus_40" in chart and "n_inv_881" not in chart
    promise = view["live"][0]
    assert promise["status"] == "in_force" and promise["agreed_by"] == "sales-head"
    assert f"{promise['id'].replace('-', '_')} -.-> n_ord_nimbus_40" in chart
    assert "agreed by Sales head" in chart and "from Ovenly's systems" in chart
    data = mcp.http("GET", "/data/customer/cust-nimbus").json()
    assert data["touched"] == ["cust-nimbus", "ord-nimbus-40"]
    rec = next(r for r in data["records"] if r["id"] == "ord-nimbus-40")
    assert rec["items"][0]["agreed_by"] == "sales-head"


def test_the_memory_page_opens_on_lanes_by_kind_that_fill_up(mcp):
    assert mcp.http("POST", "/admin/reset", headers={"Authorization": "Bearer t-admin"}).json()["ok"]
    body = mcp.http("GET", "/screens/customer/cust-nimbus").text
    for lane in ("Columns", "Promises", "Who's handling what", "Decisions and why", "What we've learned", "Plans"):
        assert lane in body
    assert body.count("Nothing yet") == 5
    mcp.call("support", "commitment_record", {"kind": "handling", "what": "Customer care is handling the late-oven complaint",
                                              "about": ["tkt-311"]})
    body = mcp.http("GET", "/screens/customer/cust-nimbus").text
    assert body.count("Nothing yet") == 4 and "Customer care is handling the late-oven complaint" in body


def test_refresh_calls_a_server_tool_inside_an_mcp_app(mcp):
    """Shown by show_memory inside an MCP app, the screen's Refresh button calls memory_check
    through MCP; in a browser tab it reloads the page. Approving stays off MCP."""
    import json

    hosted, _ = mcp.core.memory_app("cust-nimbus", in_host=True)
    page, _ = mcp.core.memory_app("cust-nimbus")
    hosted_json = json.dumps(hosted.to_json())
    assert '"action": "toolCall", "tool": "memory_check"' in hosted_json
    assert '"toolCall"' not in json.dumps(page.to_json())
    # No button anywhere calls a tool that approves: approvals stay on the heads' own route.
    assert hosted_json.count('"action": "toolCall"') == 1
