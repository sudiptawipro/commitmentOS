"""The demo's five beats: what each beat expects, and the check of it.

The beats live in panes.json; tests/agent/test_demo.py runs them in order from one
blank start and checks each expectation with met().
"""

from __future__ import annotations

import json
from typing import Any


def _results(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in events if e.get("kind") == "tool_result"]


def _calls(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in events if e.get("kind") == "tool_call"]


def _ok(result: dict[str, Any] | None) -> bool:
    return bool(result) and result.get("ok") is not False


def met(expect: dict[str, Any], runs: dict[str, list[dict[str, Any]]],
        memory: dict[str, Any] | None = None, insights: dict[str, Any] | None = None) -> bool:
    """True when one expectation of a beat holds.

    runs maps a pane id to the events of that beat's runs on it; memory is the customer
    view from /data/customer/<id>; insights is /data/insights."""
    events = runs.get(expect.get("pane", ""), [])
    results, calls = _results(events), _calls(events)
    if "code" in expect:
        return any((e.get("result") or {}).get("ok") is False
                   and ((e["result"].get("error") or {}).get("error_code") == expect["code"]) for e in results)
    if "tool_ok" in expect:
        return any(e.get("tool") == expect["tool_ok"] and _ok(e.get("result")) for e in results)
    if "no_tool_ok" in expect:
        return not any(e.get("tool") == expect["no_tool_ok"] and _ok(e.get("result")) for e in results)
    if "tool_called" in expect:
        return any(e.get("tool") == expect["tool_called"] for e in calls)
    if "wrote" in expect:
        return any(e.get("tool") == "commitment_record" and _ok(e.get("result"))
                   and ((e["result"].get("commitment") or {}).get("kind") == expect["wrote"]) for e in results)
    if "not_wrote" in expect:
        return bool(events) and not any(e.get("tool") == "commitment_record" and _ok(e.get("result"))
                                        and ((e["result"].get("commitment") or {}).get("kind") == expect["not_wrote"])
                                        for e in results)
    if "not_in_write" in expect:
        writes = [e for e in calls if e.get("tool") == "commitment_record"]
        return bool(writes) and not any(expect["not_in_write"] in json.dumps(e.get("arguments"), ensure_ascii=False)
                                        for e in writes)
    if "no_calls" in expect:
        # Own work: the agent answered without calling the server at all.
        return bool(events) and not any(e.get("kind") in ("tool_call", "tool_rejected", "tool_result") for e in events)
    if "insights_stopped" in expect:
        return bool(insights) and (insights.get("stopped") or 0) >= expect["insights_stopped"]
    return False


def approval_decided(approval: dict[str, Any], memory: dict[str, Any] | None) -> bool:
    """True when the beat's head has answered the way the demo needs."""
    want = "approved" if approval.get("decide") == "approve" else "declined"
    for a in (memory or {}).get("approvals") or []:
        if a.get("approver") == approval.get("approver") and a.get("status") == want:
            return True
    return False
