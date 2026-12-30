"""Tool search: off unless asked for, and it never widens what an agent may do."""

from __future__ import annotations

import json

import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from tests.contract.conftest import TOKENS

SHORT = {"memory_check", "search_tools", "call_tool"}


def _with(mcp, who, choice, work):
    async def run():
        client = mcp._client(who)
        assert isinstance(client.transport, StreamableHttpTransport)
        if choice:
            client.transport.headers["X-Tool-Search"] = choice
        async with client:
            return await work(client)

    return mcp.portal.call(run)


def _names(mcp, choice=None):
    async def work(client: Client):
        return {t.name for t in await client.list_tools()}

    return _with(mcp, "sales", choice, work)


def _call(mcp, who, tool, args, choice="on"):
    async def work(client: Client):
        got = await client.call_tool(tool, args, raise_on_error=False)
        return got.structured_content or json.loads(got.content[0].text)

    return _with(mcp, who, choice, work)


def test_off_unless_the_server_or_the_client_says_so(mcp, monkeypatch):
    monkeypatch.delenv("TOOL_SEARCH", raising=False)
    full = _names(mcp)
    assert len(full) == 15 and not full & {"search_tools", "call_tool"}
    assert _names(mcp, "on") == SHORT
    monkeypatch.setenv("TOOL_SEARCH", "on")
    assert _names(mcp) == SHORT and _names(mcp, "off") == full
    monkeypatch.setenv("TOOL_SEARCH", "off")
    assert _names(mcp) == full
    # Off means off: the two extra tools can't be called either.
    assert _call(mcp, "sales", "search_tools", {"query": "invoice"}, "off")["error"]["error_code"] == "NOT_FOUND"


@pytest.mark.parametrize("job, tool", [
    ("send an invoice", "invoice_send"), ("a customer's orders and invoices", "customer_read"),
    ("put a customer account on hold", "account_hold"), ("districts we install in", "install_area_read"),
    ("write down a promise", "commitment_record"), ("ask a head to approve", "approval_request"),
    ("search the web", "web_search"), ("district of a pincode", "pincode_lookup"),
    ("show the memory as a screen", "show_memory"), ("take a district off the list", "install_area_remove"),
    ("add a district", "install_area_add"), ("close a commitment", "commitment_close"),
    ("change a commitment", "commitment_update"),
])
def test_plain_words_find_the_right_tool(mcp, job, tool):
    found = _call(mcp, "sales", "search_tools", {"query": job})
    assert found["ok"] and tool in [t["name"] for t in found["tools"]]
    assert all(set(t) == {"name", "description", "input_schema"} for t in found["tools"])


def test_every_tool_is_found_by_its_own_name(mcp):
    for name in _names(mcp, "off") - {"memory_check"}:
        assert _call(mcp, "sales", "search_tools", {"query": name})["tools"][0]["name"] == name


def test_a_call_through_it_gives_the_same_answer(mcp):
    for tool, args in (("customer_read", {"customer_id": "cust-nimbus"}), ("install_area_read", {}), ("whoami", {})):
        assert _call(mcp, "sales", "call_tool", {"name": tool, "arguments": args}) == mcp.call("sales", tool, args)


@pytest.mark.parametrize("who, tool, args, code", [
    ("auditor", "commitment_close", {"commitment_id": "c-seed-plan-881", "outcome": "kept", "reason": "x"}, "PERMISSION_DENIED_READ_ONLY"),
    ("sales", "invoice_send", {"invoice_id": "inv-902"}, "PERMISSION_DENIED_READ_ONLY"),
    ("billing", "account_hold", {"customer_id": "cust-nimbus", "reason": "late"}, "CROSSES_PLAN"),
    ("nobody", "customer_read", {"customer_id": "cust-nimbus"}, "UNAUTHENTICATED"),
    ("sales", "customer_read", {"customer": "cust-nimbus"}, "VALIDATION_ERROR"),
    ("sales", "approve_everything", {}, "NOT_FOUND"),
    ("sales", "call_tool", {"name": "whoami"}, "NOT_FOUND"),
    ("sales", "search_tools", {"query": "x"}, "NOT_FOUND"),
])
def test_the_same_checks_apply_through_it(mcp, who, tool, args, code):
    out = _call(mcp, who, "call_tool", {"name": tool, "arguments": args})
    assert out["ok"] is False and out["error"]["error_code"] == code
    assert out["error"]["next_action"]["instruction"]


def test_nothing_found_says_what_to_do(mcp):
    out = _call(mcp, "sales", "search_tools", {"query": "zzz"})
    assert out["ok"] and out["tools"] == [] and "other words" in out["note"]
    assert TOKENS["SALES_TOKEN"] not in json.dumps(out)
