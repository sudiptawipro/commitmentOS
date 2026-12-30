"""The third moment: "sum it up".

When the auditor asks about a customer, the answer is too long for a chat: everything in force, who wrote each
thing, who approved it, what a head decided and what the memory stopped. The agent picks the report; this server
fills it from the graph, so the agent never writes a figure itself, and each line links to what was saved."""

from __future__ import annotations

from typing import Any

from prefab_ui.app import PrefabApp
from prefab_ui.components import Column, Div, Grid, Row, Text

from commitmentos.insights import MEMORY_RULES
from commitmentos.server import CommitmentServer

from commitmentos_accounts.sheet import KIND, fact, heading, item_link, plain, see, sheet


def report_facts(core: CommitmentServer, subject_id: str) -> dict[str, Any]:
    from commitmentos.insights import customer_data
    from commitmentos.rules import get_or_404

    with core.store.transaction() as tx:
        get_or_404(tx, subject_id, "customer, order, invoice or ticket")
        view = customer_data(tx, subject_id, core.affects)
        invoices = [n for n in (tx.get(r["id"]) for r in view["records"]) if n and n["label"] == "Invoice"]
    names = view["names"]
    order = list(KIND)
    return {
        "customer": view["subject"].get("name") or subject_id,
        "kept_off": sum(kept_off(inv) for inv in invoices),
        "items": [{"id": c["id"], "kind": KIND.get(c["kind"], c["kind"]), "what": c["what"], "value": c.get("value"),
                   "by": names.get(c.get("made_by") or "", "An agent"), "why": c.get("reason"),
                   "agreed_by": names.get(c.get("agreed_by") or ""), "pending": c.get("status") == "pending"}
                  for c in sorted(view["live"], key=lambda c: order.index(c["kind"]) if c["kind"] in order else 9)],
        "stopped": [{"who": names.get(r["agent"], r["agent"]), "why": r.get("message") or "", "item": r.get("blocked_by_item")}
                    for r in view["refusals"] if r.get("code") in MEMORY_RULES],
        "decided": [{"head": a["approver_name"], "status": a["status"], "id": a["target"]["id"], "what": a["target"]["what"],
                     "hold": a["action"] == "account_hold", "note": a.get("head_note")}
                    for a in reversed(view["approvals"]) if a["status"] in ("approved", "declined")],
    }


def kept_off(invoice: dict[str, Any]) -> int:
    """Rupees left off an invoice that was sent. The server lets a line be left out only when a promise in the
    shared memory made it free, so this is money the customer would have been charged against a promise."""
    if invoice.get("status") != "sent" or not invoice.get("sent_lines"):
        return 0
    sent = {line.get("item") for line in invoice["sent_lines"]}
    return sum(int(line.get("amount") or 0) for line in invoice.get("lines") or [] if line.get("item") not in sent)


def closing_line(f: dict[str, Any]) -> str:
    """What the shared memory was worth, from what it holds. Money is named only where kept_off can show it."""
    stopped = f"{_count(len(f['stopped']), 'wrong step', 'wrong steps')} stopped" if f["stopped"] else ""
    kept = f"₹{f['kept_off']:,} promised free, and kept off the invoice" if f["kept_off"] else ""
    return ". ".join(x for x in (stopped, kept) if x)


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def build_report_app(f: dict[str, Any], base: str = "") -> PrefabApp:
    waiting = sum(1 for i in f["items"] if i["pending"])
    with sheet(f"Report on {f['customer']}") as app:
        with Column(gap=6):
            heading(f"Report on {f['customer']}", "What we agreed, who wrote it, and what was stopped")
            if closing_line(f):
                Text(closing_line(f), css_class="ans-sum")
            with Grid(columns=3, gap=3):
                fact("Shared memory", _count(len(f["items"]), "item saved", "items saved"), f"{waiting} waiting on a head" if waiting else "All in force", not waiting)
                fact("Heads", _count(len(f["decided"]), "decision", "decisions"), "Each with the head's own sign-in")
                fact("The server", f"Stopped agents {_count(len(f['stopped']), 'time', 'times')}", "Before anything went wrong" if f["stopped"] else "Nothing to stop")
            with Column(gap=0):
                Text("What is saved, and who wrote it", css_class="ans-t ans-h pb-3")
                for i in f["items"]:
                    how = "waiting on a head" if i["pending"] else f"approved by the {i['agreed_by']}" if i["agreed_by"] else ""
                    worth = f"₹{i['value']:,}" if i["value"] else ""
                    with Row(css_class="ans-ln", gap=4):
                        Text(i["kind"], css_class="ans-tm")
                        with Div(css_class="flex-1"):
                            Text(plain(i["what"]), css_class="font-semibold block")
                            Text(plain(", ".join(x for x in (i["by"], how, worth) if x) + (f". Why: {i['why']}" if i["why"] else "")), css_class="ans-b block")
                        see(item_link(i["id"], base), "Saved item")
                if not f["items"]:
                    Text("Nothing is saved yet.", css_class="ans-b")
            if f["decided"]:
                with Column(gap=0):
                    Text("What the heads decided", css_class="ans-t ans-h pb-3")
                    for d in f["decided"]:
                        said = (f"The {d['head']} {d['status']} " + ("a hold that goes against: " if d["hold"] else "") + d["what"]
                                + (f". Note: {d['note']}" if d["note"] else ""))
                        with Row(css_class="ans-ln", gap=4):
                            Text(d["status"].capitalize(), css_class="ans-tm")
                            Text(plain(said), css_class="ans-b flex-1")
                            see(item_link(d["id"], base), "Saved item")
            if f["stopped"]:
                with Column(gap=0):
                    Text("What was stopped, and why", css_class="ans-t ans-h pb-3")
                    for s in f["stopped"]:
                        with Row(css_class="ans-ln", gap=4):
                            Text(plain(s["who"]), css_class="ans-tm")
                            Text(plain(s["why"]), css_class="ans-b flex-1")
                            if s["item"]:
                                see(item_link(s["item"], base), "Saved item")
    return app
