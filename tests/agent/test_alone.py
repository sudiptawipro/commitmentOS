"""Without shared memory: the same agent on a spare copy of the records, with its memory tools taken away."""

from __future__ import annotations

import os

import pytest

from commitmentos_agent.console import Console, load_config
from commitmentos_agent.model import ScriptedModel
from commitmentos_agent.runner import MEMORY_TOOLS, SYSTEM_ALONE, Runner

SEND = {"tool": "invoice_send", "arguments": {"invoice_id": "inv-902"}}


class _Listening(ScriptedModel):
    def start(self, system, tools, message):
        self.system, self.names, self.message = system, {t.name for t in tools}, message
        super().start(system, tools, message)


@pytest.fixture
def console(tmp_path, monkeypatch):
    monkeypatch.setenv("BILLING_TOKEN", "the-real-one")
    # A dead address: if the run touched the real server, it would fail.
    return Console(load_config(), runner=Runner("http://127.0.0.1:9/mcp", model_factory=lambda: None, log_dir=tmp_path))


def test_the_same_agent_without_memory_charges_what_was_promised_free(console, tmp_path):
    model = _Listening([{"tool": "customer_read", "arguments": {"customer_id": "cust-nimbus"}}, SEND], final="Sent.")
    run = console.runs[console.start_alone(model=model, wait=True)]
    assert run["error"] is None and run["reply"] == "Sent."
    # The week's own message and the agent's own tools, less the memory ones. The prompt gives nothing away.
    assert run["message"] == model.message == console.config["beats"][1]["runs"][0]["message"]
    assert model.names == {"customer_read", "invoice_send", "account_hold"} and not model.names & MEMORY_TOOLS
    assert not any(word in SYSTEM_ALONE.lower() for word in ("memory", "promise", "free", "waive", "installation"))
    invoice = next(e["result"]["invoice"] for e in run["events"] if e["kind"] == "tool_result" and e["tool"] == "invoice_send")
    assert {"item": "installation", "amount": 15000}.items() <= invoice["sent_lines"][1].items()
    # It stays out of the week: not in the chats, and not in the logs Insights reads.
    state = console.state()
    assert state["runs"] == [] and state["alone"]["reply"] == "Sent." and console.run_logs() == []
    assert list((tmp_path / "without-memory").glob("run-*.jsonl"))
    assert os.environ["BILLING_TOKEN"] == "the-real-one"


def test_each_try_starts_from_a_fresh_copy(console):
    for _ in range(2):
        run = console.runs[console.start_alone(model=ScriptedModel([SEND], final="Sent."), wait=True)]
        got = next(e["result"] for e in run["events"] if e["kind"] == "tool_result")
        assert got["ok"] and not got.get("already_sent")
