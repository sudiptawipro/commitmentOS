"""The console's own pages and read-only routes, with no server and no model."""

from __future__ import annotations

import json
from pathlib import Path

from starlette.testclient import TestClient

from commitmentos_agent.console import Console, load_config

ROOT_STATIC = Path(__file__).resolve().parents[2] / "agent" / "commitmentos_agent" / "static"
from commitmentos_agent.runner import Runner


def _console(tmp_path):
    runner = Runner("http://127.0.0.1:9/mcp", model_factory=lambda: None, log_dir=tmp_path)
    return Console(load_config(), runner=runner)


def test_pages_and_static_files(tmp_path):
    client = TestClient(_console(tmp_path).app())
    for path, words in (("/", "Runs on CommitmentOS"), ("/insights", "Patterns across agents"),
                        ("/static/console.js", "showView"), ("/static/wire.js", "CosWire"), ("/static/agents.js", "CosAgents"),
                        ("/static/map.js", "CosMap"), ("/static/alone.js", "CosAlone"),
                        ("/static/toolsearch.js", "CosToolSearch"),
                        ("/static/steps.js", "CosSteps"), ("/static/theme.css", "--clay")):
        resp = client.get(path)
        assert resp.status_code == 200 and words in resp.text, path
    for bad in ("/static/console.py", "/static/.env", "/static/nope.js"):
        assert client.get(bad).status_code == 404


def test_the_screens_open_on_the_server_the_console_talks_to(monkeypatch):
    path = "/screens/customer/cust-nimbus"
    monkeypatch.delenv("COMMITMENTOS_URL", raising=False)
    assert Console(load_config(), runner=_FakeRunner()).config["screens_url"] == f"http://localhost:8765{path}"
    monkeypatch.setenv("COMMITMENTOS_URL", "http://127.0.0.1:18965/mcp")
    assert Console(load_config(), runner=_FakeRunner()).config["screens_url"] == f"http://localhost:18965{path}"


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


class _FakeRunner:
    """Stands in for the agent: every run calls one tool that succeeds."""

    log_dir = "logs"

    def run(self, pane, message, emit=None, model=None):
        from types import SimpleNamespace

        for event in ({"kind": "run_start", "run": f"fake-{pane.id}", "pane": pane.id, "message": message},
                      {"kind": "tool_call", "tool": "memory_check", "arguments": {}},
                      {"kind": "tool_result", "tool": "memory_check", "ms": 3, "result": {"ok": True}},
                      {"kind": "final", "reply": f"{pane.title} done."}):
            if emit:
                emit(event)
        return SimpleNamespace(reply=f"{pane.title} done.", log_path="")


def _wait_runs(client, timeout=5.0):
    import time

    end = time.time() + timeout
    while time.time() < end:
        st = client.get("/api/state").json()
        if all(r["done"] for r in st["runs"]):
            return st
        time.sleep(0.02)
    raise AssertionError("the run did not finish")


def test_a_reload_keeps_every_chat_and_never_resets_the_memory():
    console = Console(load_config(), runner=_FakeRunner())
    resets: list[bool] = []
    console._reset_now = lambda examples=False: (resets.append(examples), setattr(console, "history", []), {"ok": True})[-1]
    beats = load_config()["beats"]

    page = TestClient(console.app())
    assert page.get("/").status_code == 200 and page.get("/api/config").json()["beats"] == beats
    for run in beats[0]["runs"] + beats[1]["runs"]:
        assert page.post("/api/run", json=run).json()["ok"]
        _wait_runs(page)
    before = page.get("/api/state").json()["runs"]
    assert [(r["pane"], r["reply"]) for r in before] == [("sales", "Sales agent done."), ("billing", "Finance agent done.")]

    # The browser reloads: a new page, the same console. Loading never resets.
    reloaded = TestClient(console.app())
    reloaded.get("/")
    reloaded.get("/api/config")
    after = reloaded.get("/api/state").json()["runs"]
    assert resets == []
    assert [(r["pane"], r["message"], r["reply"]) for r in after] == [(r["pane"], r["message"], r["reply"]) for r in before]

    # Only Start over resets, and it clears the chats too.
    assert reloaded.post("/api/reset").json()["ok"]
    assert resets == [False] and reloaded.get("/api/state").json()["runs"] == []


def test_every_pane_reads_like_a_person_and_offers_its_beats():
    config = load_config()
    panes = {p["id"]: p for p in config["panes"]}
    assert [b["title"] for b in config["beats"]] == [
        "Ravi promises free installation", "Anita sends the Monday invoice", "Meera takes the late-oven complaint",
        "Ravi gets the founder's email", "Suresh takes Mysuru off the list", "Ravi plans an extra week for Nimbus",
        "Anita chases the overdue invoice", "Anita's month-end credit check", "Lata audits the account"]
    assert [p["id"] for p in config["panes"] if not p.get("aside")] == ["sales", "support", "billing", "install"]
    # The opening comes before Beat 1: each of the four teams does one job of its own.
    opening = config["opening"]
    assert (opening["day"], opening["time"]) == ("Monday", "08:30") < (config["beats"][0]["day"], config["beats"][0]["time"])
    assert [r["pane"] for r in opening["runs"]] == ["sales", "support", "billing", "install"]
    assert all(e.get("no_calls") for e in opening["expect"])
    assert not any("Nimbus" in r["message"] for r in opening["runs"])
    for beat in [opening, *config["beats"]]:
        for run in beat["runs"]:
            assert run["pane"] in panes
            # People talk like colleagues: no record ids or error codes in what they type.
            assert not any(code in run["message"] for code in ("inv-", "tkt-", "cust-", "_"))
    for p in panes.values():
        assert p["person"] and p["role"] and p["team_name"]


def test_a_heads_answer_comes_back_to_the_asking_team_in_plain_words():
    from commitmentos_agent.console import approval_notes

    memory = {"names": {"sales-agent": "Sales agent"}, "approvals": [
        {"status": "approved", "action": "agree", "requested_by": "sales-agent", "approver": "sales-head",
         "approver_name": "Sales head", "decided_at": "2026-12-28T10:00:00+00:00",
         "target": {"what": "Free installation on the 40-oven order"}},
        {"status": "declined", "action": "account_hold", "requested_by": "billing-agent", "approver_name": "Sales head",
         "decided_at": "2026-12-28T11:00:00+00:00", "head_note": "The 40 lakh order closes this week",
         "target": {"what": "Give Nimbus an extra week on invoice 881"}},
        {"status": "pending", "action": "agree", "requested_by": "support-agent", "approver_name": "Customer care head",
         "target": {"what": "₹10,000 goodwill credit"}},
    ]}
    notes = approval_notes(memory)
    assert [n["agent"] for n in notes] == ["sales-agent", "billing-agent"]  # nothing for what still waits
    assert notes[0]["text"] == ('The Sales head approved "Free installation on the 40-oven order". '
                                "It's in force now, and every agent sees it.")
    assert "declined the hold" in notes[1]["text"] and "The 40 lakh order closes this week" in notes[1]["text"]


def test_a_teams_chat_stops_waiting_the_moment_the_head_answers():
    from commitmentos_agent.console import waiting_on

    pending = {"approvals": [{"status": "pending", "requested_by": "sales-agent", "approver_name": "Sales head"}]}
    assert waiting_on(pending) == {"sales-agent": ["Sales head"]}
    answered = {"approvals": [{"status": "approved", "requested_by": "sales-agent", "approver_name": "Sales head"}]}
    assert waiting_on(answered) == {}


def test_insights_leave_out_runs_from_before_the_last_start_over(tmp_path):
    from datetime import datetime, timedelta

    def write(name, when):
        (tmp_path / f"run-{name}.jsonl").write_text("\n".join(json.dumps(e) for e in [
            {"t": when.isoformat(timespec="milliseconds"), "run": name, "pane": "billing", "kind": "run_start",
             "message": "Send invoice 902"},
            {"t": when.isoformat(timespec="milliseconds"), "run": name, "pane": "billing", "kind": "final",
             "reply": "Sent.", "timing": {"total_ms": 900}}]) + "\n")

    now = datetime.now()
    write("20261228-090000-old111", now - timedelta(hours=2))
    write("20261228-120000-new222", now)
    console = _console(tmp_path)
    started = (now - timedelta(minutes=5)).astimezone().isoformat(timespec="seconds")
    assert [r["run"] for r in console.run_logs(since=started)] == ["20261228-120000-new222"]
    assert len(console.run_logs()) == 2  # with no start known, every run shows


def test_every_view_fits_one_laptop_frame():
    """On a laptop window (1100 wide and 680 tall or more) the page itself never scrolls: the
    body is the window's height, and only a chat, a column, a list or a panel scrolls inside
    itself. Under the hood and Shared memory show one sub-tab at a time."""
    import re

    static = ROOT_STATIC
    css = (static / "views.css").read_text(encoding="utf-8")
    block = css[css.index("@media (min-width: 1100px) and (min-height: 680px)"):]
    assert "html, body.chats { height: 100%; overflow: hidden; }" in block
    for inner in (".team .log", ".kinds .lane", ".hpanel", "#s-appr", ".aglist, .agside"):
        rule = re.search(re.escape(inner) + r"\s*\{([^}]*)\}", block)
        assert rule and ("overflow-y: auto" in rule.group(1) or "flex: 1" in rule.group(1)), inner
    page = (static / "console.html").read_text(encoding="utf-8")
    for sub in ("parts", "policy", "tools", "tests"):
        assert f'data-hsub="{sub}"' in page and f'id="h-{sub}"' in page
    # One agent's chat at a time, with all four one press away.
    js = (static / "console.js").read_text(encoding="utf-8")
    assert "Show all four chats" in js and "data-go=" in js
    # The beats in order are a demo aid, and the Menu can hide them.
    assert 'id="beats"' in page and 'id="beats-switch"' in page
    for view in ("agents", "chat", "mem", "hood", "how"):
        assert f'id="v-{view}"' in page and f'data-view="{view}"' in page


def _with_control(monkeypatch, tmp_path):
    """The console with a control plane behind it, in this process, and no real server started."""
    import httpx
    from commitmentos_controlplane.app import build_app
    from commitmentos_controlplane.onboard import Onboarding
    from tests.controlplane.test_onboard import FakeLauncher, calls_in_process, whoami_in_process

    launcher = FakeLauncher()
    ob = Onboarding(repo=tmp_path, launcher=launcher, whoami=whoami_in_process(launcher), call_tools=calls_in_process(launcher))
    monkeypatch.setenv("COMMITMENTOS_CONTROL_URL", "http://127.0.0.1:8760")
    console = _console(tmp_path)
    console.control_client = lambda **kw: httpx.AsyncClient(transport=httpx.ASGITransport(app=build_app(ob)), **kw)
    return console, ob


def test_the_agents_page_lets_one_more_agent_in(monkeypatch, tmp_path):
    console, ob = _with_control(monkeypatch, tmp_path)
    ob.onboard()
    monkeypatch.setenv("SALES_TOKEN", "cos_live_" + "s" * 32)

    async def whoami(token):
        return {"ok": True, "agent": "sales-agent", "rights": [], "may_write": True}
    console.whoami = whoami
    client = TestClient(console.app(), base_url="http://127.0.0.1:8766")

    page = client.get("/api/agents").json()
    assert [a["id"] for a in page["agents"]] == ["sales", "support", "billing", "install", "auditor"]
    assert page["agents"][0]["connected"] and "cos_live_" not in json.dumps(page["agents"])  # tokens stay masked
    monkeypatch.setenv("SALES_TOKEN", "sales-123")
    assert client.get("/api/agents").json()["agents"][0]["token"] == "sales-123"  # a demo value shows as it is
    assert page["joiner"]["name"] == "Warranty agent" and not page["joiner"]["joined"]

    assert client.post("/api/joiner", headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.post("/api/joiner", headers={"Host": "evil.example"}).status_code == 403
    got = client.post("/api/joiner", headers={"Origin": "http://127.0.0.1:8766"}).json()
    assert got["ok"] and got["token"] in got["command"]
    after = client.get("/api/agents").json()
    assert after["joiner"]["joined"] and after["joiner"]["token"] == "warranty-123"  # a demo value, not a secret
    calls = client.post("/api/joiner/first-calls").json()["calls"]
    assert [c["tool"] for c in calls] == ["whoami", "memory_check", "account_hold"] and not calls[2]["result"]["ok"]


def test_without_the_control_plane_the_agents_page_still_lists_who_connects(monkeypatch, tmp_path):
    monkeypatch.delenv("COMMITMENTOS_CONTROL_URL", raising=False)
    client = TestClient(_console(tmp_path).app(), base_url="http://127.0.0.1:8766")
    page = client.get("/api/agents").json()
    assert len(page["agents"]) == 5 and page["joiner"] is None
    assert "uv run onboard" in client.post("/api/joiner").json()["message"]


def test_the_typing_box_grows_with_the_message():
    """With one chat open, a long demo message is readable before it's sent: only the stylesheet limits the box."""
    script = (ROOT_STATIC / "console.js").read_text(encoding="utf-8")
    styles = (ROOT_STATIC / "views.css").read_text(encoding="utf-8")
    assert "box.style.height = `${box.scrollHeight + 2}px`" in script
    assert ".panes2.one .team textarea { min-height: 76px; max-height: 42vh;" in styles
