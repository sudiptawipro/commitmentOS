"""The screens: one customer's shared memory, and its Approvals.

show_memory returns this Prefab app; the same app is served as a browser page
at /screens/customer/<id>, because the agent console is not an MCP Apps host.
Approve and Decline buttons post to the approvals route with the head's
cookie, never through an MCP tool.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from prefab_ui.actions import OpenLink, ShowToast
from prefab_ui.actions.fetch import Fetch
from prefab_ui.app import PrefabApp
from prefab_ui.components import (
    Badge,
    Card,
    CardContent,
    CardDescription,
    CardFooter,
    CardHeader,
    CardTitle,
    Column,
    DataTable,
    DataTableColumn,
    Grid,
    Heading,
    Link,
    Mermaid,
    Metric,
    Muted,
    Row,
    Button,
    Tab,
    Tabs,
    Text,
)

from commitmentos.commitments import check, public
from commitmentos.org import Approver
from commitmentos.store.base import GraphTx, Node

ALL_STATUSES = ("pending", "in_force", "kept", "closed", "declined")
KIND_TITLES = {
    "promise": "Promise",
    "handling": "Being handled",
    "decision": "Decision",
    "learned": "Learned",
    "plan": "Plan",
    "note": "Note",
}
STATUS_WORDS = {
    "pending": "Waiting for approval",
    "in_force": "In force",
    "kept": "Kept",
    "closed": "Closed",
    "declined": "Declined",
    "approved": "Approved",
    "expired": "Expired",
}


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


def _when(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return dt.strftime("%d %b, %H:%M UTC")


def _name(node: Node | None) -> str:
    if not node:
        return ""
    return str(node.get("name") or node.get("what") or node["id"])


def _mid(node_id: str) -> str:
    return "n_" + "".join(ch if ch.isalnum() else "_" for ch in node_id)


def _mtext(text: Any, limit: int = 48) -> str:
    """Text safe inside a quoted Mermaid label."""
    t = " ".join(str(text or "").split())
    if len(t) > limit:
        t = t[: limit - 1].rstrip() + "…"
    for a, b in (("&", "and"), ('"', "'"), ("<", "‹"), (">", "›"), ("[", "("), ("]", ")"), ("{", "("), ("}", ")"), ("|", "/"), ("#", "no. ")):
        t = t.replace(a, b)
    return t


def link_chart(tx: GraphTx, subject_id: str, live: list[dict[str, Any]], approvals: list[dict[str, Any]]) -> str:
    """A Mermaid picture of one customer's memory: its records, and every live
    commitment linked to them, with who made it and which team owns it."""
    reach = _reach(tx, subject_id)
    lines = ["graph LR"]
    records = sorted((tx.get(i) for i in reach), key=lambda n: (n["label"] != "Customer", n["label"], n["id"]))
    for n in records:
        if n is None:
            continue
        kind = n["label"].lower()
        value = f" · ₹{n['value']:,}" if n.get("value") else ""
        lines.append(f'  {_mid(n["id"])}["{_mtext(_name(n))}<br/><small>{kind}{value}</small>"]:::record')
    for n in records:
        if n is None:
            continue
        for target in tx.out(n["id"], "FOR"):
            if target["id"] in reach:
                lines.append(f"  {_mid(n['id'])} --- {_mid(target['id'])}")
    for c in live:
        status = STATUS_WORDS.get(c["status"], c["status"]).lower()
        owner = c.get("owner") or "?"
        agreed = f" · agreed by {c['agreed_by']}" if c.get("agreed_by") else ""
        label = f"{KIND_TITLES.get(c['kind'], c['kind'])}: {_mtext(c['what'], 44)}<br/><small>{owner} · {status}{agreed}</small>"
        lines.append(f'  {_mid(c["id"])}(["{label}"]):::{c["kind"]}')
        for about in (tx.get(c["id"]) or {}).get("about_ids", []):
            if about in reach:
                lines.append(f"  {_mid(c['id'])} -.-> {_mid(about)}")
            elif tx.get(about) and tx.get(about)["label"] == "Commitment":
                lines.append(f"  {_mid(c['id'])} -.-> {_mid(about)}")
        if c.get("on"):
            lines.append(f"  {_mid(c['id'])} -. note on .-> {_mid(c['on'])}")
    live_ids = {c["id"] for c in live}
    for a in approvals:
        if a["status"] != "pending" or a["target"]["id"] not in live_ids:
            continue
        lines.append(f'  {_mid(a["id"])}{{{{"Waiting on {_mtext(a["approver_name"], 24)}<br/><small>{_mtext(a["action"].replace("_", " "), 24)}</small>"}}}}:::approval')
        lines.append(f"  {_mid(a['id'])} ==> {_mid(a['target']['id'])}")
    lines += [
        "  classDef record fill:#f5f4ee,stroke:#b8b5a8,color:#1f1e1d",
        "  classDef promise fill:#fbe9e1,stroke:#d97757,color:#1f1e1d",
        "  classDef handling fill:#e8eef6,stroke:#5b7fa8,color:#1f1e1d",
        "  classDef decision fill:#eee8f5,stroke:#8a6fb0,color:#1f1e1d",
        "  classDef learned fill:#e5f0e3,stroke:#5c8a55,color:#1f1e1d",
        "  classDef plan fill:#fbf1d9,stroke:#c09a3a,color:#1f1e1d",
        "  classDef note fill:#ffffff,stroke:#b8b5a8,color:#1f1e1d,stroke-dasharray:3 3",
        "  classDef approval fill:#ffffff,stroke:#b5453a,color:#b5453a",
    ]
    return "\n".join(lines)


def memory_view(tx: GraphTx, subject_id: str) -> dict[str, Any]:
    """Everything the screen shows, read from the graph in one transaction."""
    subject = tx.get(subject_id)
    if subject is None:
        raise KeyError(subject_id)
    reach = _reach(tx, subject_id)
    live = check(tx, subject_id)
    everything = [public(r["commitment"], r) for r in tx.linked_commitments(subject_id, ALL_STATUSES)]
    by_id = {c["id"]: c for c in everything}
    approvals: list[dict[str, Any]] = []
    for c in everything:
        for appr in tx.into(c["id"], "TARGETS"):
            assigned = tx.out(appr["id"], "ASSIGNED_TO")
            at_stake = []
            target_node = tx.get(c["id"]) or {}
            for sid in target_node.get("about_ids", []):
                s = tx.get(sid)
                if s:
                    at_stake.append({"id": s["id"], "type": s["label"], "what": _name(s), "value": s.get("value")})
            approvals.append(
                {
                    "id": appr["id"],
                    "status": appr["status"],
                    "action": appr["action"],
                    "reason": appr.get("reason"),
                    "requested_by": appr.get("requested_by"),
                    "approver": assigned[0]["id"] if assigned else None,
                    "approver_name": assigned[0].get("name") if assigned else None,
                    "created_at": appr.get("created_at"),
                    "decided_at": appr.get("decided_at"),
                    "outcome_note": appr.get("outcome_note"),
                    "params": appr.get("params") or {},
                    "target": c,
                    "at_stake": at_stake,
                }
            )
    approvals.sort(key=lambda a: a["created_at"] or "", reverse=True)
    events = []
    for e in tx.find("Event"):
        if set(e.get("subject_ids") or []) & reach or e.get("target") in by_id or e.get("target") in reach:
            events.append(e)
    events.sort(key=lambda e: (e.get("at") or "", e["id"]), reverse=True)
    chart = link_chart(tx, subject_id, live, approvals)
    return {"subject": subject, "live": live, "approvals": approvals, "events": events, "chart": chart}


def _rows(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "Kind": KIND_TITLES.get(i["kind"], i["kind"]),
            "What": i["what"],
            "Made by": i.get("made_by") or "",
            "Owner team": i.get("owner") or "",
            "Agreed by": i.get("agreed_by") or "",
            "Status": STATUS_WORDS.get(i["status"], i["status"]),
            "Reason": i.get("reason") or "",
            "Applies when": i.get("applies_when") or "",
            "Heard from": i.get("heard_from") or "",
            "Happens when": i.get("happens_when") or "",
            "Ends when": i.get("ends_when") or "",
            "Since": _when(i.get("since") or i.get("created_at")),
            "Value": f"₹{i['value']:,}" if i.get("value") else "",
            "Id": i["id"],
        }
        for i in items
    ]


def _table(rows: list[dict[str, Any]], cols: list[str], empty: str) -> None:
    if not rows:
        Muted(empty)
        return
    DataTable(columns=[DataTableColumn(key=c, header=c) for c in cols], rows=rows)


def build_memory_app(view: dict[str, Any], page_url: str, approver: Approver | None = None) -> PrefabApp:
    subject = view["subject"]
    live = view["live"]
    groups: dict[str, list[dict[str, Any]]] = {k: [] for k in KIND_TITLES}
    for item in live:
        groups[item["kind"]].append(item)
    pending = [a for a in view["approvals"] if a["status"] == "pending"]
    title = _name(subject)

    with PrefabApp(title=f"{title}: shared memory", css_class="p-6 max-w-6xl mx-auto") as app:
        with Column(gap=4):
            with Row(gap=2, justify="between", align="center"):
                Heading(f"{title}: shared memory", level=2)
                if approver:
                    Badge(f"Signed in as {approver.name}", variant="secondary")
                else:
                    Link("Sign in to approve", href=f"/approvals/sign-in?next={page_url}")
            Muted(
                "What every agent at the company can see before it acts. "
                f"Read from the graph at {datetime.now().strftime('%H:%M:%S')}; reload the page to refresh."
            )
            with Tabs(value="overview"):
                with Tab("Overview", value="overview"):
                    with Column(gap=4):
                        with Grid(columns=6, gap=3):
                            for label, n in [
                                ("Promises", len(groups["promise"])),
                                ("Being handled", len(groups["handling"])),
                                ("Decisions", len(groups["decision"])),
                                ("Learned", len(groups["learned"])),
                                ("Plans", len(groups["plan"])),
                                ("Waiting approvals", len(pending)),
                            ]:
                                with Card(css_class="p-4"):
                                    Metric(label=label, value=str(n))
                        Text(f"{len(live)} live items", css_class="font-medium")
                        _table(_rows(live), ["Kind", "What", "Made by", "Owner team", "Agreed by", "Status"],
                               "Nothing is written down for this customer yet.")
                with Tab("Promises", value="promises"):
                    _table(_rows(groups["promise"]), ["What", "Value", "Ends when", "Made by", "Agreed by", "Status"],
                           "No promises.")
                with Tab("Being handled", value="handling"):
                    _table(_rows(groups["handling"]) + _rows(groups["note"]),
                           ["Kind", "What", "Made by", "Owner team", "Since"], "Nobody is on anything right now.")
                with Tab("Decisions", value="decisions"):
                    _table(_rows(groups["decision"]), ["What", "Reason", "Value", "Made by", "Agreed by", "Status"],
                           "No decisions.")
                with Tab("Learned", value="learned"):
                    _table(_rows(groups["learned"]), ["What", "Applies when", "Made by", "Since"],
                           "Nothing learned yet.")
                with Tab("Plans", value="plans"):
                    _table(_rows(groups["plan"]), ["What", "Happens when", "Made by", "Owner team", "Status"],
                           "No plans.")
                with Tab("Links", value="links"):
                    with Column(gap=2):
                        Muted(
                            "How the shared memory hangs together: the customer's records, and every live "
                            "commitment linked to them, with the team that owns it. Dotted lines mean 'about'."
                        )
                        Mermaid(view["chart"])
                with Tab("History", value="history"):
                    _table(
                        [
                            {"When": _when(e.get("at")), "Who": e.get("actor", ""), "What happened": e.get("summary", ""),
                             "Action": e.get("action", "")}
                            for e in view["events"]
                        ],
                        ["When", "Who", "What happened", "Action"],
                        "No history yet.",
                    )
                with Tab(f"Approvals ({len(pending)})", value="approvals"):
                    _approvals(view["approvals"], page_url, approver)
    return app


def _approvals(approvals: list[dict[str, Any]], page_url: str, approver: Approver | None) -> None:
    if not approvals:
        Muted("No approval requests.")
        return
    with Column(gap=3):
        for a in approvals:
            target = a["target"]
            with Card():
                with CardHeader():
                    with Row(gap=2, justify="between", align="center"):
                        CardTitle(f"{a['requested_by']} asks: {a['action'].replace('_', ' ')}")
                        Badge(STATUS_WORDS.get(a["status"], a["status"]),
                              variant="default" if a["status"] == "pending" else "secondary")
                    CardDescription(f"For the {a['approver_name']}. Asked {_when(a['created_at'])}.")
                with CardContent():
                    with Column(gap=1):
                        Text(f"Why: {a['reason']}")
                        Text(f"It crosses this {target['kind']} of {target.get('owner')}: {target['what']}")
                        for s in a["at_stake"]:
                            value = f" (₹{s['value']:,})" if s.get("value") else ""
                            Text(f"At stake: {s['type'].lower()} {s['what']}{value}")
                        if a.get("outcome_note") and a["status"] != "pending":
                            Muted(f"Outcome: {a['outcome_note']}")
                if a["status"] == "pending":
                    with CardFooter():
                        if approver and approver.person_id == a["approver"]:
                            with Row(gap=2):
                                for decision, label, variant in (("approve", "Approve", "default"), ("decline", "Decline", "outline")):
                                    Button(
                                        label,
                                        variant=variant,
                                        on_click=Fetch(
                                            f"/approvals/{a['id']}/decide",
                                            method="POST",
                                            headers={"Content-Type": "application/json"},
                                            body={"decision": decision},
                                            on_success=[ShowToast(f"{label}d", variant="success"), OpenLink(page_url)],
                                            on_error=ShowToast("{{ $error }}", variant="error"),
                                        ),
                                    )
                        else:
                            Muted(f"Only the {a['approver_name']} can decide this. Sign in to approve.")
