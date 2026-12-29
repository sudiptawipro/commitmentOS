"""The screens: one customer's shared memory, and its Approvals.

show_memory returns this Prefab app; the same app is served as a browser page
at /screens/customer/<id>, because the agent console is not an MCP Apps host.
Approve and Decline buttons post to the approvals route with the head's
cookie, never through an MCP tool.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from prefab_ui.actions import CallTool, OpenLink, ShowToast
from prefab_ui.actions.fetch import Fetch
from prefab_ui.app import PrefabApp
from prefab_ui.themes.base import Theme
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
    Div,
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


def _touched(tx: GraphTx, subject_id: str, live: list[dict[str, Any]]) -> set[str]:
    """The company records worth drawing: the subject, every record a live item is about,
    and the records above those (an invoice's order, an order's customer). Records that
    nothing in the shared memory touches stay out, so the picture shows what agents wrote."""
    reach = _reach(tx, subject_id)
    keep = {subject_id}
    for item in live:
        for about in (tx.get(item["id"]) or {}).get("about_ids", item.get("about") or []):
            if about not in reach:
                continue
            frontier = [about]
            while frontier:
                node_id = frontier.pop()
                if node_id in keep:
                    continue
                keep.add(node_id)
                frontier += [n["id"] for n in tx.out(node_id, "FOR") if n["id"] in reach]
    return keep


def link_chart(tx: GraphTx, subject_id: str, live: list[dict[str, Any]], approvals: list[dict[str, Any]]) -> str:
    """A Mermaid picture of one customer's memory: its records, and every live
    commitment linked to them, with who made it and which team owns it."""
    reach = _touched(tx, subject_id, live)
    lines = ["graph LR"]
    records = sorted((tx.get(i) for i in reach), key=lambda n: (n["label"] != "Customer", n["label"], n["id"]))
    for n in records:
        if n is None:
            continue
        kind = n["label"].lower()
        value = f" · ₹{n['value']:,}" if n.get("value") else ""
        lines.append(f'  {_mid(n["id"])}["{_mtext(_name(n))}<br/><small>{kind}{value} · from Ovenly\'s systems</small>"]:::record')
    for n in records:
        if n is None:
            continue
        for target in tx.out(n["id"], "FOR"):
            if target["id"] in reach:
                lines.append(f"  {_mid(n['id'])} --- {_mid(target['id'])}")
    for c in live:
        status = STATUS_WORDS.get(c["status"], c["status"]).lower()
        owner = TEAM_WORDS.get(c.get("owner") or "", c.get("owner") or "?")
        head = (tx.get(c["agreed_by"]) or {}).get("name", c["agreed_by"]) if c.get("agreed_by") else ""
        agreed = f" · agreed by {_mtext(head, 30)}" if head else ""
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
        # No braces: the Prefab renderer reads {{ ... }} in any text as a template and drops it.
        lines.append(f'  {_mid(a["id"])}[["Waiting on {_mtext(a["approver_name"], 24)}<br/><small>{_mtext(a["action"].replace("_", " "), 24)}</small>"]]:::approval')
        lines.append(f"  {_mid(a['id'])} ==> {_mid(a['target']['id'])}")
    lines += [
        "  classDef record fill:#f5f4ee,stroke:#d6d3c8,color:#6b6a65,stroke-dasharray:4 3",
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
                    "head_note": appr.get("head_note"),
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


FONTS = "https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,400;8..60,500;8..60,600&family=Figtree:wght@400;500;600&display=swap"

# Claude's look: ivory ground, slate ink, clay accent, a serif for headings.
_LIGHT = (
    "--background:#FAF9F5;--foreground:#141413;--card:#FFFFFF;--card-foreground:#141413;"
    "--popover:#FFFFFF;--popover-foreground:#141413;--primary:#D97757;--primary-foreground:#FFFFFF;"
    "--secondary:#F0EEE6;--secondary-foreground:#141413;--muted:#F0EEE6;--muted-foreground:#6B6A65;"
    "--accent:#F0EEE6;--accent-foreground:#141413;--border:#E8E6DC;--input:#E8E6DC;--ring:#D97757;--radius:0.85rem;"
    "--cos-soft:#F0EEE6;--cos-line:#F2F0E8;--cos-ink2:#3D3D3A;--cos-muted:#6B6A65;--cos-clay:#D97757;--cos-clay-ink:#B85C3F;"
    "--k-promise:#FBE9E1;--k-handling:#E8EEF6;--k-decision:#EEE8F5;--k-learned:#E5F0E3;--k-plan:#FBF1D9;--k-note:#F5F4EE;"
    "--k-refusal:#FBEFED;--ok-bg:#E5F0E3;--no-bg:#FBEFED;"
)
_DARK = (
    "--background:#1F1E1D;--foreground:#F0EEE6;--card:#262624;--card-foreground:#F0EEE6;"
    "--popover:#262624;--popover-foreground:#F0EEE6;--primary:#D97757;--primary-foreground:#FFFFFF;"
    "--secondary:#30302E;--secondary-foreground:#F0EEE6;--muted:#30302E;--muted-foreground:#B0AEA5;"
    "--accent:#30302E;--accent-foreground:#F0EEE6;--border:#3A3936;--input:#3A3936;--ring:#D97757;"
    "--cos-soft:#30302E;--cos-line:#33322F;--cos-ink2:#D6D4CB;--cos-muted:#B0AEA5;--cos-clay:#E08A6D;--cos-clay-ink:#F0A586;"
    "--k-promise:#4A2F25;--k-handling:#283545;--k-decision:#382F47;--k-learned:#2B3D2C;--k-plan:#453A1F;--k-note:#30302E;"
    "--k-refusal:#4A2A27;--ok-bg:#2B3D2C;--no-bg:#4A2A27;"
)
_CSS = """
body{font-family:Figtree,system-ui,sans-serif}
.cos-kicker{font-size:13px;color:var(--cos-muted)}
.cos-title{font-family:'Source Serif 4',Georgia,serif;font-weight:500;font-size:40px;line-height:1.05;letter-spacing:-.015em;margin:2px 0 4px}
.cos-lead{color:var(--cos-ink2);font-size:15px}
.cos-h2{font-family:'Source Serif 4',Georgia,serif;font-weight:500;font-size:22px;margin:0}
.cos-sub{color:var(--cos-muted);font-size:14px}
.cos-card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:16px 18px}
.cos-stat-n{font-family:'Source Serif 4',Georgia,serif;font-size:30px;line-height:1.05}
.cos-stat-n.clay{color:var(--cos-clay-ink)}
.cos-team{font-weight:600;font-size:16px}
.cos-item{border-radius:12px;padding:10px 12px}
.cos-item b{font-weight:600}
.cos-k-promise{background:var(--k-promise)}.cos-k-handling{background:var(--k-handling)}.cos-k-decision{background:var(--k-decision)}
.cos-k-learned{background:var(--k-learned)}.cos-k-plan{background:var(--k-plan)}.cos-k-note{background:var(--k-note)}.cos-k-refusal{background:var(--k-refusal)}
.cos-small{font-size:13px;color:var(--cos-ink2)}
.cos-row{border-bottom:1px solid var(--cos-line);padding:9px 0}
.cos-when{font-size:13px;color:var(--cos-muted);min-width:96px}
.cos-approval{border:2px solid var(--cos-clay)}
.cos-yes{background:var(--ok-bg);border-radius:12px;padding:10px 12px;font-size:14px}
.cos-no{background:var(--no-bg);border-radius:12px;padding:10px 12px;font-size:14px}
.cos-rec{border:1px dashed var(--border);border-radius:14px;padding:10px 12px;background:var(--k-note)}
.cos-quiet{color:var(--cos-muted);font-size:12px}
.cos-lane{border-radius:16px;padding:12px;min-height:160px}
.cos-lane-empty{opacity:.6}
.cos-lane-n{font-family:'Source Serif 4',Georgia,serif;font-size:24px}
.cos-lane-card{background:var(--card);border-radius:12px;padding:9px 11px}
.cos-state{font-weight:600}
.cos-chip{border-radius:10px;padding:5px 10px;font-size:13px}
.cos-org{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:10px 14px}
.cos-org-name{font-family:'Source Serif 4',Georgia,serif;font-size:20px;font-weight:600;line-height:1.2}
.cos-logo{display:inline-flex;align-items:center;justify-content:center;width:38px;height:38px;border-radius:10px;color:#FAF9F5;font-weight:700;font-size:18px}
.cos-logo-seller{background:#D97757}
.cos-logo-customer{background:#3F6FA8;border-radius:50%}
"""

TEAM_WORDS = {"finance": "Finance", "sales": "Sales", "support": "Customer care",
              "installation": "Installation", "audit": "Audit"}

# What each approval sets off, in plain words.
_OUTCOMES = {
    "agree": ("It is in force as written.", "It is withdrawn; its team tells the customer."),
    "commitment_update": ("The change is made.", "It stays as it is."),
    "commitment_close": ("It is closed.", "It stays in force."),
    "account_hold": ("The account goes on hold.", "No hold; the plan it crosses stands."),
}


def memory_theme() -> Theme:
    return Theme(light_css=_LIGHT, dark_css=_DARK, css=_CSS, font="Figtree")


def _ago(minutes: int | None) -> str:
    if minutes is None:
        return ""
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min"
    hours = minutes // 60
    return f"{hours} h" if hours < 24 else f"{hours // 24} d"


def build_memory_app(data: dict[str, Any], page_url: str, approver: Approver | None = None,
                     in_host: bool = False) -> PrefabApp:
    """The shared memory of one customer, in the console's look: the seller and the customer side
    by side, then three tabs (Columns, Approvals, Map). Read only, but for a head's approve buttons.

    in_host is True when an MCP app (such as Claude Desktop) shows the screen from show_memory:
    then Refresh calls the server's memory_check tool through MCP. In a browser tab it reloads."""
    subject = data["subject"]
    live = data["live"]
    names = data.get("names", {})
    pending = [a for a in data["approvals"] if a["status"] == "pending"]
    title = _name(subject)
    about = subject.get("about") or ""

    with PrefabApp(title=f"{title}: shared memory", css_class="p-5 max-w-6xl mx-auto", theme=memory_theme(),
                   stylesheets=[FONTS]) as app:
        with Column(gap=4):
            with Row(gap=3, align="center", css_class="flex-wrap"):
                with Div(css_class="cos-org"):
                    with Row(gap=3, align="center"):
                        Text("O", css_class="cos-logo cos-logo-seller")
                        with Column(gap=0):
                            Text("Seller", css_class="cos-kicker")
                            Text("Ovenly", css_class="cos-org-name")
                            Text("Commercial ovens · Karnataka", css_class="cos-small")
                Text("shared memory about →", css_class="cos-quiet")
                with Div(css_class="cos-org"):
                    with Row(gap=3, align="center"):
                        Text(title[:1].upper(), css_class="cos-logo cos-logo-customer")
                        with Column(gap=0):
                            Text("Customer", css_class="cos-kicker")
                            Text(title, css_class="cos-org-name")
                            if about:
                                Text(about, css_class="cos-small")
                with Row(gap=2, align="center", css_class="ml-auto"):
                    if in_host:
                        Button("Refresh", variant="outline", on_click=CallTool(
                            "memory_check", arguments={"subject_id": subject["id"]},
                            on_success=ShowToast("Checked the shared memory again", variant="success"),
                            on_error=ShowToast("{{ $error }}", variant="error"),
                        ))
                    else:
                        Button("Refresh", variant="outline", on_click=OpenLink(page_url))
                    if approver:
                        Badge(f"Signed in as {approver.name}", variant="secondary")
                    else:
                        Link("Sign in to approve", href=f"/approvals/sign-in?next={page_url}")
            changed = _ago(_minutes_ago(data.get("last_change")))
            Muted(f"{len(live)} {'item' if len(live) == 1 else 'items'} in force · {len(pending)} waiting on a head"
                  + (f" · last change {changed}{'' if changed == 'just now' else ' ago'}" if changed else ""))
            with Tabs(value="kinds"):
                with Tab("Columns", value="kinds"):
                    _by_kind(data)
                with Tab(f"Approvals ({len(pending)})", value="approvals"):
                    _approvals(data["approvals"], page_url, approver, names)
                with Tab("Map", value="links"):
                    with Column(gap=2):
                        Muted("Each item, the records it's about, the team that owns it, and any approval it waits on. "
                              "Ovenly's own records are dashed.")
                        Mermaid(data["chart"])
            Muted(f"Drawn by the MCP server's show_memory tool at {datetime.now().strftime('%H:%M:%S')}.")
    return app


def _minutes_ago(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        then = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return max(0, int((datetime.now(then.tzinfo) - then).total_seconds() // 60))
    except ValueError:
        return None


LANES = [
    ("promise", "Promises", "What Ovenly has promised"),
    ("handling", "Who's handling what", "So nobody starts the same work twice"),
    ("decision", "Decisions and why", "The reason travels with the decision"),
    ("learned", "What we've learned", "What the customer told us, and who said it"),
    ("plan", "Plans", "What a team means to do"),
]


def _by_kind(data: dict[str, Any]) -> None:
    """Every live item, grouped by kind. Each kind always has its lane, so a lane with
    nothing in it says so and fills up as the agents work."""
    names = data.get("names") or {}
    live = data["live"]
    lanes = LANES + ([("note", "Notes between teams", "A word on another team's item")]
                     if any(c["kind"] == "note" for c in live) else [])
    with Grid(minColumnWidth="180px", gap=3):
        for kind, title, sub in lanes:
            items = [c for c in live if c["kind"] == kind]
            with Div(css_class=f"cos-lane cos-k-{kind}" + ("" if items else " cos-lane-empty")):
                with Column(gap=2):
                    with Row(gap=2, justify="between", align="baseline"):
                        Text(title, css_class="cos-team")
                        Text(str(len(items)), css_class="cos-lane-n")
                    Text(sub, css_class="cos-small")
                    if not items:
                        Text("Nothing yet", css_class="cos-small cos-quiet")
                    for c in items:
                        with Div(css_class="cos-lane-card"):
                            with Column(gap=1):
                                if c.get("status") == "pending":
                                    state = "Waiting on a head"
                                elif c.get("agreed_by"):
                                    state = f"In force · approved by the {names.get(c['agreed_by'], c['agreed_by'])}"
                                else:
                                    state = STATUS_WORDS.get(c.get("status") or "", c.get("status") or "")
                                Text(state, css_class="cos-small cos-state")
                                Text(c["what"], bold=True)
                                extra = c.get("reason") or c.get("heard_from") or c.get("happens_when")
                                if extra:
                                    label = ("Why: " if c.get("reason") else "Heard from: " if c.get("heard_from")
                                             else "When: ")
                                    Text(label + extra, css_class="cos-small")
                                Text(f"Written by {names.get(c.get('made_by') or '', c.get('made_by') or 'an agent')}",
                                     css_class="cos-small cos-quiet")


def _before_you_act(data: dict[str, Any]) -> None:
    with Column(gap=3):
        Muted("What each team's agent has to respect here, from what other teams wrote down.")
        with Grid(minColumnWidth="280px", gap=3):
            for team in data["before_you_act"]:
                with Div(css_class="cos-card"):
                    with Column(gap=2):
                        Text(team["name"], css_class="cos-team")
                        if not team["items"]:
                            Text("Nothing from other teams to respect.", css_class="cos-small")
                        for it in team["items"]:
                            with Div(css_class=f"cos-item cos-k-{it['kind']}"):
                                with Column(gap=1):
                                    Text(it["rule"], bold=True)
                                    if it.get("why"):
                                        Text(it["why"], css_class="cos-small")


def _timeline(data: dict[str, Any]) -> None:
    rows = data["timeline"]
    if not rows:
        Muted("No history yet.")
        return
    with Column(gap=0):
        for t in rows:
            with Row(gap=3, align="start", css_class="cos-row"):
                Text(_when(t.get("at")), css_class="cos-when")
                with Div(css_class="cos-item cos-k-refusal" if t["kind"] == "refusal" else ""):
                    Text(f"{t['who']} {t['what']}" if t["kind"] == "event" else f"{t['who']} {t['what']}")
                    if t.get("team"):
                        Text(TEAM_WORDS.get(t["team"], t["team"]), css_class="cos-small")


def _connects(data: dict[str, Any]) -> None:
    shown = set(data.get("touched") or [r["id"] for r in data["records"]])
    recs = [r for r in data["records"] if r["id"] in shown]
    left_out = len(data["records"]) - len(recs)
    names = data.get("names") or {}
    top = [r for r in recs if not (set(r["for"]) & shown)]
    with Column(gap=3):
        Muted("Grey boxes are Ovenly's own records, from its systems. Coloured items are what the agents "
              "wrote in the shared memory, on the record they're about.")
        for root in top:
            _record(root, 0, names)
            for child in [r for r in recs if root["id"] in r["for"]]:
                _record(child, 1, names)
                for grand in [r for r in recs if child["id"] in r["for"]]:
                    _record(grand, 2, names)
        if left_out:
            Muted(f"{left_out} more of Ovenly's records for this customer have nothing written on them yet.")


def _record(r: dict[str, Any], depth: int, names: dict[str, str] | None = None) -> None:
    names = names or {}
    label = r["type"]
    name = f"{label} {r['number']}" if r.get("number") else r["name"]
    bits = [b for b in (r["name"] if r.get("number") else None, r.get("status"),
                        f"₹{r['value']:,}" if r.get("value") else None) if b]
    with Div(css_class="cos-rec", style={"marginLeft": f"{depth * 28}px"}):
        with Row(gap=2, align="center", css_class="flex-wrap"):
            with Column(gap=0, css_class="min-w-48"):
                Text(name, bold=True)
                Text(" · ".join(str(b) for b in bits) or label.lower(), css_class="cos-small")
                Text("From Ovenly's systems", css_class="cos-small cos-quiet")
            for it in r["items"]:
                team = TEAM_WORDS.get(it.get("owner") or "", it.get("owner") or "")
                if it.get("status") == "pending":
                    state = "waiting on a head"
                elif it.get("agreed_by"):
                    state = f"in force, approved by the {names.get(it['agreed_by'], it['agreed_by'])}"
                else:
                    state = STATUS_WORDS.get(it.get("status") or "", it.get("status") or "").lower()
                Text(f"{KIND_TITLES.get(it['kind'], it['kind'])} · {team}: {it['what']} ({state})",
                     css_class=f"cos-chip cos-k-{it['kind']}")


def _approvals(approvals: list[dict[str, Any]], page_url: str, approver: Approver | None,
               names: dict[str, str] | None = None) -> None:
    names = names or {}
    if not approvals:
        Muted("No approval requests.")
        return
    with Grid(minColumnWidth="340px", gap=3):
        for a in approvals:
            target = a["target"]
            pending = a["status"] == "pending"
            asked_by = names.get(a.get("requested_by") or "", a.get("requested_by") or "an agent")
            with Div(css_class="cos-card cos-approval" if pending else "cos-card"):
                with Column(gap=2):
                    wait = f" · {_ago(a.get('waiting_minutes'))}" if pending and a.get("waiting_minutes") is not None else ""
                    Text(f"{STATUS_WORDS.get(a['status'], a['status'])} · {a['approver_name']}{wait}", css_class="cos-kicker")
                    Text(target["what"], css_class="cos-h2")
                    value = f" Worth ₹{target['value']:,}." if target.get("value") else ""
                    Text(f"Asked by {asked_by}. {a.get('reason') or ''}.{value}".replace("..", "."), css_class="cos-small")
                    for s_ in a.get("at_stake") or []:
                        v = f" (₹{s_['value']:,})" if s_.get("value") else ""
                        Text(f"Touches {s_['type'].lower()}: {s_['what']}{v}", css_class="cos-small")
                    yes, no = _OUTCOMES.get(a["action"], ("The change goes ahead.", "Nothing changes."))
                    if pending:
                        with Grid(columns=2, gap=2):
                            with Div(css_class="cos-yes"):
                                Text("If approved", bold=True)
                                Text(yes)
                            with Div(css_class="cos-no"):
                                Text("If declined", bold=True)
                                Text(no)
                    elif a.get("outcome_note"):
                        Muted(f"Outcome: {a['outcome_note']}")
                    if pending:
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
                            Muted(f"Only the {a['approver_name']} can decide this. Agents can't approve.")
