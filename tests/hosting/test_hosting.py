"""The hosted server: closed doors, tool limits, and nothing kept in one copy's memory."""

from __future__ import annotations

import json
from pathlib import Path
from threading import Thread

import anyio
import anyio.from_thread
import httpx2
import pytest
from commitmentos_hosting.app import app_from_env, build_app, fill_demo
from commitmentos_hosting.areas import GraphInstallAreas
from commitmentos_hosting.config import SECRETS, Config, ConfigError
from commitmentos_hosting.limits import TOOLS
from commitmentos_hosting.sessions import HOURS, SignedSessions
from commitmentos_hosting.store import LazyStore

from commitmentos.errors import Refusal
from commitmentos.org import Approver
from commitmentos_accounts.pincode import PincodeClient

URL = "https://commitmentos.example"
ENV = {
    **{name: f"{name.lower()}-".ljust(40, "x") for name in SECRETS},
    "NEO4J_URI": "neo4j+s://abc.databases.neo4j.io", "NEO4J_USERNAME": "abc", "NEO4J_PASSWORD": "pw",
    "PUBLIC_URL": URL,
}


class Copy:
    """One running copy of the hosted server."""

    def __init__(self, portal, store):
        self.portal = portal
        self.app, self.core = build_app(Config.from_env(ENV), store, PincodeClient(source="offline", fault=""))

    def http(self, method, path, token=None, cookies=None, **kw):
        headers = kw.pop("headers", {})
        if token:
            headers["Authorization"] = f"Bearer {ENV.get(token, token)}"

        async def run():
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=self.app), base_url=URL,
                                          cookies=cookies) as client:
                return await client.request(method, path, headers=headers, **kw)

        return self.portal.call(run)

    def rpc(self, token, method, params=None):
        resp = self.http("POST", "/mcp", token, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                         headers={"Accept": "application/json, text/event-stream"})
        assert resp.status_code == 200, resp.text
        return resp.json()["result"]

    def call(self, token, tool, **args):
        return json.loads(self.rpc(token, "tools/call", {"name": tool, "arguments": args})["content"][0]["text"])


@pytest.fixture
def copies(store):
    """Two copies of the server over one graph, as a serverless host runs them."""
    lazy = [LazyStore(lambda: store, first_use=fill_demo) for _ in range(2)]
    with anyio.from_thread.start_blocking_portal() as portal:
        a, b = Copy(portal, lazy[0]), Copy(portal, lazy[1])
        with portal.wrap_async_context_manager(a.app.app.router.lifespan_context(a.app.app)), \
                portal.wrap_async_context_manager(b.app.app.router.lifespan_context(b.app.app)):
            yield a, b


@pytest.mark.parametrize("path", ["/data/customer/cust-nimbus", "/data/insights", "/data/policy", "/mcp"])
def test_no_token_no_data(copies, path):
    for token in (None, "wrong", "ADMIN_TOKEN", "SESSION_SECRET"):
        resp = copies[0].http("GET", path, token)
        assert resp.status_code == 401 and "Bearer" in resp.headers["www-authenticate"]
        assert "nimbus" not in resp.text.lower()


def test_every_route_the_server_has_is_closed_without_a_token(copies):
    """A route added later must not be open by accident."""
    app = copies[0].app.app
    open_paths = {"/health", "/approvals/sign-in", "/approvals/sign-out"}
    for route in app.routes:
        path = route.path.replace("{subject_id}", "cust-nimbus").replace("{approval_id}", "a-1")
        for method in (route.methods or {"GET", "POST"}) - {"HEAD", "OPTIONS"}:
            if path not in open_paths:
                assert copies[0].http(method, path).status_code in (303, 401, 404, 405), (method, path)
    assert copies[0].http("GET", "/health").json() == {"ok": True}
    assert copies[0].http("GET", "/docs").status_code == 404


def test_a_token_opens_the_data_pages(copies):
    assert copies[0].http("GET", "/data/customer/cust-nimbus", "AUDITOR_TOKEN").status_code == 200
    assert copies[0].http("GET", "/screens/customer/cust-nimbus", "AUDITOR_TOKEN").status_code == 200


def test_the_memory_screen_fits_vercels_reply_limit(copies):
    resp = copies[0].http("GET", "/screens/customer/cust-nimbus", "AUDITOR_TOKEN", headers={"Accept-Encoding": "gzip"})
    assert resp.headers["content-encoding"] == "gzip"
    assert int(resp.headers["content-length"]) < 4_500_000


def test_reset_needs_the_admin_token(copies):
    assert copies[0].http("POST", "/admin/reset", "SALES_TOKEN").status_code == 401
    assert copies[0].http("POST", "/admin/reset", "ADMIN_TOKEN").status_code == 200


def test_each_agent_sees_and_uses_only_its_tools(copies):
    a, _ = copies
    for token, agent in (("SALES_TOKEN", "sales-agent"), ("BILLING_TOKEN", "billing-agent"), ("AUDITOR_TOKEN", "auditor")):
        assert {t["name"] for t in a.rpc(token, "tools/list")["tools"]} == TOOLS[agent]
    writes = {"commitment_record": {"kind": "note", "what": "x"}, "commitment_close": {"commitment_id": "c", "outcome": "kept", "reason": "x"},
              "commitment_update": {"commitment_id": "c", "expected_version": 1, "changes": {"what": "x"}},
              "approval_request": {"target_id": "c", "action": "account_hold", "reason": "x"}, "invoice_send": {"invoice_id": "inv-902"}}
    for tool, args in writes.items():
        assert a.call("AUDITOR_TOKEN", tool, **args)["error"]["error_code"] == "PERMISSION_DENIED_READ_ONLY", tool
    refused = a.call("SALES_TOKEN", "account_hold", customer_id="cust-nimbus", reason="late")
    assert refused["error"]["error_code"] == "PERMISSION_DENIED_READ_ONLY"
    assert a.call("BILLING_TOKEN", "customer_read", customer_id="cust-nimbus")["customer"]["on_hold"] is False
    assert a.call("BILLING_TOKEN", "account_hold", customer_id="cust-nimbus", reason="late")["on_hold"] is True


def test_limits_match_the_console(copies):
    panes = json.loads(Path("agent/commitmentos_agent/panes.json").read_text(encoding="utf-8"))["panes"]
    known = {"sales": "sales-agent", "support": "support-agent", "billing": "billing-agent", "install": "install-agent"}
    listed = panes if isinstance(panes, dict) else {p["id"]: p for p in panes}
    for pane, agent in known.items():
        assert set(listed[pane]["tools"]) <= TOOLS[agent]


def test_sign_in_on_one_copy_works_on_the_other(copies):
    a, b = copies
    made = a.call("SALES_TOKEN", "commitment_record", kind="promise", what="Free installation", about=["ord-nimbus-40"],
                  terms={"waives": "installation", "pincode": "560034"}, ends_when="installed")
    assert made["ok"] is True
    approval = a.call("SALES_TOKEN", "memory_check", subject_id="ord-nimbus-40")["approvals"][0]["id"]
    resp = a.http("POST", "/approvals/sign-in", json={"token": ENV["SALES_HEAD_TOKEN"]})
    assert "secure" in resp.headers["set-cookie"].lower() and "httponly" in resp.headers["set-cookie"].lower()
    cookie = {"cos_approver": resp.cookies["cos_approver"]}
    done = b.http("POST", f"/approvals/{approval}/decide", cookies=cookie, json={"decision": "approve"})
    assert done.status_code == 200 and done.json()["status"] == "approved"
    assert b.http("POST", "/approvals/sign-in", json={"token": ENV["SALES_TOKEN"]}).status_code == 403
    assert b.http("GET", "/data/insights", cookies={"cos_approver": "made-up"}).status_code == 401


def test_sessions_cant_be_forged_and_run_out():
    now = [1000.0]
    head = Approver("sales-head", "Sales head", "sales")
    ours = SignedSessions("s" * 32, {"token-1": head}, clock=lambda: now[0])
    cookie = ours.issue(head)
    assert ours.get(cookie) == head
    assert SignedSessions("t" * 32, {"token-1": head}, clock=lambda: now[0]).get(cookie) is None
    assert SignedSessions("s" * 32, {"token-2": head}, clock=lambda: now[0]).get(cookie) is None  # token changed
    for bad in ("", ".", "x.y", cookie[:-1], cookie + "é", "AAAA" + cookie):
        assert ours.get(bad) is None
    now[0] += HOURS * 3600 + 1
    assert ours.get(cookie) is None


def test_install_areas_are_shared_between_copies(copies):
    a, b = copies
    assert a.call("INSTALL_TOKEN", "install_area_add", district="Hassan", state="Karnataka")["created"] is True
    assert "Hassan" in [x["district"] for x in b.call("SALES_TOKEN", "install_area_read")["areas"]]
    assert b.call("INSTALL_TOKEN", "install_area_remove", district="Hassan", reason="moved")["ok"] is True
    assert "Hassan" not in [x["district"] for x in a.call("SALES_TOKEN", "install_area_read")["areas"]]


def test_a_failed_change_is_taken_back_and_nothing_else(store):
    fill_demo(store)
    ours, other_copy = GraphInstallAreas(store), GraphInstallAreas(store)
    start = ours.read()
    for change in (lambda: ours.upsert("Hassan", "Karnataka"), lambda: ours.remove("Mysore"),
                   lambda: ours.upsert("Mysore", "Karnataka", "new note")):
        with pytest.raises(ZeroDivisionError), ours.undo_on_error():
            change()
            assert ours.read() != start
            raise ZeroDivisionError
        assert ours.read() == start
    with pytest.raises(ZeroDivisionError), ours.undo_on_error():
        ours.remove("Mysore")
        elsewhere = Thread(target=other_copy.upsert, args=("Udupi", "Karnataka"))
        elsewhere.start()
        elsewhere.join()
        raise ZeroDivisionError
    assert {a["district"] for a in ours.read()} == {a["district"] for a in start} | {"Udupi"}
    with ours.undo_on_error():
        ours.upsert("Hassan", "Karnataka")
    assert "Hassan" in [a["district"] for a in ours.read()]


def test_first_use_repairs_a_half_filled_graph(store):
    from commitmentos_accounts.seed import seed_tx

    with store.transaction() as tx:
        seed_tx(tx, None, False)
    with pytest.raises(Refusal):  # missing is an error, never "installs nowhere"
        GraphInstallAreas(store).read()
    fill_demo(store)
    assert len(GraphInstallAreas(store).read()) == 4


def test_two_copies_can_fill_an_empty_graph_at_once(store):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: fill_demo(store), range(4)))
    with store.transaction() as tx:
        assert len(tx.find("Agent")) == 6


def test_first_use_fills_an_empty_graph_only(copies, store):
    a, b = copies
    a.call("SALES_TOKEN", "commitment_record", kind="learned", what="No calls 12 to 3", about=["cust-nimbus"],
           heard_from="Nimbus ops desk", applies_when="before calling")
    assert b.call("SALES_TOKEN", "memory_check", subject_id="cust-nimbus")["ok"] is True
    with store.transaction() as tx:
        assert len(tx.find("Commitment")) == 1
    GraphInstallAreas(store).remove("Mysore")
    fill_demo(store)
    assert "Mysore" not in [x["district"] for x in GraphInstallAreas(store).read()]


@pytest.mark.parametrize("change", [
    {"SALES_TOKEN": ""}, {"SALES_TOKEN": "change-me-sales"}, {"ADMIN_TOKEN": "short"},
    {"SUPPORT_TOKEN": ENV["SALES_TOKEN"]}, {"NEO4J_PASSWORD": ""}, {"NEO4J_URI": "bolt://example:7687"},
])
def test_unsafe_settings_answer_503(change):
    with pytest.raises(ConfigError) as problem:
        Config.from_env({**ENV, **change})
    assert ENV["SALES_TOKEN"] not in str(problem.value)
    app = app_from_env({**ENV, **change})

    async def run():
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=URL) as client:
            return await client.get("/data/insights")

    assert anyio.run(run).status_code == 503
