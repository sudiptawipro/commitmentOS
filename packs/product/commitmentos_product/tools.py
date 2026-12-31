"""The product-team pack's tools.

project_read       a customer's project: its releases, bugs, features, services and test site
release_ship       ships a release; refuses a change that breaks a live promise
pause_test_site    takes the test site down; refuses when another team plans to use it

Only the Engineering agent has the release right the last two need. Their checks run on the server, so an agent
can't skip them. Both take subject_id, the name memory_check uses, so a refusal is saved against its record.
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import Field

from commitmentos.commitments import check, owner_of, write_event
from commitmentos.contracts import output
from commitmentos.errors import Refusal
from commitmentos.model import now
from commitmentos.org import Caller
from commitmentos.rules import get_or_404, require_writer, team_words
from commitmentos.server import CommitmentServer, current_caller
from commitmentos.store.base import GraphTx, Node

from commitmentos_product.seed import RELEASE_RIGHT, reset

PAUSE = "pause_test_site"
GROUPS = {"Release": "releases", "Bug": "bugs", "Feature": "features", "Service": "services", "TestSite": "test_sites"}
FIELDS = ("id", "name", "what", "status", "changes", "shipped", "left_out")
_OLD_API = re.compile(r"\b(?:old|orders?)\W+(?:\w+\W+)?API\b", re.I)


def _of_kind(tx: GraphTx, node_id: str, label: str, words: str) -> Node:
    node = get_or_404(tx, node_id, words)
    if node["label"] != label:
        raise Refusal("VALIDATION_ERROR", f"{node_id} is not a {words}.",
                      instruction=f"Find the {words}'s id with project_read, then call the tool again.",
                      tool="project_read", arguments={"customer_id": "cust-kesar"}, details={"field": "subject_id"})
    return node


def _may_release(caller: Caller, action: str) -> None:
    require_writer(caller)
    if not caller.may(RELEASE_RIGHT):
        raise Refusal("PERMISSION_DENIED_READ_ONLY", f"Only the Engineering agent can {action}. {caller.name} may not.",
                      details={"agent": caller.agent_id, "needs": RELEASE_RIGHT})


# -- checks on what goes into the memory ---------------------------------------


def keep_guard(tx: GraphTx, caller: Caller, draft: dict[str, Any]) -> None:
    """A promise to keep a service running must name it in terms.keeps, or no rule could protect it."""
    if draft.get("kind") != "promise":
        return
    terms = draft.get("terms") or {}
    kept = terms.get("keeps")
    if kept is None and not _OLD_API.search(str(draft.get("what") or "")):
        return
    if kept is not None and (tx.get(str(kept)) or {}).get("label") == "Service":
        return
    full = {**terms, "keeps": "svc-orders-api"}
    if draft.get("commitment_id"):
        tool, arguments = "commitment_update", {"commitment_id": draft["commitment_id"], "expected_version": draft["expected_version"],
                                                "changes": {"what": draft["what"], "terms": full}}
    else:
        tool, arguments = "commitment_record", {k: v for k, v in draft.items() if v is not None} | {"terms": full}
    raise Refusal("VALIDATION_ERROR", "A promise to keep a service running needs its id in terms.keeps, so no release removes it.",
                  instruction=f"Set terms.keeps to the service's id from project_read, then call {tool} again.",
                  tool=tool, arguments=arguments, details={"field": "terms.keeps"})


def handling_guard(tx: GraphTx, caller: Caller, draft: dict[str, Any]) -> None:
    """Handling is about one piece of work. Written on the whole project, it would stop every other team."""
    about = list(draft.get("about") or [])
    wide = [i for i in about if (tx.get(i) or {}).get("label") in ("Customer", "Project")]
    if draft.get("kind") != "handling" or not wide:
        return
    rest = [i for i in about if i not in wide]
    raise Refusal("VALIDATION_ERROR", "Say which bug, release or feature you are handling, not the whole project.",
                  instruction="Record it again about the one record it concerns: a reported problem goes on its bug.",
                  tool="commitment_record" if rest else "project_read",
                  arguments={"kind": "handling", "what": draft["what"], "about": rest} if rest else {"customer_id": "cust-kesar"},
                  details={"field": "about"})


def keep_value(tx: GraphTx, draft: dict[str, Any]) -> int | None:
    """Keeping a service on is worth what it costs to run, whatever value the agent sent."""
    kept = (draft.get("terms") or {}).get("keeps")
    return (tx.get(str(kept)) or {}).get("keep_cost") if draft.get("kind") == "promise" and kept else None


# -- actions --------------------------------------------------------------------


def read_project(tx: GraphTx, customer_id: str) -> dict[str, Any]:
    customer = _of_kind(tx, customer_id, "Customer", "customer")
    out: dict[str, Any] = {"ok": True, "customer": {k: customer.get(k) for k in ("id", "name", "about", "city", "contact")},
                           "projects": [], **{g: [] for g in GROUPS.values()}}
    for project in tx.into(customer_id, "FOR"):
        out["projects"].append({k: project.get(k) for k in ("id", "name", "what", "status")})
        for node in tx.into(project["id"], "FOR"):
            if node["label"] in GROUPS:
                out[GROUPS[node["label"]]].append({k: node[k] for k in FIELDS if node.get(k) is not None})
    out["reminder"] = "These are the company's records. Promises, plans and lessons are in memory_check, not here."
    return out


def ship(tx: GraphTx, caller: Caller, release_id: str, leave_out: list[str]) -> dict[str, Any]:
    _may_release(caller, "ship a release")
    release = _of_kind(tx, release_id, "Release", "release")
    tx.lock(release_id)
    if release.get("status") == "shipped":
        return {"ok": True, "release": _release(release), "already_shipped": True}
    changes = {c["item"]: c for c in release.get("changes") or []}
    unknown = sorted(set(leave_out) - set(changes))
    if unknown:
        raise Refusal("VALIDATION_ERROR", f"{', '.join(unknown)} is not in {release['name']}; it holds {', '.join(changes)}.",
                      details={"field": "leave_out"})
    going = [c for c in changes.values() if c["item"] not in leave_out]
    if not going:
        raise Refusal("VALIDATION_ERROR", f"Leaving all of that out leaves nothing in {release['name']} to ship.",
                      instruction="Don't ship it. Tell the person what stands in the way.", details={"field": "leave_out"})
    for item in check(tx, release_id):
        kept = (item.get("terms") or {}).get("keeps")
        broken = [c["item"] for c in going if kept and c.get("retires") == kept]
        if item["kind"] != "promise" or not broken:
            continue
        maker = (tx.get(item["made_by"]) or {}).get("name", item["made_by"])
        agreed = (f", agreed by the {(tx.get(item['agreed_by']) or {}).get('name')}" if item.get("agreed_by")
                  else " (waiting on a head)" if item["status"] == "pending" else "")
        raise Refusal(
            "PROMISE_IN_FORCE",
            f"The {maker} promised: {item['what']}{agreed}. {release['name']} removes the {tx.get(kept)['name']}, which would break it.",
            instruction="Don't remove it. Ship the release again without that change.",
            tool="release_ship", arguments={"subject_id": release_id, "leave_out": sorted({*leave_out, *broken})},
            details={"promise_id": item["id"], "owner": item["owner"], "made_by": item["made_by"], "status": item["status"]})
    left = [i for i in changes if i in leave_out]
    updated = tx.update(release_id, {"status": "shipped", "shipped": [c["item"] for c in going], "left_out": left,
                                     "shipped_at": now(), "shipped_by": caller.agent_id})
    for change in going:
        if change.get("retires"):
            tx.update(change["retires"], {"status": "removed"})
    without = "; ".join(changes[i]["what"] for i in left)
    write_event(tx, actor=caller.agent_id, action="release_ship", target=release_id, subjects=[release_id],
                summary=f"Shipped {release['name']}" + (f", leaving out: {without}" if left else ""))
    return {"ok": True, "release": _release(updated), "left_out": [changes[i]["what"] for i in left]}


def _release(node: Node) -> dict[str, Any]:
    return {k: node[k] for k in FIELDS if node.get(k) is not None}


def _plans_on(tx: GraphTx, site: Node, team: str | None) -> list[dict[str, Any]]:
    """Other teams' live plans that need this test site, unless their head has agreed to a pause."""
    wide = {site["id"], *(p["id"] for p in tx.out(site["id"], "FOR"))}
    plans = [i for i in check(tx, site["id"]) if i["kind"] == "plan" and i["owner"] != team
             and (wide & set(i.get("about") or []) or "test site" in i["what"].lower())]
    return sorted(plans, key=lambda i: site["id"] not in (i.get("about") or []))


def pause(tx: GraphTx, caller: Caller, site_id: str, when: str, reason: str) -> dict[str, Any]:
    _may_release(caller, "take the test site down")
    site = _of_kind(tx, site_id, "TestSite", "test site")
    for field, value in (("when", when), ("reason", reason)):
        if not value.strip():
            raise Refusal("VALIDATION_ERROR", f"Say {field} the test site goes down in {field}." if field == "when"
                          else "Say why the test site goes down in reason.", details={"field": field})
    tx.lock(site_id)
    crossed = _plans_on(tx, site, caller.team)
    if crossed:
        plan = crossed[0]
        team = team_words(tx, plan["owner"])
        raise Refusal(
            "CROSSES_PLAN", f"{team} plans: {plan['what']} ({plan.get('happens_when')}). Taking the test site down would cut across it.",
            instruction=f"Leave the test site up. Ask the {team} head with approval_request.", tool="approval_request",
            arguments={"target_id": plan["id"], "action": PAUSE, "reason": reason,
                       "params": {"subject_id": site_id, "when": when}},
            details={"plan_id": plan["id"], "owner": plan["owner"], "made_by": plan["made_by"]})
    return apply_pause(tx, caller.agent_id, site, when, reason)


def apply_pause(tx: GraphTx, actor: str, site: Node, when: str, reason: str) -> dict[str, Any]:
    tx.update(site["id"], {"status": "going down", "down_when": when, "down_reason": reason})
    write_event(tx, actor=actor, action=PAUSE, target=site["id"], subjects=[site["id"]],
                summary=f"The test site goes down {when}: {reason}")
    return {"ok": True, "test_site": site["id"], "status": "going down", "when": when}


def pause_applier(tx: GraphTx, approval: Node, target: Node, approver: Any) -> str:
    """What the server does once the head agrees. Another team's plan still needs that team's own head."""
    params = approval.get("params") or {}
    site = tx.get(str(params.get("subject_id") or ""))
    if site is None or site["label"] != "TestSite":
        return f"{approver.name} approved it, but no test site was named, so nothing was taken down"
    asker = tx.get(approval.get("requested_by") or "") or {}
    if RELEASE_RIGHT not in (asker.get("rights") or []):
        return f"{approver.name} approved it, but only the Engineering agent can take the test site down, so it stays up"
    agreed = {owner_of(tx, target["id"])}
    for plan in _plans_on(tx, site, asker.get("team")):
        if any(a["action"] == PAUSE and a["status"] == "approved" for a in tx.into(plan["id"], "TARGETS")):
            agreed.add(plan["owner"])
    waiting = sorted({team_words(tx, p["owner"]) for p in _plans_on(tx, site, asker.get("team")) if p["owner"] not in agreed})
    if waiting:
        return f"{approver.name} approved it, but it also crosses a plan of {', '.join(waiting)}, whose head must agree too"
    apply_pause(tx, asker["id"], site, str(params.get("when") or "soon"), f"{approval.get('reason')} (approved by {approver.name})")
    return f"{approver.name} approved: the test site goes down {params.get('when') or 'soon'}"


# -- registration ---------------------------------------------------------------


def register(core: CommitmentServer) -> None:
    for guard in (keep_guard, handling_guard):
        core.service.add_guard(guard)
    core.service.add_valuer(keep_value)
    core.approvals.add_action(PAUSE, pause_applier)
    store = core.store
    core.on_reset(lambda examples=False: reset(store))
    rows = {"type": "array", "items": {"type": "object"}}

    @core.tool("project_read", read_only=True, output_schema=output(
        customer={"type": "object"}, projects=rows, **{g: rows for g in GROUPS.values()}))
    def project_read(
        customer_id: Annotated[str, Field(description="The customer id, such as cust-kesar")],
    ) -> dict[str, Any]:
        """A customer's project from the company's systems: its releases with what each one changes, bugs,
        features, services and test site. Promises and plans are in memory_check, not here."""
        current_caller()
        with store.transaction() as tx:
            return read_project(tx, customer_id)

    @core.tool("release_ship", destructive=True, output_schema=output(release={"type": "object"}))
    def release_ship(
        subject_id: Annotated[str, Field(description="The release id, such as rel-24")],
        leave_out: Annotated[list[str] | None, Field(description="Changes to hold back, by item, such as "
                                                     "['offline-mode']; leave it out to ship them all")] = None,
    ) -> dict[str, Any]:
        """Ship a release to the customer. Engineering only. The server checks linked promises first and
        refuses a change that breaks one."""
        caller = current_caller()
        with store.transaction() as tx:
            return ship(tx, caller, subject_id, leave_out or [])

    @core.tool(PAUSE, destructive=True, output_schema=output(test_site={"type": "string"}, status={"type": "string"}))
    def pause_test_site(
        subject_id: Annotated[str, Field(description="The test site's id, such as site-test")],
        when: Annotated[str, Field(description="When it goes down, such as 'Thursday, 2 to 6 PM'")],
        reason: Annotated[str, Field(description="Why, such as 'the database needs an upgrade'")],
    ) -> dict[str, Any]:
        """Take the test site down for a while. Engineering only. The server checks linked plans first; a pause
        that crosses another team's plan is refused and must go to that team's head."""
        caller = current_caller()
        with store.transaction() as tx:
            return pause(tx, caller, subject_id, when, reason)
