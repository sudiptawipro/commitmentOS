"""The auditor's connector: Claude Desktop reaches the server through `ovenly connect`, a stdio proxy.

These tests go through that same proxy, in process, with the auditor's token. Read-only must come
from the server, so every write tool is refused through the proxy as it is without it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx2
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from commitmentos_accounts.connect import AGENTS, desktop_config, proxy_for
from tests.contract.conftest import TOKENS

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins" / "commitmentos-auditor"

# One valid call for every tool that writes. A new write tool fails the test until it is added here.
WRITES: dict[str, dict[str, Any]] = {
    "commitment_record": {"kind": "decision", "what": "Credit for the late oven", "about": ["cust-nimbus"],
                          "terms": {"credit": 5000}, "reason": "Auditor test"},
    "commitment_update": {"commitment_id": "c-seed-plan-881", "expected_version": 1, "changes": {"what": "x"}},
    "commitment_close": {"commitment_id": "c-seed-plan-881", "outcome": "withdrawn", "reason": "x"},
    "approval_request": {"target_id": "c-seed-plan-881", "action": "account_hold", "reason": "x"},
    "invoice_send": {"invoice_id": "inv-902"},
    "account_hold": {"customer_id": "cust-nimbus", "reason": "x"},
    "install_area_add": {"district": "Mandya", "state": "Karnataka"},
    "install_area_remove": {"district": "Mysore"},
}


def _through_proxy(mcp, who: str = "auditor"):
    def factory(**kw: Any) -> httpx2.AsyncClient:
        kw.pop("follow_redirects", None)
        return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=mcp.app), base_url="http://localhost", **kw)

    target = StreamableHttpTransport("http://localhost/mcp", headers={"Authorization": f"Bearer {TOKENS[AGENTS[who]]}"},
                                     httpx_client_factory=factory)
    return Client(proxy_for(target, who))


def _result(result: Any) -> dict[str, Any]:
    if result.structured_content is not None and "ok" in result.structured_content:
        return result.structured_content
    return json.loads(result.content[0].text)


def test_every_write_tool_refuses_the_auditor_through_the_connector(mcp):
    async def run() -> dict[str, Any]:
        async with _through_proxy(mcp) as client:
            tools = await client.list_tools()
            out: dict[str, Any] = {"tools": tools, "calls": {}}
            for name, args in WRITES.items():
                out["calls"][name] = _result(await client.call_tool(name, args, raise_on_error=False))
            out["check"] = _result(await client.call_tool("memory_check", {"subject_id": "cust-nimbus"}))
            out["who"] = _result(await client.call_tool("whoami", {}))
            return out

    out = mcp.portal.call(run)
    writes = {t.name for t in out["tools"] if not (t.annotations and t.annotations.read_only_hint)}
    assert writes == set(WRITES), "every write tool the server lists must be tried here"
    for name, got in out["calls"].items():
        assert got["ok"] is False, name
        assert got["error"]["error_code"] == "PERMISSION_DENIED_READ_ONLY", name
        assert got["error"]["next_action"]["instruction"], name
    assert out["who"]["may_write"] is False
    assert out["check"]["ok"] and out["check"]["count"] == 4  # reads work, and nothing was written


def test_the_connector_passes_on_prompts_and_the_screen(mcp):
    async def run() -> tuple[list[str], str, Any]:
        async with _through_proxy(mcp) as client:
            prompts = [p.name for p in await client.list_prompts()]
            text = "\n".join(m.content.text for m in (await client.get_prompt(
                "audit_customer", {"customer_id": "cust-nimbus"})).messages)
            shown = await client.call_tool("show_memory", {"subject_id": "cust-nimbus"})
            return prompts, text, shown

    prompts, text, shown = mcp.portal.call(run)
    assert {"audit_customer", "promise_free_installation"} <= set(prompts)
    assert "only read" in text and "cust-nimbus" in text
    for write in WRITES:
        assert write not in text.split("refuses")[0], f"the audit prompt must not ask for {write}"
    assert json.loads(shown.content[0].text)["ok"] is True
    assert shown.structured_content  # the Prefab screen reaches the desktop app


def test_desktop_config_runs_the_connector_as_the_auditor():
    block = desktop_config("auditor")["mcpServers"]["commitmentos-auditor"]
    args = block["args"]
    assert args[:2] == ["--directory", str(ROOT)]
    assert args[-4:] == ["ovenly", "connect", "--as", "auditor"]
    assert "TOKEN" not in json.dumps(block), "the token stays in .env, never in the desktop config"


def test_plugin_holds_the_connection_and_the_skill_but_no_token():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == "commitmentos-auditor"
    server = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"]["commitmentos-auditor"]
    assert server["type"] == "http"
    assert server["headers"]["Authorization"] == "Bearer ${COMMITMENTOS_AUDITOR_TOKEN}"
    skill = (PLUGIN / "skills" / "audit-a-customer" / "SKILL.md").read_text()
    assert skill.startswith("---\nname: audit-a-customer\n")
    assert "PERMISSION_DENIED_READ_ONLY" in skill
    for path in PLUGIN.rglob("*"):
        if path.is_file():
            assert "auditor-123" not in path.read_text() and "t-auditor" not in path.read_text(), path


def test_the_auditor_sees_what_was_closed_with_who_when_and_why(mcp):
    plan = "c-seed-plan-881"
    closed = mcp.call("sales", "commitment_close", {"commitment_id": plan, "outcome": "withdrawn",
                                                    "reason": "The 60-oven order is signed", "expected_version": 1})
    assert closed["ok"], closed
    # memory_check before acting stays as it was: only what is in force.
    live = mcp.call("auditor", "memory_check", {"subject_id": "inv-881"})
    assert plan not in json.dumps(live) and "closed" not in live
    # For an audit, the closed plan comes back too, with who closed it, when and why.
    audit = mcp.call("auditor", "memory_check", {"subject_id": "inv-881", "include_closed": True})
    assert audit["ok"] and audit["count"] == live["count"]
    [item] = [c for c in audit["closed"] if c["id"] == plan]
    assert item["status"] == "closed" and item["closed_by"] == "sales-agent"
    assert item["closed_reason"] == "The 60-oven order is signed" and item["closed_at"]
    assert item["made_by"] == "sales-agent"
    assert audit["closed_count"] == len(audit["closed"])


def test_invoice_881_shows_what_was_sent(mcp):
    record = mcp.call("auditor", "customer_read", {"customer_id": "cust-nimbus"})
    inv = next(i for i in record["invoices"] if i["id"] == "inv-881")
    assert inv["status"] == "sent" and inv["sent_lines"] == inv["lines"]
