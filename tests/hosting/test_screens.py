"""The online screens: they run in the server's own program and keep nothing in one copy's memory."""

from __future__ import annotations

import time

import anyio.from_thread
import httpx2
import pytest
from commitmentos_hosting.app import build_app, fill_demo
from commitmentos_hosting.config import Config
from commitmentos_hosting.screens import CHANGES, CUT_OFF_AFTER, RunBook
from commitmentos_hosting.store import LazyStore

from commitmentos_accounts.pincode import PincodeClient
from commitmentos_agent.model import ScriptedModel
from commitmentos_controlplane.app import PAGE
from tests.hosting.test_hosting import ENV, URL, Copy

ON = {**ENV, "SCREENS_BEHIND_VERCEL_LOGIN": "yes"}
CREDIT = {"tool": "commitment_record", "arguments": {
    "kind": "decision", "what": "₹10,000 credit for the late oven", "about": ["tkt-311"],
    "terms": {"credit": 10000}, "reason": "It came late", "request_id": "one"}}


class ScreenCopy(Copy):
    def __init__(self, portal, store, model):
        self.portal = portal
        self.app, self.core = build_app(Config.from_env(ON), store, PincodeClient(source="offline", fault=""), model)

    def json(self, method, path, **kw):
        return self.http(method, path, **kw).json()


@pytest.fixture
def model():
    return {"make": lambda: ScriptedModel([{"tool": "memory_check", "arguments": {"subject_id": "cust-nimbus"}}, CREDIT],
                                          "I've set up the credit.")}


@pytest.fixture
def copies(store, model, monkeypatch):
    for name, value in ON.items():
        monkeypatch.setenv(name, value)
    with anyio.from_thread.start_blocking_portal() as portal:
        a, b = (ScreenCopy(portal, LazyStore(lambda: store, first_use=fill_demo), lambda: model["make"]()) for _ in range(2))
        with portal.wrap_async_context_manager(a.app.app.router.lifespan_context(a.app.app)), \
                portal.wrap_async_context_manager(b.app.app.router.lifespan_context(b.app.app)):
            yield a, b


def test_the_pages_are_off_unless_asked_for(store):
    with anyio.from_thread.start_blocking_portal() as portal:
        plain = Copy(portal, store)
        for path in ("/", "/ovenly", "/insights", "/static/console.js", "/api/state", "/setup/state", "/answer/cust-nimbus"):
            assert plain.http("GET", path).status_code == 404
        assert plain.http("POST", "/api/run", json={}).status_code == 404
        assert "WARRANTY_TOKEN" not in Config.from_env(ENV).tokens


def test_the_pages_open_and_the_rest_stays_closed(copies):
    a, _ = copies
    for path in ("/", "/architecture", "/ovenly", "/insights", "/static/console.js", "/static/online.js", "/static/face-sales.svg",
                 "/answer/cust-nimbus", "/screens/customer/cust-nimbus"):
        assert a.http("GET", path).status_code == 200, path
    for path in ("/data/insights", "/mcp"):
        assert a.http("GET", path).status_code == 401
    assert a.http("POST", "/admin/reset").status_code == 401
    assert a.http("GET", "/answer/cust-nimbus").headers["x-frame-options"] == "SAMEORIGIN"
    assert a.http("GET", "/ovenly").headers["x-frame-options"] == "DENY"
    for path in ("/api/run", "/api/reset", "/setup/onboard", "/api/joiner"):
        assert a.http("POST", path, headers={"Origin": "https://elsewhere.example"}).status_code == 403


def test_every_changed_word_is_still_on_the_laptops_pages(copies):
    from importlib import resources

    for name, changes in CHANGES.items():
        text = PAGE.read_text() if name == "page.html" else resources.files("commitmentos_agent").joinpath(f"static/{name}").read_text()
        for old, _ in changes:
            assert old in text, (name, old)
    for path in ("/", "/ovenly", "/static/agents.js", "/static/console.js"):
        shown = copies[0].http("GET", path).text
        assert "127.0.0.1:" not in shown and "uv run" not in shown and "this computer" not in shown


def test_the_setup_page_gets_everything_it_gets_on_the_laptop(copies):
    from starlette.testclient import TestClient

    from commitmentos_controlplane.app import build_app as laptop
    from commitmentos_controlplane.onboard import Onboarding

    here = TestClient(laptop(Onboarding(launcher=object()))).get("/api/state").json()
    assert set(here) <= set(copies[0].json("GET", "/setup/state"))


def test_set_up_then_every_agent_connects_on_any_copy(copies):
    a, b = copies
    assert a.json("GET", "/setup/state")["done"] is False
    assert a.json("POST", "/setup/onboard")["ok"] is True
    assert b.json("GET", "/setup/state")["done"] is True
    assert [r["ok"] for r in b.json("GET", "/setup/check")["rows"]] == [True] * 5
    config = b.json("GET", "/api/config")
    assert all(p["whoami"]["ok"] for p in config["panes"]) and config["screens_url"].startswith(URL)
    secrets = [v for k, v in ON.items() if k.endswith("_TOKEN") or k == "SESSION_SECRET"]
    for path in ("/api/config", "/api/agents", "/setup/state", "/setup/onboard"):
        shown = a.http("POST" if path.endswith("onboard") else "GET", path).text
        assert not [s for s in secrets if s in shown]


def test_a_run_on_one_copy_shows_on_the_other(copies):
    a, b = copies
    a.json("POST", "/setup/onboard")
    assert a.json("POST", "/api/run", json={"pane": "support", "message": "Give Nimbus a credit"})["ok"] is True
    [run] = b.json("GET", "/api/state")["runs"]
    assert run["done"] and run["reply"] == "I've set up the credit." and run["error"] is None and "wire" not in run
    messages = b.json("GET", f"/api/wire/{run['key']}")["messages"]
    assert "tools/call" in {m["method"] for m in messages} and ON["SUPPORT_TOKEN"] not in str(messages)
    memory = b.json("GET", "/api/memory?subject=cust-nimbus")
    assert memory["waiting_on"] == {"support-agent": ["Customer care head"]}
    [row] = b.json("GET", "/api/insights")["runs"]
    assert row["tool_calls"] == 2
    assert b.json("GET", f"/api/runlog/{row['run']}")["events"][-1]["kind"] == "final"
    assert b.json("POST", "/api/reset")["ok"] is True
    assert a.json("GET", "/api/state")["runs"] == [] and a.json("GET", "/setup/state")["done"] is True


def test_a_run_can_be_watched_while_it_goes(copies, model):
    a, b = copies

    class Slow(ScriptedModel):
        def next_turn(self):
            time.sleep(1.2)
            return super().next_turn()

    model["make"] = lambda: Slow([{"tool": "whoami"}], "Done.")
    running = a.portal.start_task_soon(lambda: _post(a, {"pane": "sales", "message": "hello"}))
    time.sleep(1.1)
    [run] = b.json("GET", "/api/state")["runs"]
    assert run["done"] is False and run["events"]
    assert b.http("POST", "/api/run", json={"pane": "sales", "message": "again"}).status_code == 409
    assert running.result(timeout=20).json()["ok"] is True
    assert b.json("GET", "/api/state")["runs"][0]["reply"] == "Done."


async def _post(copy, body):
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=copy.app), base_url=URL) as http:
        return await http.post("/api/run", json=body)


def test_without_memory_runs_on_a_spare_copy_and_stays_out_of_the_week(copies, model):
    a, b = copies
    model["make"] = lambda: ScriptedModel([{"tool": "invoice_send", "arguments": {"invoice_id": "inv-902"}}], "Sent.")
    assert a.json("POST", "/api/without-memory")["ok"] is True
    state = b.json("GET", "/api/state")
    assert state["runs"] == [] and state["alone"]["reply"] == "Sent." and state["alone"]["error"] is None
    sent = next(e["result"]["invoice"] for e in state["alone"]["events"] if e["kind"] == "tool_result")
    assert "installation" in [line["item"] for line in sent["sent_lines"]]
    invoice = a.call("AUDITOR_TOKEN", "customer_read", customer_id="cust-nimbus")["invoices"]
    assert "sent" not in {i["status"] for i in invoice if i["id"] == "inv-902"}
    assert b.json("GET", "/api/insights")["runs"] == []
    b.json("POST", "/api/reset")
    assert a.json("GET", "/api/state")["alone"] is None


def test_the_nine_beats_play_online_across_two_copies(copies, model):
    """The demo week through the portal: chats on one copy, heads on the other, taking turns."""
    from commitmentos_agent.console import load_config
    from commitmentos_agent.demo import approval_decided, met
    from tests.agent.test_demo import EXPECTED, _beat_script

    class Asks:
        """What the week's script needs from the laptop's test server."""

        def call(self, agent, tool, args):
            return copies[0].call(f"{agent.upper()}_TOKEN", tool, **args)

    copies[0].json("POST", "/setup/onboard")
    for n, beat in enumerate(load_config()["beats"], start=1):
        here, there = copies if n % 2 else reversed(copies)
        runs = {}
        for run, script in zip(beat["runs"], _beat_script(n, Asks()), strict=True):
            model["make"] = lambda script=script: ScriptedModel(script, final="Done.")
            assert here.json("POST", "/api/run", json={"pane": run["pane"], "message": run["message"]})["ok"] is True
            saved = there.json("GET", "/api/state")["runs"][-1]
            assert saved["error"] is None and saved["reply"] == "Done."
            runs.setdefault(run["pane"], []).extend(saved["events"])
        memory = there.json("GET", "/api/memory?subject=cust-nimbus")
        for expect in beat["expect"]:
            assert met(expect, runs, memory), f"beat {n}: {expect['says']}"
        if ask := beat.get("approval"):
            [waiting] = [a for a in memory["approvals"] if a["status"] == "pending"]
            assert here.http("GET", f"/answer/approval/{waiting['id']}").status_code == 200
            token = {"sales-head": "SALES_HEAD_TOKEN", "support-head": "SUPPORT_HEAD_TOKEN"}[ask["approver"]]
            signed = here.http("POST", "/approvals/sign-in", json={"token": ON[token]})
            done = there.http("POST", f"/approvals/{waiting['id']}/decide", json={"decision": ask["decide"]},
                              cookies={"cos_approver": signed.cookies["cos_approver"]})
            assert done.status_code == 200, done.text
            memory = here.json("GET", "/api/memory?subject=cust-nimbus")
            assert approval_decided(ask, memory) and memory["waiting_on"] == {}
        lanes = {}
        for item in memory["live"]:
            lanes[item["kind"]] = lanes.get(item["kind"], 0) + 1
        assert lanes == EXPECTED[n]["lanes"], f"beat {n}"
        assert there.json("GET", "/api/insights")["stopped"] == EXPECTED[n]["stopped"]


def test_a_run_whose_program_was_stopped_says_so(store):
    now = [1000.0]
    book = RunBook(store, clock=lambda: now[0])
    state = {"key": "r1", "pane": "sales", "message": "hi", "events": [], "wire": [], "done": False, "reply": None, "error": None}
    book.add(state)
    assert book.all()[0]["done"] is False
    now[0] += CUT_OFF_AFTER + 1
    assert book.all()[0]["done"] is True and "cut off" in book.all()[0]["error"]
    store.wipe()
    book.save(state)  # Start over was pressed meanwhile
    assert book.all() == []


def test_the_warranty_agent_joins_everywhere_at_once(copies):
    a, b = copies
    token = Config.from_env(ON).tokens["WARRANTY_TOKEN"]
    assert a.http("POST", "/api/joiner").status_code == 409  # Ovenly isn't set up yet
    a.json("POST", "/setup/onboard")
    assert a.http("POST", "/mcp", token, json={}).status_code == 401
    out = a.json("POST", "/api/joiner")
    assert out["token"] == token and URL in out["command"]
    calls = b.json("POST", "/api/joiner/first-calls")["calls"]
    assert [c["result"]["ok"] for c in calls] == [True, True, False]
    assert "Only the Finance agent" in calls[2]["result"]["error"]["message"]
    assert b.json("GET", "/api/agents")["joiner"]["joined"] is True
    a.json("POST", "/setup/onboard")
    assert b.http("POST", "/mcp", token, json={}).status_code == 401
