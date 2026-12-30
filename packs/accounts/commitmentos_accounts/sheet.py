"""One look for the three Prefab screens Ovenly's agents send, and the page behind every line on them.

A line on a screen links to /answer/item/<id>: the saved item itself, with who wrote it, when and what happened
to it since. So a polished screen never has to be taken on trust."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from prefab_ui.app import PrefabApp
from prefab_ui.components import Column, Div, Link, Row, Text

from commitmentos.commitments import public
from commitmentos.errors import Refusal
from commitmentos.rules import get_or_404
from commitmentos.screens import FONTS, memory_theme
from commitmentos.server import CommitmentServer

_CSS = """
#root{padding:0!important}
.ans-k{font-size:14px;color:var(--cos-muted)}
.ans-t{font-family:'Source Serif 4',Georgia,serif;font-weight:500;letter-spacing:-.01em;margin:0}
.ans-big{font-size:30px;line-height:1.14}.ans-h{font-size:20px;line-height:1.25}
.ans-sum{font:500 23px/1.3 var(--cos-serif,"Source Serif 4",Georgia,serif);color:light-dark(#9A4A30,#F0A586)}
.ans-b{font-size:16px;color:var(--cos-ink2)}
.ans-ev{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:16px 18px}
.ans-ok{color:light-dark(#3E6B4A,#9FCBA6);font-weight:600;font-size:15px}
.ans-wait{color:light-dark(#8A5A12,#E8C27A);font-weight:600;font-size:15px}
.ans-no{color:light-dark(#A8382A,#F0A096);font-weight:600;font-size:15px}
.ans-link{color:light-dark(#9A4A30,#F0A586);text-decoration:underline;text-underline-offset:3px;font-size:15px}
.ans-ask{border:1.5px solid #D97757;border-radius:16px;padding:16px 18px;background:var(--card)}
.ans-ln{border-top:1px solid var(--border);padding:9px 0}.ans-tm{width:130px;flex:none;font-weight:600}
"""

KIND = {"promise": "Promise", "handling": "Being handled", "decision": "Decision", "learned": "Learned", "plan": "Plan", "note": "Note"}


def plain(text: Any) -> str:
    """Prefab reads {{ ... }} in any text as a template, so words an agent wrote lose their double braces."""
    return str(text or "").replace("{{", "{ {").replace("}}", "} }")


def sheet(title: str, state: dict[str, Any] | None = None) -> PrefabApp:
    theme = memory_theme()
    theme.css = (theme.css or "") + _CSS
    return PrefabApp(title=title, css_class="p-6 max-w-4xl mx-auto", theme=theme, stylesheets=[FONTS], state=state or {})


def heading(kicker: str, words: str) -> None:
    with Column(gap=1):
        Text(plain(kicker), css_class="ans-k")
        Text(plain(words), css_class="ans-t ans-big")


def item_link(item_id: str, base: str = "") -> str:
    return f"{base}/answer/item/{item_id}"


def see(href: str, words: str = "See the saved item") -> None:
    Link(words, href=href, target="_self", css_class="ans-link")


def fact(source: str, head: str, status: str = "", good: bool = True, href: str = "", quiet: bool = False) -> None:
    """A small card: where it comes from, what it says, and how it stands. A quiet one is for longer words."""
    with Div(css_class="ans-ev"):
        with Column(gap=1):
            Text(source, css_class="ans-k")
            Text(plain(head), css_class="ans-b" if quiet else "ans-t ans-h")
            if status:
                Text(plain(status), css_class="ans-ok" if good else "ans-wait")
            if href:
                see(href)


async def page(draw: Callable[[], PrefabApp]) -> Any:
    """Draw a screen off the event loop. An unknown id is a plain 404."""
    import html

    from starlette.concurrency import run_in_threadpool
    from starlette.responses import HTMLResponse

    def work() -> tuple[str, int]:
        try:
            return draw().html(renderer_mode="bundled"), 200
        except Refusal as refusal:
            return f"<p>{html.escape(refusal.message)}</p>", 404

    body, status = await run_in_threadpool(work)
    return HTMLResponse(body, status_code=status, headers={"Cache-Control": "no-store"})


def _day(iso: str | None) -> str:
    try:
        return datetime.fromisoformat(iso or "").astimezone().strftime("%d %b, %H:%M")
    except ValueError:
        return ""


def build_item_app(core: CommitmentServer, item_id: str) -> PrefabApp:
    with core.store.transaction() as tx:
        node = get_or_404(tx, item_id, "saved item")
        if node["label"] != "Commitment":
            raise Refusal("NOT_FOUND", f"{item_id} is not a saved item.")
        name = lambda n: n.get("name") or n.get("number") or n["id"]  # noqa: E731
        by = [name(n) for n in tx.into(item_id, "MADE")]
        agreed = [name(n) for n in tx.out(item_id, "AGREED_BY")]
        about = [f"{n['label']} {n['number']}" if n.get("number") else name(n) for n in tx.out(item_id, "ABOUT")]
        events = sorted((e for e in tx.find("Event") if e.get("target") == item_id), key=lambda e: (e.get("at") or "", str(e.get("summary") or "").startswith("Asked ")))
        who = {e["actor"]: name(tx.get(e["actor"]) or {"id": e["actor"]}) for e in events if e.get("actor")}
        item = public(node)
    rows = [("Written by", ", ".join(by)), ("Approved by", ", ".join(agreed)), ("About", ", ".join(about)),
            ("Worth", f"₹{item['value']:,}" if item.get("value") else ""), ("Why", item.get("reason")),
            ("Heard from", item.get("heard_from")), ("When", item.get("happens_when")), ("Until", item.get("ends_when")),
            ("Status", str(item.get("status") or "").replace("_", " ")), ("Id", item_id)]
    with sheet("Saved item") as app:
        with Column(gap=5):
            heading(KIND.get(item["kind"], item["kind"]), item["what"])
            with Column(gap=0):
                for label, value in rows:
                    if value:
                        with Row(css_class="ans-ln", gap=4):
                            Text(label, css_class="ans-tm")
                            Text(plain(value), css_class="ans-b")
            with Column(gap=0):
                Text("What happened to it", css_class="ans-t ans-h pb-3")
                for e in events:
                    with Row(css_class="ans-ln", gap=4):
                        Text(_day(e.get("at")), css_class="ans-tm")
                        Text(plain(f"{who.get(e.get('actor'), '')}: {e.get('summary') or e.get('action')}".replace(" to agree to agree:", " to agree:")), css_class="ans-b")
    return app


def register_items(core: CommitmentServer) -> None:
    @core.mcp.custom_route("/answer/item/{item_id}", methods=["GET"])
    async def item_screen(request: Any) -> Any:
        return await page(lambda: build_item_app(core, request.path_params["item_id"]))
