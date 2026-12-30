"""The first of three moments when words aren't enough: "show me the proof".

An agent replies in words. It sends a Prefab screen only when a person must check proof (this file), decide
(decision.py) or read many things at once (report.py). All three share one look (sheet.py).

When Sales asks show_memory about a customer it has just promised free installation, the pack answers with
this screen: what India Post said, what the install-area file said, what the promise in the shared
memory waits on, and what each team does next. For everyone else show_memory draws the whole memory,
as the core does. A small box checks another pincode; in a browser it asks this server's read-only
/answer/pincode route, inside an MCP app it calls pincode_lookup.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Annotated, Any

from fastmcp.tools.base import ToolResult
from mcp.types import TextContent
from prefab_ui.actions import CallTool, SetState
from prefab_ui.actions.fetch import Fetch
from prefab_ui.app import PrefabApp
from prefab_ui.components import Button, Column, Div, Grid, Input, Row, Text
from pydantic import Field

from commitmentos.errors import Refusal
from commitmentos.org import Caller
from commitmentos.server import CommitmentServer, current_caller

from commitmentos_accounts.decision import register_decision
from commitmentos_accounts.report import build_report_app, report_facts
from commitmentos_accounts.sheet import fact, heading, item_link, page, register_items, sheet

if TYPE_CHECKING:
    from commitmentos_accounts.tools import AccountsPack

def _promise(view: dict[str, Any]) -> dict[str, Any] | None:
    """The newest live promise of free installation in this customer's memory, if there is one."""
    found = [c for c in view["live"] if c["kind"] == "promise" and (c.get("terms") or {}).get("waives") == "installation"
             and (c.get("terms") or {}).get("pincode")]
    return max(found, key=lambda c: c.get("created_at") or "") if found else None


def _place(offices: list[str], district: str, said: str = "") -> str:
    """The locality to name for a pincode, which can cover several (560034 is Agara and Koramangala).

    The one the promise itself names, or else the one most of the post offices share. When neither
    settles it, the district: a wider name is better than the wrong neighbourhood."""
    named = [o for o in offices if o and o.lower() in said.lower()]
    if named:
        return max(named, key=len)
    if len(offices) == 1:
        return offices[0]
    shared = {o: sum(other.startswith(o) for other in offices) for o in offices if o}
    best = max(shared.values(), default=0)
    top = [o for o, n in shared.items() if n == best]
    return top[0] if best > 1 and len(top) == 1 else district


def pincode_words(pack: AccountsPack, pincode: str) -> dict[str, Any]:
    """One plain sentence on whether Ovenly installs at a pincode. Never raises."""
    try:
        found = pack.pincode.lookup(pincode)
    except Refusal as refusal:
        return {"ok": False, "message": refusal.message}
    installs = pack.areas.find(found.district) is not None
    tail = "is on our list. We install there." if installs else "isn't on our list. Don't offer free installation there."
    return {"ok": True, "installs": installs, "message": f"{found.district}, {found.state} {tail}"}


def answer_facts(core: CommitmentServer, pack: AccountsPack, subject_id: str) -> dict[str, Any] | None:
    """Everything the screen says, read now from the three places it comes from. None without a promise."""
    _, view = core.memory_app(subject_id)
    promise = _promise(view)
    if promise is None:
        return None
    pincode = str(promise["terms"]["pincode"])
    try:
        found = pack.pincode.lookup(pincode)
    except Refusal:
        return None  # no proof to show: the plain memory screen is the honest answer
    area = pack.areas.find(found.district)
    names = view["names"]
    asked = next((a for a in view["approvals"] if a["status"] == "pending" and (a.get("target") or {}).get("id") == promise["id"]), None)
    about = set(promise.get("about") or [])
    with core.store.transaction() as tx:
        invoices = [n for i in about for n in tx.into(i, "FOR") if n["label"] == "Invoice"]
        invoices += [n for i in about if (n := tx.get(i)) and n["label"] == "Invoice"]
    unsent = [n.get("number") for n in invoices if n.get("status") != "sent"
              and any(line.get("item") == "installation" for line in n.get("lines") or [])]
    return {
        "promise_id": promise["id"],
        "customer": view["subject"].get("name") or subject_id,
        "pincode": pincode,
        "place": _place(found.post_offices, found.district, promise["what"]),
        "district": found.district,
        "source": "India Post, looked up online" if found.source == "india_post" else "Pincode table, offline copy",
        "installs": area is not None,
        "waiting_on": asked.get("approver_name") if asked else None,
        "agreed_by": names.get(promise.get("agreed_by") or "", None),
        "value": promise.get("value"),
        "invoice": unsent[0] if unsent else None,
    }


def _headline(f: dict[str, Any]) -> str:
    if not f["installs"]:
        return f"We no longer install in {f['place']}. Check with Installation before you promise it."
    if f["waiting_on"]:
        return f"Yes, we install in {f['place']}. The promise needs the {f['waiting_on']}'s OK."
    return f"Yes, we install in {f['place']}, and the promise is in force."


def _next(f: dict[str, Any]) -> list[tuple[str, str]]:
    worth = f" It is worth ₹{f['value']:,}." if f["value"] else ""
    sales = (f"Tell {f['customer']} only after the {f['waiting_on']} agrees." if f["waiting_on"]
             else f"You can tell {f['customer']}.")
    rows = [("Sales", sales + worth)]
    rows.append(("Finance", f"Leave installation off invoice {f['invoice']}." if f["invoice"]
                 else "Don't bill installation on this order."))
    rows.append(("Installation", f"Plan the {f['place']} kitchen at no charge."))
    return rows


def build_answer_app(f: dict[str, Any], base: str = "", in_host: bool = False) -> PrefabApp:
    item = item_link(f["promise_id"], base)
    failed = SetState("said", "The lookup didn't answer. Try again in a moment.")
    if in_host:
        check: Any = CallTool("pincode_lookup", arguments={"pincode": "{{ pincode }}"}, on_error=failed, on_success=SetState(
            "said", "{{ $result.district }}: {{ $result.installs ? 'we install there.' : 'not on our list, so no free installation.' }}"))
    else:
        check = Fetch.get("/answer/pincode", params={"pincode": "{{ pincode }}"}, on_error=failed,
                          on_success=SetState("said", "{{ $result.message }}"))
    with sheet("Can we promise it?", state={"pincode": "600001", "said": ""}) as app:
        with Column(gap=5):
            heading(f"Free installation for {f['customer']}", _headline(f))
            with Grid(columns=3, gap=3):
                fact(f["source"], f"{f['pincode']} is " + ", ".join(dict.fromkeys([f["place"], f["district"]])), "Found")
                fact("Our install-area file", f"{f['district']} is {'on' if f['installs'] else 'not on'} the list",
                          "We install there" if f["installs"] else "No installs there", f["installs"])
                if f["waiting_on"]:
                    fact("Shared memory", "The promise is written down", f"Waiting on the {f['waiting_on']}", False, item)
                else:
                    fact("Shared memory", "The promise is in force",
                              f"Approved by the {f['agreed_by']}" if f["agreed_by"] else "Every team sees it", True, item)
            with Column(gap=0):
                Text("What each team should do now", css_class="ans-t ans-h pb-3")
                for team, todo in _next(f):
                    with Row(css_class="ans-ln", gap=4):
                        Text(team, css_class="ans-tm")
                        Text(todo, css_class="ans-b")
            with Div(css_class="ans-ask"):
                with Column(gap=3):
                    Text("Check another pincode", css_class="ans-t ans-h")
                    with Row(gap=3, align="center", css_class="flex-wrap"):
                        Input(name="pincode", value="600001", css_class="w-36")
                        Button("Check", on_click=check)
                        Text("{{ said }}", css_class="ans-b")
    return app


def register_answer(core: CommitmentServer, pack: AccountsPack) -> None:
    """Replace show_memory with one that sends the screen the moment needs, and serve the same screens to a browser."""
    from starlette.concurrency import run_in_threadpool
    from starlette.requests import Request
    from starlette.responses import JSONResponse, Response

    def drawn_for(caller: Caller, subject_id: str) -> tuple[str, PrefabApp, str] | None:
        """(which screen, the app, its path), or None when the whole memory is the right screen."""
        if caller.team == "sales" and (facts := answer_facts(core, pack, subject_id)):
            return "answer", build_answer_app(facts, core.public_url, in_host=True), f"/answer/{subject_id}"
        if caller.team == "audit":
            return "report", build_report_app(report_facts(core, subject_id), core.public_url), f"/answer/report/{subject_id}"
        return None

    core.mcp.local_provider.remove_tool("show_memory")

    @core.tool("show_memory", app=True, read_only=True)
    def show_memory(
        subject_id: Annotated[str, Field(description="The customer id, such as cust-nimbus")],
    ) -> Any:
        """Show the person a screen about one customer, for when words aren't enough. After Sales promises
        free installation it is the proof: the pincode, the install area, what the promise waits on and
        what each team does next. For the auditor it is a report: everything in force, who wrote each
        thing, who approved it and what was stopped. For everyone else it is the customer's whole shared
        memory. It shows what is saved when you call it, so call it last, after every write. Returns the Prefab app and a browser link to it."""
        app, view = core.memory_app(subject_id, in_host=True)
        name, path = "memory", core.screen_path(subject_id)
        if drawn := drawn_for(current_caller(), subject_id):
            name, app, path = drawn
        counts: dict[str, int] = {}
        for item in view["live"]:
            counts[item["kind"]] = counts.get(item["kind"], 0) + 1
        summary = {
            "ok": True,
            "screen": name,
            "screen_url": core.public_url + path,
            "subject_id": subject_id,
            "live_items": len(view["live"]),
            "by_kind": counts,
            "waiting_approvals": sum(1 for a in view["approvals"] if a["status"] == "pending"),
            "note": "The person can open the screen from this chat. Sum it up in a sentence; don't repeat it all.",
        }
        return ToolResult(
            content=[TextContent(type="text", text=json.dumps(summary, ensure_ascii=False))],
            structured_content=app.to_json(),
            meta={"commitmentos": summary},
        )

    register_items(core)
    register_decision(core)

    @core.mcp.custom_route("/answer/pincode", methods=["GET"])
    async def check_pincode(request: Request) -> Response:
        said = await run_in_threadpool(pincode_words, pack, request.query_params.get("pincode", ""))
        return JSONResponse(said, headers={"Cache-Control": "no-store"})

    @core.mcp.custom_route("/answer/report/{subject_id}", methods=["GET"])
    async def report_screen(request: Request) -> Response:
        return await page(lambda: build_report_app(report_facts(core, request.path_params["subject_id"])))

    @core.mcp.custom_route("/answer/{subject_id}", methods=["GET"])
    async def answer_screen(request: Request) -> Response:
        subject_id = request.path_params["subject_id"]

        def draw() -> PrefabApp:
            facts = answer_facts(core, pack, subject_id)
            return build_answer_app(facts) if facts else core.memory_app(subject_id)[0]

        return await page(draw)
