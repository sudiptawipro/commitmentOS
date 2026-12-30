"""The agent runner with tool search on, and the portal's comparison of the two. Scripted model, no network."""

from __future__ import annotations

from starlette.testclient import TestClient

from commitmentos_agent.console import Console, load_config
from commitmentos_agent.model import ModelTurn, ScriptedModel, ToolCall
from commitmentos_agent.runner import SEARCH_RULES, Pane
from tests.agent.test_runner import _runner
from tests.contract.conftest import TOKENS

ALL_NAMES = {"memory_check", "search_tools", "call_tool"}


class Listening(ScriptedModel):
    """Remembers what it was given: the tools, the instructions and each answer under the name it asked for."""

    def start(self, system, tools, message):
        self.system, self.shown, self.answers = system, {t.name for t in tools}, []
        super().start(system, tools, message)

    def add_tool_results(self, results):
        self.answers += [(c.name, r) for c, r in results]
        super().add_tool_results(results)


def _via(name, arguments):
    return {"tool": "call_tool", "arguments": {"name": name, "arguments": arguments}}


def _go(mcp, tmp_path, who, steps, tools=None, on=True):
    runner = _runner(mcp, tmp_path)
    runner.tool_search = on
    model = Listening(steps, final="Done.")
    result = mcp.portal.call(runner._run, Pane(who, who, TOKENS[f"{who.upper()}_TOKEN"], tools=tools), "go", None, model)
    return model, result.events


def _results(events):
    return [(e["tool"], e["result"]) for e in events if e["kind"] in ("tool_result", "tool_rejected")]


def test_the_model_sees_three_tools_and_finds_the_rest(mcp, tmp_path):
    model, events = _go(mcp, tmp_path, "billing", [
        {"tool": "search_tools", "arguments": {"query": "send an invoice"}},
        _via("customer_read", {"customer_id": "cust-nimbus"})])
    assert model.shown == ALL_NAMES and SEARCH_RULES in model.system
    assert [n for n, _ in model.answers] == ["search_tools", "call_tool"]  # each under the name the model used
    assert model.answers[0][1]["tools"][0]["name"] == "invoice_send"
    # The log names the real tool, so every screen that reads it still works.
    assert [n for n, r in _results(events) if r["ok"]] == ["search_tools", "customer_read"]


def test_off_is_exactly_as_before(mcp, tmp_path):
    model, events = _go(mcp, tmp_path, "billing", [{"tool": "whoami"}], on=False)
    assert len(model.shown) == 15 and "search_tools" not in model.system
    assert next(e for e in events if e["kind"] == "run_start")["tool_search"] is False


def test_an_agent_finds_and_runs_only_its_own_tools(mcp, tmp_path):
    model, events = _go(mcp, tmp_path, "sales", [
        {"tool": "search_tools", "arguments": {"query": "send an invoice"}},
        {"tool": "search_tools", "arguments": {"query": "customer_read"}}, _via("invoice_send", {"invoice_id": "inv-902"})],
        tools=("memory_check", "customer_read", "commitment_record"))
    first, second = model.answers[0][1], model.answers[1][1]
    # Only other teams' tools matched, so it is told which ones it has.
    assert first["tools"] == [] and "commitment_record, customer_read." in first["note"]
    assert [t["name"] for t in second["tools"]] == ["customer_read"]
    assert _results(events)[-1][1]["error"]["error_code"] == "NOT_FOUND"


def test_a_write_keeps_its_request_id_and_its_schema_check(mcp, tmp_path):
    note = {"kind": "plan", "what": "Visit the kitchen", "about": ["cust-nimbus"], "happens_when": "Friday"}
    _, events = _go(mcp, tmp_path, "sales", [_via("commitment_record", {"kind": "wish"}), _via("commitment_record", note)])
    [(_, bad), (_, good)] = _results(events)
    assert bad["error"]["details"] == {"checked": "before the call"} and good["ok"]
    sent = next(e for e in events if e["kind"] == "tool_call")
    assert sent["tool"] == "commitment_record" and sent["arguments"]["request_id"]


def test_a_refusals_next_step_is_followed_through_it(mcp, tmp_path):
    hold = {"customer_id": "cust-nimbus", "reason": "6 days late", "invoice_id": "inv-881"}
    ask = {"target_id": "c-seed-plan-881", "action": "account_hold", "reason": "6 days late", "params": {"customer_id": "cust-nimbus"}}
    model, events = _go(mcp, tmp_path, "billing", [_via("account_hold", hold), _via("approval_request", ask)])
    assert [n for n, _ in _results(events)] == ["account_hold", "approval_request"]
    assert _results(events)[1][1]["status"] == "pending"
    assert not [e for e in events if e["kind"] == "next_action_reminder"]  # call_tool counted as the step asked for


def test_arguments_sent_as_text_and_broken_calls(mcp, tmp_path):
    _, events = _go(mcp, tmp_path, "sales", [
        {"tool": "call_tool", "arguments": {"name": "customer_read", "arguments": '{"customer_id": "cust-nimbus"}'}},
        {"tool": "call_tool", "arguments": {"name": "customer_read", "arguments": "{oops"}},
        {"tool": "call_tool", "arguments": {}}])
    got = _results(events)
    assert got[0][0] == "customer_read" and got[0][1]["ok"]
    assert [r["error"]["error_code"] for _, r in got[1:]] == ["VALIDATION_ERROR", "VALIDATION_ERROR"]


def test_lookups_in_one_turn_still_run_together(mcp, tmp_path):
    class Two(Listening):
        def next_turn(self):
            if self.answers:
                return ModelTurn("Done.")
            return ModelTurn(None, [ToolCall("search_tools", {"query": "invoice"}),
                                    ToolCall("call_tool", {"name": "install_area_read"})])

    runner = _runner(mcp, tmp_path)
    runner.tool_search = True
    result = mcp.portal.call(runner._run, Pane("sales", "sales", TOKENS["SALES_TOKEN"]), "go", None, Two([]))
    assert next(e for e in result.events if e["kind"] == "parallel_reads")["tools"] == ["search_tools", "install_area_read"]


def test_the_portal_asks_both_ways_and_keeps_it_out_of_the_week(mcp, tmp_path, monkeypatch):
    monkeypatch.setenv("AUDITOR_TOKEN", TOKENS["AUDITOR_TOKEN"])
    console = Console(load_config(), runner=_runner(mcp, tmp_path))
    models = []

    def make():
        models.append(Listening([], final="Nine districts."))
        return models[-1]

    assert console.start_search_pair(make_model=make, wait=True)
    assert len(models[0].shown) == 15 and models[1].shown == ALL_NAMES
    state = console.state()
    assert state["runs"] == [] and state["alone"] is None and console.run_logs() == []
    pair = state["tool_search"]
    assert pair["running"] is False and pair["off"]["reply"] == pair["on"]["reply"] == "Nine districts."
    assert console.runner.tool_search is False  # the chats keep their own setting
    console.comparing = True
    assert TestClient(console.app()).post("/api/tool-search").status_code == 409
    assert console.pane(console.config["tool_search"]["pane"]).id == "auditor"
