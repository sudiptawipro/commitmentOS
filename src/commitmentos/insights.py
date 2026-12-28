"""What the shared memory did: saved refusals, a customer's story, and patterns across agents.

Read only for agents. The server saves a Refusal each time a rule stops a tool
call; nothing here is an MCP tool. The screens, the console and the insights
page read these views over plain HTTP.
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import datetime
from typing import Any

from commitmentos.model import new_id, now
from commitmentos.org import Caller
from commitmentos.store.base import GraphStore, GraphTx

log = logging.getLogger(__name__)

# Rules in plain words, for people.
RULE_WORDS: dict[str, str] = {
    "PROMISE_IN_FORCE": "A promise is in force",
    "CROSSES_PLAN": "Crosses another team's plan",
    "ALREADY_HANDLED": "Someone is already on it",
    "OWNER_APPROVAL_REQUIRED": "Belongs to another team",
    "OUTSIDE_INSTALL_AREA": "Outside the install area",
    "PERMISSION_DENIED_READ_ONLY": "Read-only agent",
    "REASON_REQUIRED": "A decision needs its reason",
    "KIND_NOT_ALLOWED": "Not this team's kind of item",
    "VERSION_CONFLICT": "Changed by someone else first",
    "VALIDATION_ERROR": "Input incomplete",
    "NOT_FOUND": "Unknown id",
    "UPSTREAM_TIMEOUT": "Lookup timed out",
    "UPSTREAM_ERROR": "Lookup failed",
}

# Codes that mean the shared memory stopped a mistake, as against a typo.
# A memory rule blocks an agent because of what another team wrote, or because of its role.
# Other refusals (a missing field, a kind this team doesn't record) send the agent back with
# a hint to fix its own call; they are saved but not counted as mistakes stopped.
MEMORY_RULES = {"PROMISE_IN_FORCE", "CROSSES_PLAN", "ALREADY_HANDLED", "OWNER_APPROVAL_REQUIRED",
                "OUTSIDE_INSTALL_AREA", "PERMISSION_DENIED_READ_ONLY"}

_SUBJECT_ARGS = ("subject_id", "invoice_id", "customer_id", "order_id", "ticket_id")

Affects = Callable[[dict[str, Any]], set[str] | None]


def _subjects(tx: GraphTx, args: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for key in _SUBJECT_ARGS:
        if isinstance(args.get(key), str):
            ids.append(args[key])
    for sid in args.get("about") or []:
        if isinstance(sid, str):
            ids.append(sid)
    for key in ("commitment_id", "on", "target_id"):
        cid = args.get(key)
        if isinstance(cid, str):
            node = tx.get(cid)
            if node is not None:
                ids += list(node.get("about_ids") or [])
    return list(dict.fromkeys(ids))


def _team_of_agent(tx: GraphTx, agent_id: str | None) -> str | None:
    if not agent_id:
        return None
    agent = tx.get(agent_id)
    return agent.get("team") if agent else None


def _blocking(tx: GraphTx, details: dict[str, Any]) -> tuple[str | None, str | None]:
    """(the item in the way, the team that owns it), from a refusal's details."""
    item_id = details.get("promise_id") or details.get("plan_id") or details.get("item_id")
    team = details.get("owner")
    if not team and item_id:
        node = tx.get(item_id)
        team = node.get("owner") if node else None
    if not team and details.get("handled_by"):
        team = _team_of_agent(tx, details["handled_by"])
    return item_id, team


def record_refusal(store: GraphStore, caller: Caller, tool: str, args: dict[str, Any], env: dict[str, Any]) -> None:
    """Save one Refusal: who was stopped, by which rule, and whose item stood in the way.

    It runs after the refused call's own transaction rolled back. A failure here
    never changes the reply the agent gets."""
    err = env.get("error") or {}
    try:
        with store.transaction() as tx:
            item_id, team = _blocking(tx, err.get("details") or {})
            nxt = err.get("next_action") or {}
            tx.create("Refusal", {
                "id": new_id("ref"),
                "at": now(),
                "code": err.get("error_code"),
                "message": err.get("message"),
                "tool": tool,
                "agent": caller.agent_id,
                "team": caller.team,
                "subject_ids": _subjects(tx, args),
                "blocked_by_item": item_id,
                "blocked_by_team": team,
                "next_tool": nxt.get("tool"),
                "next_instruction": nxt.get("instruction"),
                "request_id": args.get("request_id"),
            })
    except Exception:  # noqa: BLE001
        log.exception("could not save a refusal for %s", tool)


def _names(tx: GraphTx) -> dict[str, str]:
    out: dict[str, str] = {}
    for label in ("Agent", "Team", "Person"):
        for n in tx.find(label):
            out[n["id"]] = n.get("name", n["id"])
    return out


def _reach(tx: GraphTx, subject_id: str) -> set[str]:
    reach = {subject_id}
    frontier = {subject_id}
    for _ in range(2):
        nxt: set[str] = set()
        for node_id in frontier:
            for n in tx.out(node_id, "FOR") + tx.into(node_id, "FOR"):
                if n["id"] not in reach:
                    nxt.add(n["id"])
        reach |= nxt
        frontier = nxt
    return reach


def _minutes_since(iso: str | None, now_iso: str) -> int | None:
    if not iso:
        return None
    try:
        a = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        b = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        return max(0, int((b - a).total_seconds() // 60))
    except ValueError:
        return None


def _respect_line(item: dict[str, Any], names: dict[str, str]) -> tuple[str, str]:
    """(what to respect, why), in plain words, for a team that didn't write the item."""
    owner = names.get(item.get("owner") or "", item.get("owner") or "another team")
    what = item["what"]
    pending = " It is waiting on a head's approval." if item.get("status") == "pending" else ""
    kind = item["kind"]
    if kind == "promise":
        agreed = f" Agreed by {names.get(item['agreed_by'], item['agreed_by'])}." if item.get("agreed_by") else ""
        return f"Keep {owner}'s promise: {what}", f"Made by {names.get(item.get('made_by') or '', item.get('made_by'))}.{agreed}{pending}"
    if kind == "handling":
        return f"{owner} is already on it", f"{what}. Leave a note on their item instead of starting your own."
    if kind == "decision":
        why = f"Reason: {item['reason']}." if item.get("reason") else ""
        agreed = f" Agreed by {names.get(item['agreed_by'], item['agreed_by'])}." if item.get("agreed_by") else ""
        return f"Don't undo {owner}'s decision: {what}", f"{why}{agreed}{pending}".strip()
    if kind == "learned":
        heard = f"Heard from {item['heard_from']}." if item.get("heard_from") else ""
        when = f" Applies {item['applies_when'][0].lower() + item['applies_when'][1:]}." if item.get("applies_when") else ""
        return what, f"{heard}{when}".strip()
    if kind == "plan":
        when = f" ({item['happens_when']})" if item.get("happens_when") else ""
        return f"Don't work against {owner}'s plan", f"{what}{when}.{pending}"
    return what, ""


def customer_data(tx: GraphTx, subject_id: str, affects: Affects | None = None) -> dict[str, Any]:
    """One customer's (or record's) memory, told several ways: before-you-act per team,
    a timeline, the records it touches, approvals with what's at stake, and refusals."""
    from commitmentos.screens import _touched, memory_view  # the screen's own read, one source of truth

    view = memory_view(tx, subject_id)
    names = _names(tx)
    reach = _reach(tx, subject_id)
    stamp = now()

    teams = [t for t in tx.find("Team") if t["id"] != "audit"]
    before: list[dict[str, Any]] = []
    for team in sorted(teams, key=lambda t: t.get("name", t["id"])):
        rows = []
        for item in view["live"]:
            if item.get("owner") == team["id"]:
                continue
            reach_teams = affects(item) if affects else None
            if reach_teams is not None and team["id"] not in reach_teams:
                continue
            rule, why = _respect_line(item, names)
            rows.append({"kind": item["kind"], "rule": rule, "why": why, "item_id": item["id"],
                         "status": item.get("status"), "owner": item.get("owner")})
        before.append({"team": team["id"], "name": team.get("name", team["id"]), "items": rows})

    refusals = [r for r in tx.find("Refusal") if set(r.get("subject_ids") or []) & reach]
    refusals.sort(key=lambda r: r.get("at") or "")

    timeline: list[dict[str, Any]] = []
    for e in view["events"]:
        actor = e.get("actor") or ""
        timeline.append({"at": e.get("at"), "who": names.get(actor, actor), "team": _team_of_agent(tx, actor)
                         or (tx.get(actor) or {}).get("team"), "what": e.get("summary") or e.get("action"),
                         "action": e.get("action"), "kind": "event"})
    for r in refusals:
        if r.get("code") not in MEMORY_RULES:
            continue
        timeline.append({"at": r.get("at"), "who": names.get(r["agent"], r["agent"]), "team": r.get("team"),
                         "what": f"was stopped: {RULE_WORDS.get(r['code'], r['code'])}. {r.get('message') or ''}".strip(),
                         "action": "refused", "code": r["code"], "kind": "refusal"})
    timeline.sort(key=lambda t: t.get("at") or "")

    records = []
    for rid in sorted(reach):
        node = tx.get(rid)
        if node is None:
            continue
        on_it = [i for i in view["live"] if rid in (i.get("about") or [])]
        records.append({"id": rid, "type": node["label"], "name": node.get("name") or node.get("what") or rid,
                        "number": node.get("number"), "status": node.get("status"), "value": node.get("value"),
                        "for": [n["id"] for n in tx.out(rid, "FOR")],
                        "items": [{"id": i["id"], "kind": i["kind"], "what": i["what"], "owner": i.get("owner"),
                                   "status": i.get("status"), "agreed_by": i.get("agreed_by")} for i in on_it]})

    approvals = []
    for a in view["approvals"]:
        a = dict(a)
        a["waiting_minutes"] = _minutes_since(a.get("created_at"), stamp) if a.get("status") == "pending" else None
        approvals.append(a)

    live = view["live"]
    return {
        "ok": True,
        "subject": {k: v for k, v in view["subject"].items() if not str(k).startswith("_")},
        "counts": dict(Counter(i["kind"] for i in live)),
        "live": live,
        "teams_involved": sorted({i.get("owner") for i in live if i.get("owner")}),
        "before_you_act": before,
        "timeline": timeline,
        "records": records,
        "touched": sorted(_touched(tx, subject_id, view["live"])),
        "approvals": approvals,
        "refusals": refusals,
        "last_change": max((t["at"] for t in timeline if t.get("at")), default=None),
        "names": names,
        "chart": view["chart"],
        "events": view["events"],
    }


START_ID = "memory-start"


def mark_start(tx: GraphTx) -> None:
    """Note when this shared memory started (first seed, or the last reset), so the
    console and Insights show only runs from since then."""
    if tx.get(START_ID) is None:
        tx.create("MemoryStart", {"id": START_ID, "started_at": now()})


def started_at(tx: GraphTx) -> str | None:
    node = tx.get(START_ID)
    return node.get("started_at") if node else None


def insights_data(tx: GraphTx) -> dict[str, Any]:
    """Patterns across every agent: rules that stopped something, team-versus-team
    crossings, what waits on a head and for how long, and each head's answers."""
    names = _names(tx)
    stamp = now()
    refusals = sorted(tx.find("Refusal"), key=lambda r: r.get("at") or "")
    stops = [r for r in refusals if r.get("code") in MEMORY_RULES]

    by_rule = Counter(r["code"] for r in stops)
    crossings: dict[str, Counter] = defaultdict(Counter)
    for r in stops:
        if r.get("blocked_by_team"):
            crossings[r.get("team") or "?"][r["blocked_by_team"]] += 1

    waiting, heads = [], defaultdict(lambda: {"approved": 0, "declined": 0, "minutes": []})
    for a in tx.find("Approval"):
        assigned = tx.out(a["id"], "ASSIGNED_TO")
        approver = assigned[0]["id"] if assigned else None
        targets = tx.out(a["id"], "TARGETS")
        what = targets[0].get("what") if targets else a.get("action")
        if a.get("status") == "pending":
            waiting.append({"id": a["id"], "what": what, "action": a.get("action"), "approver": approver,
                            "approver_name": names.get(approver or "", approver), "requested_by": a.get("requested_by"),
                            "requested_by_name": names.get(a.get("requested_by") or "", a.get("requested_by")),
                            "value": targets[0].get("value") if targets else None,
                            "waiting_minutes": _minutes_since(a.get("created_at"), stamp)})
        elif a.get("status") in ("approved", "declined") and approver:
            h = heads[approver]
            h["approved" if a["status"] == "approved" else "declined"] += 1
            took = _minutes_since(a.get("created_at"), a.get("decided_at") or stamp)
            if took is not None:
                h["minutes"].append(took)
    waiting.sort(key=lambda w: -(w["waiting_minutes"] or 0))

    head_rows = []
    for t in tx.find("Team"):
        for person in tx.out(t["id"], "HEADED_BY"):
            h = heads.get(person["id"], {"approved": 0, "declined": 0, "minutes": []})
            mins = h["minutes"]
            head_rows.append({"id": person["id"], "name": person.get("name", person["id"]), "team": t["id"],
                              "approved": h["approved"], "declined": h["declined"],
                              "average_minutes": round(sum(mins) / len(mins)) if mins else None})
    head_rows.sort(key=lambda h: (-(h["approved"] + h["declined"]), h["name"]))

    return {
        "ok": True,
        "since": started_at(tx),
        # Each commitment as it stands now, so a run's story can say what happened to its writes since.
        "items": {c["id"]: {"what": c.get("what"), "status": c.get("status"),
                            "agreed_by": next((n.get("name") for n in tx.out(c["id"], "AGREED_BY")), None)}
                  for c in tx.find("Commitment")},
        "stopped": len(stops),
        "refusals": len(refusals),
        "by_rule": [{"code": c, "words": RULE_WORDS.get(c, c), "count": n} for c, n in by_rule.most_common()],
        "crossings": [{"stopped": s, "stopped_name": names.get(s, s), "blocked_by": b, "blocked_by_name": names.get(b, b),
                       "count": n} for s, row in sorted(crossings.items()) for b, n in row.most_common()],
        "waiting": waiting,
        "heads": head_rows,
        "recent": [{"at": r.get("at"), "agent": r["agent"], "agent_name": names.get(r["agent"], r["agent"]),
                    "team": r.get("team"), "code": r.get("code"), "words": RULE_WORDS.get(r.get("code") or "", r.get("code")),
                    "message": r.get("message"), "tool": r.get("tool"), "subject_ids": r.get("subject_ids") or [],
                    "blocked_by_team": r.get("blocked_by_team"), "next_tool": r.get("next_tool"),
                    "request_id": r.get("request_id")} for r in reversed(refusals[-50:])],
        "names": names,
    }


__all__ = ["RULE_WORDS", "MEMORY_RULES", "record_refusal", "customer_data", "insights_data"]
