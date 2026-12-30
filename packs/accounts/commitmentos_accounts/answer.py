"""The answer screen: the reply to "can we promise free installation?", drawn instead of typed.

When Sales asks show_memory about a customer it has just promised free installation, the pack answers
with this screen: what India Post said, what the install-area file said, what the promise in the shared
memory waits on, and what each team does next. For everyone else show_memory draws the whole memory,
as the core does. A small box checks another pincode; in a browser it asks this server's read-only
/answer/pincode route, inside an MCP app it calls pincode_lookup.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Annotated, Any

from fastmcp.tools.base import ToolResult
from mcp.types import TextContent
from prefab_ui.actions import CallTool, OpenLink, SetState
from prefab_ui.actions.fetch import Fetch
from prefab_ui.app import PrefabApp
from prefab_ui.components import Button, Column, Div, Grid, Input, Row, Text
from pydantic import Field

from commitmentos.errors import Refusal
from commitmentos.org import Caller
from commitmentos.screens import FONTS, memory_theme
from commitmentos.server import CommitmentServer, current_caller

if TYPE_CHECKING:
    from commitmentos_accounts.tools import AccountsPack

_CSS = """
.ans-k{font-size:14px;color:var(--cos-muted)}
.ans-t{font-family:'Source Serif 4',Georgia,serif;font-weight:500;letter-spacing:-.01em;margin:0}
.ans-big{font-size:30px;line-height:1.14}.ans-h{font-size:20px;line-height:1.25}
.ans-b{font-size:16px;color:var(--cos-ink2)}
.ans-ev{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:16px 18px}
.ans-ok{color:light-dark(#3E6B4A,#9FCBA6);font-weight:600;font-size:15px}
.ans-wait{color:light-dark(#8A5A12,#E8C27A);font-weight:600;font-size:15px}
.ans-ask{border:1.5px solid #D97757;border-radius:16px;padding:16px 18px;background:var(--card)}
.ans-ln{border-top:1px solid var(--border);padding:9px 0}.ans-tm{width:130px;flex:none;font-weight:600}
"""


def _promise(view: dict[str, Any]) -> dict[str, Any] | None:
    """The newest live promise of free installation in this customer's memory, if there is one."""
    found = [c for c in view["live"] if c["kind"] == "promise" and (c.get("terms") or {}).get("waives") == "installation"
             and (c.get("terms") or {}).get("pincode")]
    return max(found, key=lambda c: c.get("created_at") or "") if found else None


def _place(offices: list[str], district: str) -> str:
    """The post offices of a pincode share a locality; its plain name is the shortest of them."""
    return min(offices, key=len) if offices else district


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
        "customer": view["subject"].get("name") or subject_id,
        "pincode": pincode,
        "place": _place(found.post_offices, found.district),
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


def _evidence(source: str, head: str, status: str, good: bool = True) -> None:
    with Div(css_class="ans-ev"):
        with Column(gap=1):
            Text(source, css_class="ans-k")
            Text(head, css_class="ans-t ans-h")
            Text(status, css_class="ans-ok" if good else "ans-wait")


def build_answer_app(f: dict[str, Any], memory_url: str, in_host: bool = False) -> PrefabApp:
    theme = memory_theme()
    theme.css = (theme.css or "") + _CSS
    failed = SetState("said", "The lookup didn't answer. Try again in a moment.")
    if in_host:
        check: Any = CallTool("pincode_lookup", arguments={"pincode": "{{ pincode }}"}, on_error=failed, on_success=SetState(
            "said", "{{ $result.district }}: {{ $result.installs ? 'we install there.' : 'not on our list, so no free installation.' }}"))
    else:
        check = Fetch.get("/answer/pincode", params={"pincode": "{{ pincode }}"}, on_error=failed,
                          on_success=SetState("said", "{{ $result.message }}"))
    with PrefabApp(title="Can we promise it?", css_class="p-6 max-w-4xl mx-auto", theme=theme, stylesheets=[FONTS],
                   state={"pincode": "600001", "said": ""}) as app:
        with Column(gap=5):
            with Column(gap=1):
                Text(f"Free installation for {f['customer']}", css_class="ans-k")
                Text(_headline(f), css_class="ans-t ans-big")
            with Grid(columns=3, gap=3):
                _evidence(f["source"], f"{f['pincode']} is {f['place']}, {f['district']}", "Found")
                _evidence("Our install-area file", f"{f['district']} is {'on' if f['installs'] else 'not on'} the list",
                          "We install there" if f["installs"] else "No installs there", f["installs"])
                if f["waiting_on"]:
                    _evidence("Shared memory", "The promise is written down", f"Waiting on the {f['waiting_on']}", False)
                else:
                    _evidence("Shared memory", "The promise is in force",
                              f"Approved by the {f['agreed_by']}" if f["agreed_by"] else "Every team sees it")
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
            Button("See everything in the shared memory", variant="link", css_class="self-start px-0", on_click=OpenLink(memory_url))
    return app


def register_answer(core: CommitmentServer, pack: AccountsPack) -> None:
    """Replace show_memory with one that can answer Sales, and serve the same screen to a browser."""
    from starlette.concurrency import run_in_threadpool
    from starlette.requests import Request
    from starlette.responses import HTMLResponse, JSONResponse, Response

    def answers(caller: Caller, subject_id: str) -> dict[str, Any] | None:
        return answer_facts(core, pack, subject_id) if caller.team == "sales" else None

    core.mcp.local_provider.remove_tool("show_memory")

    @core.tool("show_memory", app=True, read_only=True)
    def show_memory(
        subject_id: Annotated[str, Field(description="The customer id, such as cust-nimbus")],
    ) -> Any:
        """Show one customer's shared memory as a screen: what is in force by kind (promises, being
        handled, decisions, learned, plans, notes), the approvals, and a map of the records they are
        about. After Sales promises free installation, the screen answers that question instead: the
        pincode, the install area, what the promise waits on and what each team does next. Returns the
        Prefab app and a browser link to it. For closed items, use memory_check with include_closed."""
        app, view = core.memory_app(subject_id, in_host=True)
        path = core.screen_path(subject_id)
        facts = answers(current_caller(), subject_id)
        if facts:
            app, path = build_answer_app(facts, core.public_url + path, in_host=True), f"/answer/{subject_id}"
        counts: dict[str, int] = {}
        for item in view["live"]:
            counts[item["kind"]] = counts.get(item["kind"], 0) + 1
        summary = {
            "ok": True,
            "screen": "answer" if facts else "memory",
            "screen_url": core.public_url + path,
            "subject_id": subject_id,
            "live_items": len(view["live"]),
            "by_kind": counts,
            "waiting_approvals": sum(1 for a in view["approvals"] if a["status"] == "pending"),
            "note": "Give the person screen_url; the screens open in a browser tab.",
        }
        return ToolResult(
            content=[TextContent(type="text", text=json.dumps(summary, ensure_ascii=False))],
            structured_content=app.to_json(),
            meta={"commitmentos": summary},
        )

    @core.mcp.custom_route("/answer/pincode", methods=["GET"])
    async def check_pincode(request: Request) -> Response:
        said = await run_in_threadpool(pincode_words, pack, request.query_params.get("pincode", ""))
        return JSONResponse(said, headers={"Cache-Control": "no-store"})

    @core.mcp.custom_route("/answer/{subject_id}", methods=["GET"])
    async def answer_screen(request: Request) -> Response:
        subject_id = request.path_params["subject_id"]
        try:
            facts = await run_in_threadpool(answer_facts, core, pack, subject_id)
            app = build_answer_app(facts, core.public_url + core.screen_path(subject_id)) if facts else (await run_in_threadpool(core.memory_app, subject_id))[0]
        except Refusal as refusal:
            return HTMLResponse(f"<p>{refusal.message}</p>", status_code=404)
        return HTMLResponse(app.html(renderer_mode="bundled"), headers={"Cache-Control": "no-store"})
