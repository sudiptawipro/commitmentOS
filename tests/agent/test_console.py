"""The console's own pages and read-only routes, with no server and no model."""

from __future__ import annotations

import json

from starlette.testclient import TestClient

from commitmentos_agent.console import Console, load_config
from commitmentos_agent.runner import Runner


def _console(tmp_path):
    runner = Runner("http://127.0.0.1:9/mcp", model_factory=lambda: None, log_dir=tmp_path)
    return Console(load_config(), runner=runner)


def test_pages_and_static_files(tmp_path):
    client = TestClient(_console(tmp_path).app())
    for path, words in (("/", "Run a story"), ("/insights", "Patterns across agents"),
                        ("/static/steps.js", "CosSteps"), ("/static/theme.css", "--clay")):
        resp = client.get(path)
        assert resp.status_code == 200 and words in resp.text, path
    for bad in ("/static/console.py", "/static/.env", "/static/nope.js"):
        assert client.get(bad).status_code == 404


def test_run_logs_are_summed_up_for_insights(tmp_path):
    log = tmp_path / "run-20261228-120000-abc123.jsonl"
    events = [
        {"t": "2026-12-28T12:00:00.000", "run": "20261228-120000-abc123", "pane": "billing", "kind": "run_start",
         "message": "Send invoice 902"},
        {"t": "2026-12-28T12:00:01.000", "run": "20261228-120000-abc123", "pane": "billing", "kind": "tool_result",
         "tool": "invoice_send", "ms": 20, "result": {"ok": False, "error": {"error_code": "PROMISE_IN_FORCE"}}},
        {"t": "2026-12-28T12:00:02.000", "run": "20261228-120000-abc123", "pane": "billing", "kind": "final",
         "reply": "Sent without installation.", "timing": {"total_ms": 2000}},
    ]
    log.write_text("\n".join(json.dumps(e) for e in events) + "\n")
    console = _console(tmp_path)
    runs = console.run_logs()
    assert runs[0]["pane"] == "billing" and runs[0]["refused"] == ["PROMISE_IN_FORCE"]
    assert runs[0]["reply"] == "Sent without installation." and runs[0]["finished"]
    client = TestClient(console.app())
    assert client.get("/api/runlog/20261228-120000-abc123").json()["events"][0]["message"] == "Send invoice 902"
    assert client.get("/api/runlog/..%2Fsecret").status_code == 404
    assert client.get("/api/runlog/nope").status_code == 404
