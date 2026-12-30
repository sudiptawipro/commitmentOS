"""The contract each tool offers a client: its name, input and output schemas, and hints.

tool_contracts.json is the agreed contract. If a change to a tool is meant, write it again with
    UPDATE_CONTRACTS=1 uv run pytest -q tests/contract/test_tool_contracts.py
and read the diff.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import jsonschema

CONTRACTS = Path(__file__).with_name("tool_contracts.json")
READS = {"whoami", "memory_check", "show_memory", "customer_read", "pincode_lookup", "install_area_read",
         "web_search"}


def _listed(mcp):
    async def run():
        async with mcp._client("sales") as client:
            return await client.list_tools()

    return {t.name: t for t in mcp.portal.call(run)}


def test_tool_names_schemas_and_hints_are_stable(mcp):
    now = {
        name: {"input": t.input_schema, "output": t.output_schema,
               "hints": t.annotations.model_dump(exclude_none=True) if t.annotations else {}}
        for name, t in sorted(_listed(mcp).items())
    }
    if os.environ.get("UPDATE_CONTRACTS"):
        CONTRACTS.write_text(json.dumps(now, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    agreed = json.loads(CONTRACTS.read_text(encoding="utf-8"))
    assert sorted(now) == sorted(agreed)
    for name in now:
        assert now[name] == agreed[name], f"{name}'s contract changed"


def test_hints_say_what_reads_and_what_cannot_be_taken_back(mcp):
    tools = _listed(mcp)
    assert READS <= {n for n, t in tools.items() if t.annotations.read_only_hint}
    destructive = {n for n, t in tools.items() if t.annotations.destructive_hint}
    assert {"invoice_send", "account_hold", "install_area_remove", "commitment_close"} <= destructive
    assert not destructive & READS


def test_every_result_fits_the_tools_output_schema(mcp):
    tools = _listed(mcp)
    calls = [
        ("sales", "whoami", {}),
        ("sales", "memory_check", {"subject_id": "cust-nimbus"}),
        ("sales", "customer_read", {"customer_id": "cust-nimbus"}),
        ("sales", "pincode_lookup", {"pincode": "560034"}),
        ("sales", "pincode_lookup", {"pincode": "600001"}),
        ("sales", "install_area_read", {}),
        ("sales", "web_search", {"query": "food delivery market in Mysuru"}),
        ("sales", "commitment_record", {"kind": "plan", "what": "Visit", "about": ["cust-nimbus"], "happens_when": "Friday"}),
        ("sales", "commitment_update", {"commitment_id": "c-seed-plan-881", "expected_version": 1, "changes": {"what": "Two weeks"}}),
        ("billing", "approval_request", {"target_id": "c-seed-plan-881", "action": "account_hold", "reason": "late",
                                         "params": {"customer_id": "cust-nimbus"}}),
        ("sales", "commitment_close", {"commitment_id": "c-seed-plan-881", "outcome": "kept", "reason": "signed"}),
        ("billing", "invoice_send", {"invoice_id": "inv-902"}),
        ("install", "install_area_add", {"district": "Mandya", "state": "Karnataka"}),
        ("install", "install_area_remove", {"district": "Mandya"}),
    ]
    for who, tool, args in calls:
        out = mcp.call(who, tool, args)
        assert out["ok"] is True, (tool, out)
        jsonschema.validate(out, tools[tool].output_schema)
    # Sales's plan is closed and its visit is still planned, so the hold is refused, in the error shape.
    refused = mcp.call("billing", "account_hold", {"customer_id": "cust-nimbus", "reason": "late"})
    assert refused["error"]["error_code"] == "CROSSES_PLAN"
    for _, tool, _ in calls:
        jsonschema.validate(refused, tools[tool].output_schema)
