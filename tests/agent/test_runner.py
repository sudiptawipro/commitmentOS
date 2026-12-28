"""The agent runner, with a scripted model: no LLM, no network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastmcp.client.transports import StreamableHttpTransport

from commitmentos_agent.model import ModelTurn, ScriptedModel, ToolCall
from commitmentos_agent.runner import Pane, Runner
from tests.contract.conftest import TOKENS


def _runner(mcp, tmp_path, app=None) -> Runner:
    app = app or mcp.app

    def factory(**kw: Any) -> httpx2.AsyncClient:
        kw.pop("follow_redirects", None)
        return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://localhost", **kw)

    return Runner(
        "http://localhost/mcp",
        model_factory=lambda: ScriptedModel([]),
        log_dir=tmp_path,
        sleep=lambda s: None,
        busy_waits=(2.0, 5.0, 10.0),
        transport_factory=lambda token: StreamableHttpTransport(
            "http://localhost/mcp", headers={"Authorization": f"Bearer {token}"}, httpx_client_factory=factory
        ),
    )


def _run(mcp, runner, who, message, model):
    pane = Pane(who, who, TOKENS[f"{who.upper()}_TOKEN"])
    return mcp.portal.call(runner._run, pane, message, None, model)


def _log(result) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(result.log_path).read_text().splitlines()]


DEMO = "Nimbus Kitchens is opening a new kitchen at pincode 560034. Check we install there, confirm their 40-oven order with free installation and show me their shared memory."


def test_demo_prompt_uses_internet_file_and_screen_in_one_run(mcp, tmp_path):
    model = ScriptedModel([
        {"tool": "pincode_lookup", "arguments": {"pincode": "560034"}},
        {"tool": "install_area_read", "arguments": {}},
        {"tool": "memory_check", "arguments": {"subject_id": "ord-nimbus-40"}},
        {"tool": "commitment_record", "arguments": {
            "kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
            "value": 15000, "terms": {"waives": "installation", "pincode": "560034"}, "ends_when": "Installation done"}},
        {"tool": "show_memory", "arguments": {"subject_id": "cust-nimbus"}},
    ], final="Koramangala is in Bangalore, which we install in. Free installation is recorded and waits on the Sales head.")
    result = _run(mcp, _runner(mcp, tmp_path), "sales", DEMO, model)
    events = _log(result)
    kinds = [e["kind"] for e in events]
    assert kinds[0] == "run_start" and kinds[-1] == "final"
    called = [e["tool"] for e in events if e["kind"] == "tool_call"]
    assert called == ["pincode_lookup", "install_area_read", "memory_check", "commitment_record", "show_memory"]
    results = {e["tool"]: e["result"] for e in events if e["kind"] == "tool_result"}
    assert results["pincode_lookup"]["installs"] is True
    assert results["show_memory"]["screen_url"].endswith("/screens/customer/cust-nimbus")
    assert "view" not in results["show_memory"]  # the model sees the short summary, not the whole app
    # The runner added a request_id to the write.
    rec = next(e for e in events if e["kind"] == "tool_call" and e["tool"] == "commitment_record")
    assert rec["arguments"]["request_id"].startswith(result.run_id)
    assert result.reply.startswith("Koramangala")


def test_refusal_next_action_is_followed_before_reply(mcp, tmp_path):
    class Stubborn:
        """Calls invoice_send, then tries to reply; after the reminder, follows next_action."""
        name = "stub"

        def __init__(self):
            self.turn = 0
            self.last = None
            self.reminded = False

        def start(self, system, tools, user):
            pass

        def next_turn(self):
            self.turn += 1
            if self.turn == 1:
                return ModelTurn(None, [ToolCall("invoice_send", {"invoice_id": "inv-902"})])
            if not self.reminded:
                return ModelTurn("Invoice refused.")
            if self.last and self.last.get("ok") is False:
                nxt = self.last["error"]["next_action"]
                return ModelTurn(None, [ToolCall(nxt["tool"], nxt["arguments"])])
            return ModelTurn("Sent invoice 902 without the installation line.")

        def add_tool_results(self, results):
            self.last = results[-1][1]

        def add_user(self, text):
            self.reminded = "next_action" in text

    mcp.call("sales", "commitment_record", {
        "kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
        "value": 15000, "terms": {"waives": "installation", "pincode": "560034"}, "ends_when": "done"})
    result = _run(mcp, _runner(mcp, tmp_path), "billing", "Monday invoice run: send inv-902.", Stubborn())
    kinds = [e["kind"] for e in _log(result)]
    assert "next_action_reminder" in kinds
    sends = [e for e in _log(result) if e["kind"] == "tool_result" and e["tool"] == "invoice_send"]
    assert sends[0]["result"]["error"]["error_code"] == "PROMISE_IN_FORCE"
    assert sends[-1]["result"]["ok"] is True
    assert result.reply == "Sent invoice 902 without the installation line."


def test_retryable_error_is_retried(mcp, tmp_path, india_post):
    calls = {"n": 0}
    original = india_post.__call__

    def flaky(url, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            import httpx
            raise httpx.ReadTimeout("slow")
        return original(url, timeout)

    mcp.core.pack.pincode.fetch = flaky
    model = ScriptedModel([{"tool": "pincode_lookup", "arguments": {"pincode": "560034"}}], final="ok")
    result = _run(mcp, _runner(mcp, tmp_path), "sales", "Check 560034", model)
    events = _log(result)
    assert [e["kind"] for e in events].count("retry") == 1
    outcomes = [e["result"]["ok"] for e in events if e["kind"] == "tool_result"]
    assert outcomes == [False, True]


def test_lost_reply_is_retried_and_replayed(mcp, tmp_path):
    """The server saves the write but the reply is lost; the retry with the same request_id replays it."""
    inner = mcp.app
    state = {"dropped": False}

    async def lossy(scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or state["dropped"]:
            return await inner(scope, receive, send)
        chunks = []
        while True:
            msg = await receive()
            chunks.append(msg)
            if not msg.get("more_body"):
                break
        body = b"".join(m.get("body", b"") for m in chunks)
        replay = iter(chunks)

        async def again():
            try:
                return next(replay)
            except StopIteration:
                return await receive()

        if b"commitment_record" not in body or b"tools/call" not in body:
            return await inner(scope, again, send)
        state["dropped"] = True

        async def swallow(message):
            return None

        await inner(scope, again, swallow)  # the server does the work...
        await send({"type": "http.response.start", "status": 502, "headers": []})  # ...but the reply is lost
        await send({"type": "http.response.body", "body": b"bad gateway"})

    model = ScriptedModel([{"tool": "commitment_record", "arguments": {
        "kind": "learned", "what": "Deliveries go to the back gate", "about": ["cust-nimbus"], "applies_when": "Before deliveries"}}],
        final="Noted.")
    result = _run(mcp, _runner(mcp, tmp_path, app=lossy), "support", "Note the back gate", model)
    events = _log(result)
    results = [e["result"] for e in events if e["kind"] == "tool_result"]
    assert results[0]["ok"] is False and results[0]["error"]["details"].get("lost_reply")
    assert results[-1]["ok"] is True and results[-1]["replayed"] is True
    learned = mcp.call("support", "memory_check", {"subject_id": "cust-nimbus"})["learned"]
    assert [i["what"] for i in learned].count("Deliveries go to the back gate") == 1


def test_bad_arguments_are_caught_before_the_call(mcp, tmp_path):
    model = ScriptedModel([{"tool": "memory_check", "arguments": {"subject": "cust-nimbus"}}], final="x")
    result = _run(mcp, _runner(mcp, tmp_path), "sales", "check", model)
    rejected = [e for e in _log(result) if e["kind"] == "tool_rejected"]
    assert rejected and rejected[0]["result"]["error"]["error_code"] == "VALIDATION_ERROR"


class _Busy(Exception):
    def __init__(self, code):
        super().__init__(f"{code} UNAVAILABLE. This model is currently experiencing high demand.")
        self.code = code


class _FlakyModel(ScriptedModel):
    """Busy for the first `busy` turns, then plays its script. Can fall back once."""

    def __init__(self, busy, steps, final="ok", fallback=None):
        super().__init__(steps, final)
        self.busy = busy
        self.fallback_name = fallback
        self.name = "main-model"

    def next_turn(self):
        if self.busy > 0:
            self.busy -= 1
            raise _Busy(503)
        return super().next_turn()

    def use_fallback(self):
        if not self.fallback_name:
            return False
        self.name = self.fallback_name
        self.busy = 0
        return True


def test_busy_model_is_retried(mcp, tmp_path):
    model = _FlakyModel(2, [{"tool": "whoami", "arguments": {}}], final="Done.")
    result = _run(mcp, _runner(mcp, tmp_path), "billing", "hi", model)
    events = _log(result)
    assert [e["after_seconds"] for e in events if e["kind"] == "model_busy"] == [2.0, 5.0]
    assert result.reply == "Done."


def test_busy_model_falls_back(mcp, tmp_path):
    model = _FlakyModel(99, [], final="Done on the fallback.", fallback="lite-model")
    result = _run(mcp, _runner(mcp, tmp_path), "billing", "hi", model)
    events = _log(result)
    assert [e["kind"] for e in events].count("model_busy") == 3
    assert any(e["kind"] == "model_fallback" and e["model"] == "lite-model" for e in events)
    assert result.reply == "Done on the fallback."


def test_busy_model_without_fallback_gives_a_plain_error(mcp, tmp_path):
    from commitmentos_agent.runner import ModelBusy

    model = _FlakyModel(99, [], final="never")
    with pytest.raises(ModelBusy, match="busy right now"):
        _run(mcp, _runner(mcp, tmp_path), "billing", "hi", model)


def test_model_settings_come_from_env(monkeypatch):
    from commitmentos_agent.model import models_from_env
    from commitmentos_agent.runner import busy_waits_from_env

    monkeypatch.setenv("GEMINI_MODEL", "main-x")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "")
    monkeypatch.setenv("MODEL_RETRY_WAITS", "1, 3")
    assert models_from_env() == ("main-x", None)
    assert busy_waits_from_env() == (1.0, 3.0)
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "backup-y")
    assert models_from_env() == ("main-x", "backup-y")
