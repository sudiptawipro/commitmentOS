"""Wayloom, the second customer: its rules hold on the server, and its memory never mixes with Ovenly's."""

from __future__ import annotations

import json

import pytest
from commitmentos_product.seed import reset, seed

from commitmentos.store import MemoryStore

PROMISE = {"kind": "promise", "what": "The old orders API stays on until 30 June", "about": ["svc-orders-api"],
           "terms": {"keeps": "svc-orders-api"}, "ends_when": "30 June"}
PAUSE = {"subject_id": "site-test", "when": "Thursday, 2 to 6 PM", "reason": "The database needs an upgrade"}
FOREIGN = ("ovenly", "nimbus", "oven", "install", "invoice", "pincode", "ticket", "credit")


def _code(out):
    return (out.get("error") or {}).get("error_code")


def _plan(wayloom, who="design", **more):
    out = wayloom.call(who, "commitment_record", {
        "kind": "plan", "what": "Six drivers try the new map on the test site", "about": ["site-test"],
        "happens_when": "Thursday at 3 PM", **more})
    assert out["ok"], out
    return out["commitment"]


def _answer(wayloom, head, verb):
    approval = next(a for a in wayloom.http("GET", "/data/customer/cust-kesar").json()["approvals"] if a["status"] == "pending")
    wayloom.cookies.clear()
    wayloom.sign_in(head)
    return wayloom.http("POST", f"/approvals/{approval['id']}/decide", json={"decision": verb})


def _site(wayloom):
    return wayloom.call("founder", "project_read", {"customer_id": "cust-kesar"})["test_sites"][0]["status"]


def test_a_release_cannot_remove_what_product_promised_to_keep(wayloom):
    promise = wayloom.call("product", "commitment_record", PROMISE)
    assert promise["commitment"]["value"] == 60000 and promise["approval"]["approver_name"] == "Product head"

    refused = wayloom.call("engineering", "release_ship", {"subject_id": "rel-24"})
    step = refused["error"]["next_action"]
    assert _code(refused) == "PROMISE_IN_FORCE" and "Product agent" in refused["error"]["message"]
    shipped = wayloom.call("engineering", step["tool"], step["arguments"])
    assert shipped["ok"] and shipped["release"]["left_out"] == ["remove-orders-api"]

    again = wayloom.call("engineering", "release_ship", {"subject_id": "rel-24"})
    assert again["already_shipped"] and again["release"]["left_out"] == ["remove-orders-api"]


def test_without_a_promise_the_whole_release_ships(wayloom):
    out = wayloom.call("engineering", "release_ship", {"subject_id": "rel-24"})
    assert out["ok"] and "remove-orders-api" in out["release"]["shipped"]
    project = wayloom.call("product", "project_read", {"customer_id": "cust-kesar"})
    assert project["services"][0]["status"] == "removed"


def test_a_promise_that_names_no_service_comes_back_with_the_fix(wayloom):
    out = wayloom.call("product", "commitment_record", {**PROMISE, "terms": None})
    assert _code(out) == "VALIDATION_ERROR"
    step = out["error"]["next_action"]
    assert wayloom.call("product", step["tool"], step["arguments"])["ok"]


@pytest.mark.parametrize("tool,args", [("release_ship", {"subject_id": "rel-24"}), ("pause_test_site", PAUSE)])
@pytest.mark.parametrize("who", ["product", "design", "success", "founder"])
def test_only_engineering_ships_or_takes_the_test_site_down(wayloom, who, tool, args):
    assert _code(wayloom.call(who, tool, args)) == "PERMISSION_DENIED_READ_ONLY"


def test_engineering_and_design_do_not_make_promises(wayloom):
    for who in ("engineering", "design"):
        assert _code(wayloom.call(who, "commitment_record", PROMISE)) == "KIND_NOT_ALLOWED"


def test_a_bug_has_one_team_on_it(wayloom):
    mine = {"kind": "handling", "what": "Fixing the freeze", "about": ["bug-57"]}
    assert wayloom.call("engineering", "commitment_record", mine)["ok"]
    assert _code(wayloom.call("success", "commitment_record", {**mine, "what": "Looking into the freeze"})) == "ALREADY_HANDLED"


def test_handling_the_whole_project_is_turned_into_one_record(wayloom):
    out = wayloom.call("success", "commitment_record", {"kind": "handling", "what": "The freeze", "about": ["cust-kesar", "bug-57"]})
    step = out["error"]["next_action"]
    assert _code(out) == "VALIDATION_ERROR" and step["arguments"]["about"] == ["bug-57"]
    assert wayloom.call("success", step["tool"], step["arguments"])["ok"]


@pytest.mark.parametrize("verb,status", [("approve", "going down"), ("decline", "up")])
def test_the_head_whose_plan_is_crossed_decides_about_the_test_site(wayloom, verb, status):
    _plan(wayloom)
    refused = wayloom.call("engineering", "pause_test_site", PAUSE)
    step = refused["error"]["next_action"]
    assert _code(refused) == "CROSSES_PLAN" and "Design" in refused["error"]["message"]
    assert wayloom.call("engineering", step["tool"], step["arguments"])["ok"] and _site(wayloom) == "up"
    assert _answer(wayloom, "design_head", verb).status_code == 200
    assert _site(wayloom) == status


def test_two_crossed_plans_need_both_heads(wayloom):
    _plan(wayloom)
    _plan(wayloom, "success", what="Train two new dispatchers on the test site")
    for n, before in enumerate(("up", "up")):
        assert _site(wayloom) == before
        refused = wayloom.call("engineering", "pause_test_site", PAUSE)
        if n == 0:
            first = refused["error"]["details"]["owner"]
        step = refused["error"]["next_action"]
        plans = {p["owner"]: p["id"] for p in wayloom.call("founder", "memory_check", {"subject_id": "site-test"})["plans"]}
        owner = first if n == 0 else next(o for o in plans if o != first)
        assert wayloom.call("engineering", "approval_request", {**step["arguments"], "target_id": plans[owner]})["ok"]
        assert _answer(wayloom, f"{owner}_head", "approve").status_code == 200
    assert _site(wayloom) == "going down"


def test_its_own_plan_does_not_stop_engineering(wayloom):
    _plan(wayloom, "engineering")
    assert wayloom.call("engineering", "pause_test_site", PAUSE)["ok"] and _site(wayloom) == "going down"


def test_a_decision_needs_its_reason(wayloom):
    out = wayloom.call("design", "commitment_record", {"kind": "decision", "what": "Phone code, not a password", "about": ["ftr-sign-in"]})
    assert _code(out) == "REASON_REQUIRED"


def test_agents_read_nothing_about_ovens(wayloom):
    """The core's own examples are Ovenly's. An agent may copy an example, so none may reach Wayloom's."""
    async def listed():
        async with wayloom._client("product") as client:
            return [t.model_dump(mode="json", include={"name", "description", "input_schema"}) for t in await client.list_tools()], \
                client.instructions if hasattr(client, "instructions") else ""

    tools, _ = wayloom.portal.call(listed)
    assert {"project_read", "release_ship", "pause_test_site"} <= {t["name"] for t in tools}
    texts = {t["name"]: json.dumps(t) for t in tools} | {"instructions": wayloom.core.mcp.instructions}
    refusals = [("product", "memory_check", {"subject_id": "nothing"}), ("design", "commitment_record", {"kind": "plan", "what": "x", "about": ["nope"]}),
                ("engineering", "commitment_record", PROMISE), ("product", "commitment_record", {**PROMISE, "kind": "learned"}),
                ("product", "approval_request", {"target_id": "none", "action": "pause_test_site", "reason": "x"})]
    texts |= {f"{who} {tool} {i}": json.dumps(wayloom.call(who, tool, args)) for i, (who, tool, args) in enumerate(refusals)}
    for where, text in texts.items():
        assert not [w for w in FOREIGN if w in text.lower()], (where, text)


def test_its_screens_speak_of_wayloom(wayloom):
    wayloom.call("product", "commitment_record", PROMISE)
    _plan(wayloom)
    wayloom.sign_in("product_head")
    for path in ("/screens/customer/cust-kesar", f"/answer/approval/{wayloom.http('GET', '/data/customer/cust-kesar').json()['approvals'][0]['id']}"):
        page = wayloom.http("GET", path)
        assert page.status_code == 200, path
        assert not [w for w in ("Ovenly", "Nimbus") if w in page.text], path


def test_each_customers_tokens_work_only_on_its_own_server(wayloom, mcp):
    from tests.contract.conftest import TOKENS, WAYLOOM_TOKENS

    for token in (v for k, v in WAYLOOM_TOKENS.items() if "HEAD" not in k):
        assert wayloom.call(token, "whoami")["ok"] and _code(mcp.call(token, "whoami")) == "UNAUTHENTICATED"
    for token in (TOKENS["SALES_TOKEN"], TOKENS["AUDITOR_TOKEN"]):
        assert _code(wayloom.call(token, "whoami")) == "UNAUTHENTICATED"


def test_a_reset_empties_only_its_own_memory():
    from commitmentos_accounts.seed import seed as seed_ovenly

    ours, theirs = MemoryStore(), MemoryStore()
    seed(ours)
    seed_ovenly(theirs)
    with theirs.transaction() as tx:
        before = {n["id"] for n in tx.find("Agent")}
    reset(ours)
    with pytest.raises(RuntimeError, match="another company"):  # pointed at Ovenly's database by mistake
        reset(theirs)
    with theirs.transaction() as tx:
        assert {n["id"] for n in tx.find("Agent")} == before and tx.get("cust-nimbus")
    with ours.transaction() as tx:
        assert tx.get("cust-kesar") and not tx.get("cust-nimbus")
