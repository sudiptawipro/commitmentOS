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
    assert results["show_memory"]["screen_url"].endswith("/answer/cust-nimbus")
    assert "view" not in results["show_memory"]  # the model sees the short summary, not the whole app
    # The runner added a request_id to the write.
    rec = next(e for e in events if e["kind"] == "tool_call" and e["tool"] == "commitment_record")
    assert rec["arguments"]["request_id"].startswith(result.run_id)
    assert result.reply.startswith("Koramangala")


def test_a_screen_drawn_before_the_last_write_is_drawn_again(mcp, tmp_path):
    promise = {"kind": "promise", "what": "Free installation on the 40-oven order", "about": ["ord-nimbus-40"],
               "terms": {"waives": "installation", "pincode": "560034"}}
    show = {"tool": "show_memory", "arguments": {"subject_id": "cust-nimbus"}}
    record = {"tool": "commitment_record", "arguments": {**promise, "ends_when": "Installation done"}}
    # What real Gemini did: a refused write, the screen, then the write that worked.
    model = ScriptedModel([{"tool": "commitment_record", "arguments": promise}, show, record])
    shown = [e["result"]["screen"] for e in _log(_run(mcp, _runner(mcp, tmp_path), "sales", DEMO, model))
             if e["kind"] == "tool_result" and e["tool"] == "show_memory"]
    assert shown == ["memory", "answer"]
    # A screen drawn after the last write is left alone, and so is a run that drew none.
    for steps, times in (([show], 1), ([record], 0)):
        log = _log(_run(mcp, _runner(mcp, tmp_path), "sales", DEMO, ScriptedModel(list(steps))))
        assert sum(e["kind"] == "tool_result" and e["tool"] == "show_memory" for e in log) == times


def test_a_reply_that_repeats_the_instructions_is_asked_for_again(mcp, tmp_path):
    from commitmentos_agent.model import ModelTurn
    from commitmentos_agent.runner import SYSTEM, echoes

    class ThinksAloud(ScriptedModel):
        asked = 0

        def add_user(self, text):
            self.asked += 1

        def next_turn(self):
            if self.asked:
                return ModelTurn("Hi! Here is our standard price list.")
            return ModelTurn("- Only Nimbus Kitchens' records are in CommitmentOS. Work for any other customer needs no "
                             "tool.\n\nHi! Here is our standard price list.")

    model = ThinksAloud([])
    result = _run(mcp, _runner(mcp, tmp_path), "sales", "Write a reply to Café Bloom.", model)
    assert result.reply == "Hi! Here is our standard price list." and model.asked == 1
    # The example sentences in the instructions are fine to say, so they are not caught.
    assert not echoes("Sales promised Nimbus free installation, so I sent invoice 902 without it.", SYSTEM)
    assert not echoes("I've set up the ₹10,000 credit; it's waiting on the Customer care head's OK.", SYSTEM)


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
        "kind": "learned", "what": "Deliveries go to the back gate", "about": ["cust-nimbus"], "heard_from": "Nimbus ops desk", "applies_when": "Before deliveries"}}],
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


class _SlowModel(ScriptedModel):
    """Hangs on its first call, longer than the runner waits; answers at once after that."""

    def __init__(self, hang: float, steps, final="Done."):
        super().__init__(steps, final)
        self.name = "main-model"
        self.hang = hang
        self._turn = 0

    def abandon(self):
        self._turn += 1

    def next_turn(self):
        import time as _t

        self._turn += 1
        mine = self._turn
        if self.hang:
            wait, self.hang = self.hang, 0
            _t.sleep(wait)
            if mine != self._turn:
                raise TimeoutError("late")
        return super().next_turn()


def test_hung_model_call_times_out_and_is_retried(mcp, tmp_path):
    runner = _runner(mcp, tmp_path)
    runner.model_timeout = 0.2
    model = _SlowModel(1.0, [{"tool": "memory_check", "arguments": {"subject_id": "inv-902"}}])
    result = _run(mcp, runner, "billing", "send inv-902", model)
    events = _log(result)
    slow = [e for e in events if e["kind"] == "model_slow"]
    assert len(slow) == 1 and slow[0]["timeout_seconds"] == 0.2
    assert [e["tool"] for e in events if e["kind"] == "tool_call"] == ["memory_check"]
    assert result.reply == "Done."


def test_model_timeout_comes_from_env(monkeypatch):
    from commitmentos_agent.model import thinking_from_env, timeout_from_env

    monkeypatch.setenv("MODEL_TIMEOUT_SECONDS", "12")
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "Low")
    assert timeout_from_env() == 12.0
    assert thinking_from_env() == "low"
    monkeypatch.setenv("MODEL_TIMEOUT_SECONDS", "")
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "")
    assert timeout_from_env() == 30.0
    assert thinking_from_env() is None


class _OneTurn:
    """Asks for several tools in one turn, then replies."""

    name = "one-turn"

    def __init__(self, calls):
        self.calls = calls
        self.seen = None
        self.done = False

    def start(self, system, tools, message):
        return None

    def next_turn(self):
        if self.done:
            return ModelTurn("Done.", usage={"tokens_in": 10, "tokens_out": 2})
        self.done = True
        return ModelTurn(None, [ToolCall(n, a) for n, a in self.calls], usage={"tokens_in": 100, "tokens_out": 20})

    def add_tool_results(self, results):
        self.seen = results

    def add_user(self, text):
        return None


def test_reads_in_one_turn_run_together_and_keep_their_order(mcp, tmp_path):
    model = _OneTurn([("memory_check", {"subject_id": "inv-902"}), ("customer_read", {"customer_id": "cust-nimbus"}),
                      ("memory_check", {"subject_id": "cust-nimbus"})])
    result = _run(mcp, _runner(mcp, tmp_path), "billing", "look", model)
    events = _log(result)
    par = [e for e in events if e["kind"] == "parallel_reads"]
    assert par and par[0]["tools"] == ["memory_check", "customer_read", "memory_check"]
    assert [c.name for c, _ in model.seen] == ["memory_check", "customer_read", "memory_check"]
    assert model.seen[0][1]["subject"]["id"] == "inv-902" and model.seen[2][1]["subject"]["id"] == "cust-nimbus"
    assert all(r["ok"] for _, r in model.seen)


def test_a_write_in_the_turn_keeps_calls_in_order(mcp, tmp_path):
    model = _OneTurn([("memory_check", {"subject_id": "cust-nimbus"}),
                      ("commitment_record", {"kind": "learned", "what": "Prefers WhatsApp", "about": ["cust-nimbus"], "heard_from": "Nimbus ops desk",
                                             "applies_when": "Before messaging"})])
    result = _run(mcp, _runner(mcp, tmp_path), "support", "note it", model)
    events = _log(result)
    assert not [e for e in events if e["kind"] == "parallel_reads"]
    assert [e["tool"] for e in events if e["kind"] == "tool_call"] == ["memory_check", "commitment_record"]


def test_every_step_is_timed_and_timings_sums_them(mcp, tmp_path, capsys):
    from commitmentos_agent.timings import main as timings, summarize

    model = _OneTurn([("memory_check", {"subject_id": "inv-902"})])
    result = _run(mcp, _runner(mcp, tmp_path), "billing", "look", model)
    events = _log(result)
    assert all("ms" in e for e in events if e["kind"] in ("model_choice", "tool_result"))
    assert "setup_ms" in events[0]
    final = events[-1]["timing"]
    assert final["model_calls"] == 2 and final["tokens_in"] == 110 and final["total_ms"] >= final["tool_ms"]
    row = summarize(Path(result.log_path))
    assert row["model_calls"] == 2 and row["tool_calls"] == 1 and row["finished"]
    timings(["--logs", str(tmp_path)])
    out = capsys.readouterr().out
    assert "billing" in out and "Model share of the time" in out


def test_read_tools_are_marked_read_only(mcp):
    import anyio as _anyio
    from fastmcp import Client

    from commitmentos_agent.runner import READ_ONLY, _read_only_hint

    async def listed():
        async with Client(mcp.core.mcp) as client:
            return await client.list_tools()

    tools = mcp.portal.call(listed)
    marked = {t.name for t in tools if _read_only_hint(t)}
    assert marked == READ_ONLY
    assert len(tools) == 15


def test_memory_check_names_its_record(mcp):
    out = mcp.call("billing", "memory_check", {"subject_id": "inv-902"})
    assert out["subject"]["type"] == "Invoice" and out["subject"]["number"] == "902"
    assert out["subject"]["status"] == "draft"


def test_timings_leave_out_old_runs_and_list_steps(mcp, tmp_path, capsys):
    from commitmentos_agent.timings import main as timings

    old = tmp_path / "run-20261201-000000-aaaaaa.jsonl"
    old.write_text(json.dumps({"t": "2026-12-01T00:00:00.000", "run": "old", "pane": "billing", "kind": "run_start"}) + "\n"
                   + json.dumps({"t": "2026-12-01T00:00:09.000", "run": "old", "pane": "billing", "kind": "model_choice"}) + "\n")
    model = _OneTurn([("memory_check", {"subject_id": "inv-902"})])
    _run(mcp, _runner(mcp, tmp_path), "billing", "look", model)
    timings(["--logs", str(tmp_path)])
    out = capsys.readouterr().out
    assert "left out of the sums" in out and "Model share" in out
    timings(["--logs", str(tmp_path), "--steps"])
    out = capsys.readouterr().out
    assert "tool  memory_check" in out and "done:" in out


def test_pane_sees_only_its_tools(mcp, tmp_path):
    seen = {}

    class Peek(ScriptedModel):
        def start(self, system, tools, message):
            seen["tools"] = [t.name for t in tools]

    pane = Pane("billing", "billing", TOKENS["BILLING_TOKEN"], tools=("memory_check", "invoice_send"))
    mcp.portal.call(_runner(mcp, tmp_path)._run, pane, "hi", None, Peek([]))
    assert seen["tools"] == ["memory_check", "invoice_send"] or sorted(seen["tools"]) == ["invoice_send", "memory_check"]


def test_under_the_hood_gets_the_real_messages_and_never_the_token(mcp, tmp_path):
    seen: list[dict[str, Any]] = []
    model = ScriptedModel([{"tool": "memory_check", "arguments": {"subject_id": "cust-nimbus"}}], final="Done.")
    result = _runner(mcp, tmp_path).run(Pane("sales", "Sales agent", TOKENS["SALES_TOKEN"]), "What do we know?",
                                        emit=seen.append, model=model)
    wire = [e for e in seen if e["kind"] == "wire"]
    assert {"server/discover", "tools/list", "tools/call"} <= {m["method"] for m in wire}
    call = next(m for m in wire if m["tool"] == "memory_check")
    assert call["request"]["params"]["arguments"] == {"subject_id": "cust-nimbus"} and call["status"] == 200
    assert call["response"]["result"]["structuredContent"]["ok"] and "mcp-protocol-version" in call["headers"]
    assert TOKENS["SALES_TOKEN"] not in json.dumps(wire) and "authorization" not in json.dumps(wire).lower()
    # Kept apart from the run's own events, and never written to the log file.
    assert not [e for e in result.events if e["kind"] == "wire"] and '"wire"' not in open(result.log_path).read()


def test_only_an_agent_with_web_search_gets_its_rules(mcp, tmp_path):
    from commitmentos_agent.runner import WEB_RULES

    seen = []

    class Peek(ScriptedModel):
        def start(self, system, tools, message):
            seen.append(system)

    for tools in (("memory_check", "web_search"), ("memory_check",)):
        pane = Pane("sales", "sales", TOKENS["SALES_TOKEN"], tools=tools)
        mcp.portal.call(_runner(mcp, tmp_path)._run, pane, "hi", None, Peek([]))
    assert WEB_RULES in seen[0] and "web_search" not in seen[1]
