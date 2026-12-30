"""The MCP server: tools, identities and the error envelope.

The server, not the prompt, decides who is calling: each request's bearer
token is mapped to an agent and its team. Every refusal leaves as the error
envelope, never as a bare exception.

A pack adds its own tools with `core.tool(...)` and its own checks with
`core.service.add_guard(...)`. The core never imports a pack.
"""

from __future__ import annotations

import contextvars
import functools
import json
import logging
import random
import time
from collections.abc import Callable
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from mcp.types import TextContent
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from commitmentos.approvals import COOKIE, Approvals
from commitmentos.contracts import COMMITMENT, output
from commitmentos.errors import Refusal, envelope
from commitmentos.insights import customer_data, insights_data, record_refusal
from commitmentos.model import KINDS, Kind, Outcome
from commitmentos.org import Caller, Identities
from commitmentos.rules import MemoryService, get_or_404
from commitmentos.screens import build_memory_app
from commitmentos.store.base import GraphStore

log = logging.getLogger("commitmentos")

_caller: contextvars.ContextVar[Caller | None] = contextvars.ContextVar("caller", default=None)

INSTRUCTIONS = """CommitmentOS is the company's shared memory of promises, who is handling what,
decisions and their reasons, what was learned about a customer, and plans in progress.

1. Before acting on a customer, order, invoice or ticket, call memory_check on it and respect what it returns.
2. After you promise, plan, decide, learn something or start handling something, write it with commitment_record.
3. When a result has ok=false, read error.next_action and do it before you reply to the person.
4. Never pretend an approval happened. Only a department head can approve, in the Approvals screen."""


class Changes(BaseModel):
    """The fields commitment_update may change. Send only the ones that change."""

    model_config = ConfigDict(extra="forbid")

    what: str | None = None
    value: Annotated[int | None, Field(description="Worth in rupees; the server works it out from terms where it can")] = None
    terms: dict[str, Any] | None = None
    reason: str | None = None
    ends_when: str | None = None
    applies_when: str | None = None
    happens_when: str | None = None


def _argument_problems(exc: ValidationError) -> str:
    """Pydantic's errors in one plain line: which argument, and what is wrong with it."""
    found = []
    for err in exc.errors(include_url=False):
        where = ".".join(str(p) for p in err["loc"]) or "arguments"
        found.append(f"{where}: {err['msg']}")
    return "; ".join(dict.fromkeys(found))


def _bearer() -> str | None:
    headers = get_http_headers(include={"authorization"})
    value = headers.get("authorization", "")
    if value.lower().startswith("bearer "):
        return value[7:].strip()
    return None


def current_caller() -> Caller:
    """The agent calling the tool now. Only valid inside a tool."""
    caller = _caller.get()
    if caller is None:  # pragma: no cover - the wrapper always sets it
        raise Refusal("UNAUTHENTICATED", "No caller for this call.")
    return caller


def refusal_result(env: dict[str, Any]) -> ToolResult:
    return ToolResult(
        content=[TextContent(type="text", text=json.dumps(env, ensure_ascii=False))],
        structured_content=env,
        is_error=True,
    )


class EnvelopeMiddleware(Middleware):
    """Turns argument errors and unknown tools into the error envelope too."""

    async def on_call_tool(self, context: MiddlewareContext, call_next: Any) -> ToolResult:
        try:
            return await call_next(context)
        except Exception as exc:  # noqa: BLE001 - every error must leave as the envelope
            name = getattr(context.message, "name", "?")
            text = str(exc)
            bad_arguments = next((e for e in (exc, exc.__cause__) if isinstance(e, ValidationError)), None)
            if bad_arguments is None and ("Unknown tool" in text or "not found" in text.lower()):
                env = envelope("NOT_FOUND", f"There is no tool called {name!r}.",
                               instruction="Use one of the tools in the list.")
            else:
                problem = _argument_problems(bad_arguments) if bad_arguments else text
                env = envelope(
                    "VALIDATION_ERROR",
                    f"The arguments for {name} don't fit its schema: {problem}",
                    details={"tool": name},
                )
            return refusal_result(env)


class CommitmentServer:
    """The core server. Packs register their tools on it."""

    def __init__(
        self,
        store: GraphStore,
        identities: Identities,
        name: str = "CommitmentOS",
        public_url: str = "http://localhost:8765",
    ) -> None:
        self.store = store
        self.identities = identities
        self.public_url = public_url.rstrip("/")
        self.service = MemoryService(store)
        self.approvals = Approvals(store, identities)
        self.approvals.prepare_update = self.service.prepare_update
        self.mcp = FastMCP(name, instructions=INSTRUCTIONS)
        # What goes into the shared memory: a pack sets it, the console's Under the hood shows it.
        self.memory_policy: dict[str, Any] = {}
        self.mcp.add_middleware(EnvelopeMiddleware())
        self._register_core_tools()
        self.approvals.register_routes(self.mcp)
        self._register_screen_routes()

    # -- tool registration ---------------------------------------------------

    def tool(self, name: str | None = None, *, description: str | None = None, app: bool = False,
             read_only: bool = False, destructive: bool = False, open_world: bool = False,
             output_schema: dict[str, Any] | None = None) -> Callable:
        """Register fn as an MCP tool that knows its caller and returns the envelope on refusal.

        read_only marks a tool that changes nothing (readOnlyHint), so a client may run
        several such calls at once. destructive marks one that ends, sends or removes something,
        and open_world one that reaches outside the company. output_schema comes from contracts.output."""

        def decorator(fn: Callable[..., dict[str, Any]]) -> Callable[..., Any]:
            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                caller = self.identities.agent(_bearer())
                if caller is None:
                    return refusal_result(
                        envelope("UNAUTHENTICATED", "This token is not known to the server.",
                                 details={"tool": name or fn.__name__})
                    )
                token = _caller.set(caller)
                try:
                    return self._run_with_retries(fn, args, kwargs)
                except Refusal as refusal:
                    env = refusal.envelope()
                    record_refusal(self.store, caller, name or fn.__name__, kwargs, env)
                    return refusal_result(env)
                except Exception:  # noqa: BLE001
                    log.exception("tool %s failed", name or fn.__name__)
                    return refusal_result(
                        envelope("INTERNAL_ERROR", f"{name or fn.__name__} failed on the server; the change was not saved.")
                    )
                finally:
                    _caller.reset(token)

            extra: dict[str, Any] = {"app": True} if app else {}
            extra["annotations"] = {"readOnlyHint": read_only, "destructiveHint": destructive, "openWorldHint": open_world}
            if output_schema is not None:
                extra["output_schema"] = output_schema
            self.mcp.tool(wrapper, name=name or fn.__name__, description=description or fn.__doc__, **extra)
            return fn

        return decorator

    def _run_with_retries(self, fn: Callable[..., Any], args: tuple, kwargs: dict) -> Any:
        """Run the tool again if the store reports a transient clash, such as a deadlock
        between two agents writing at once. Nothing is saved until a run commits."""
        transient = self.store.transient_errors
        for attempt in range(4):
            try:
                return fn(*args, **kwargs)
            except transient:
                if attempt == 3:
                    raise
                time.sleep(0.05 * (2**attempt) + random.random() * 0.05)
        raise AssertionError("unreachable")

    def _register_core_tools(self) -> None:
        svc = self.service

        @self.tool("whoami", read_only=True, output_schema=output(
            agent={"type": "string"}, name={"type": "string"}, team={"type": "string"},
            may_write={"type": "boolean"}, rights={"type": "array", "items": {"type": "string"}}))
        def whoami() -> dict[str, Any]:
            """Who the server says you are: your agent id, team and whether you may write."""
            return svc.whoami(current_caller())

        items = {"type": "array", "items": COMMITMENT}

        @self.tool("memory_check", read_only=True, output_schema=output(
            subject={"type": "object"}, count={"type": "integer"}, promises=items, being_handled=items,
            decisions=items, learned=items, plans=items, notes=items,
            approvals={"type": "array", "items": {"type": "object"}}))
        def memory_check(
            subject_id: Annotated[str, Field(description="A customer, order, invoice or ticket id, such as cust-nimbus or inv-881")],
            include_closed: Annotated[bool, Field(description="Also return what was kept, withdrawn or declined, "
                                                  "with who closed it, when and why. For audits and reviews")] = False,
        ) -> dict[str, Any]:
            """Every live promise, handling item, decision, lesson, plan and note linked to a customer,
            order, invoice or ticket, with who made it, who owns it, who agreed and their approvals.
            Call it before acting. With include_closed, it also lists closed items under closed."""
            return svc.memory_check(current_caller(), subject_id, include_closed)

        @self.tool("commitment_record", output_schema=output(commitment=COMMITMENT, replayed={"type": "boolean"}))
        def commitment_record(
            kind: Annotated[Kind, Field(description=f"One of: {', '.join(KINDS)}")],
            what: Annotated[str, Field(description="In plain words, what was promised, planned, decided or learned")],
            about: Annotated[list[str] | None, Field(description="Ids it is about, such as ['ord-nimbus-40']. A note may leave it empty.")] = None,
            request_id: Annotated[str | None, Field(description="A unique id for this write; sending it again returns the first result")] = None,
            value: Annotated[int | None, Field(description="Worth in rupees. Leave it out for a promise or a credit: the server works it out from terms")] = None,
            terms: Annotated[dict[str, Any] | None, Field(description='Details. Free installation: {"waives": "installation", "pincode": "560034"}. A credit: {"credit": 10000}')] = None,
            reason: Annotated[str | None, Field(description="Why. A decision must have one")] = None,
            ends_when: Annotated[str | None, Field(description="For a promise: when it is kept, such as 'installation is done'")] = None,
            applies_when: Annotated[str | None, Field(description="For a lesson: when it applies, such as 'before calling the customer'")] = None,
            heard_from: Annotated[str | None, Field(description="For a lesson: the person who told us, such as 'Nimbus ops desk, on a call'. Never an agent or a run")] = None,
            happens_when: Annotated[str | None, Field(description="For a plan: when it happens")] = None,
            on: Annotated[str | None, Field(description="For a note: the id of the commitment it is left on")] = None,
        ) -> dict[str, Any]:
            """Write a promise, handling item, decision, lesson, plan or note to the shared memory.
            Write only what a person promised, planned, decided or told us, or work you start handling.
            A lesson (learned) is something a customer or colleague told us about how to work with them;
            never your own notes, a record's status, or that nothing needed doing.
            A promise is what Ovenly commits to a customer; Finance and Installation don't make them.
            The server works out a promise's or credit's value from its terms.
            Promises and credits at or above a team's limit are saved as pending and sent to its head."""
            return svc.record(
                current_caller(), kind=kind, what=what, about=about, request_id=request_id, value=value,
                terms=terms, reason=reason, ends_when=ends_when, applies_when=applies_when,
                heard_from=heard_from, happens_when=happens_when, on=on,
            )

        @self.tool("commitment_update", destructive=True, output_schema=output(commitment=COMMITMENT))
        def commitment_update(
            commitment_id: Annotated[str, Field(description="The commitment to change")],
            expected_version: Annotated[int, Field(description="The version you read; a stale one is refused")],
            changes: Annotated[Changes, Field(description="Only the fields to change: what, value, terms, reason, ends_when, applies_when, happens_when")],
            reason: Annotated[str | None, Field(description="Why it changes")] = None,
        ) -> dict[str, Any]:
            """Change one of your team's commitments. Another team's needs its head's approval."""
            return svc.update(current_caller(), commitment_id=commitment_id, expected_version=expected_version,
                              changes=changes.model_dump(exclude_unset=True), reason=reason)

        @self.tool("commitment_close", destructive=True, output_schema=output(commitment=COMMITMENT))
        def commitment_close(
            commitment_id: Annotated[str, Field(description="The commitment to close")],
            outcome: Annotated[Outcome, Field(description="kept or withdrawn")],
            reason: Annotated[str, Field(description="Why it is being closed")],
            expected_version: Annotated[int | None, Field(description="The version you read")] = None,
        ) -> dict[str, Any]:
            """Close one of your team's commitments as kept or withdrawn."""
            return svc.close(current_caller(), commitment_id=commitment_id, outcome=outcome, reason=reason,
                             expected_version=expected_version)

        @self.tool("show_memory", app=True, read_only=True)
        def show_memory(
            subject_id: Annotated[str, Field(description="The customer id, such as cust-nimbus")],
        ) -> Any:
            """Show one customer's shared memory as a screen: what is in force by kind (promises, being
            handled, decisions, learned, plans, notes), the approvals, and a map of the records they are
            about. Returns the Prefab app and a browser link to it. For closed items, use memory_check
            with include_closed."""
            current_caller()
            app, view = self.memory_app(subject_id, in_host=True)
            counts: dict[str, int] = {}
            for item in view["live"]:
                counts[item["kind"]] = counts.get(item["kind"], 0) + 1
            summary = {
                "ok": True,
                "screen_url": self.public_url + self.screen_path(subject_id),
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

        @self.tool("approval_request", output_schema=output(
            approval_id={"type": "string"}, status={"type": "string"}, target_id={"type": "string"}))
        def approval_request(
            target_id: Annotated[str, Field(description="The promise, plan or decision being crossed")],
            action: Annotated[str, Field(description="What you want to do, such as account_hold or commitment_close")],
            reason: Annotated[str, Field(description="Why, in one line the head will read")],
            params: Annotated[dict[str, Any] | None, Field(description="The action's arguments, as next_action gave them")] = None,
            request_id: Annotated[str | None, Field(description="A unique id for this request")] = None,
        ) -> dict[str, Any]:
            """Ask the head of the team that owns the target to agree. Returns the approval id; it starts pending.
            No tool can approve: heads decide in the Approvals screen."""
            return svc.approval_request(current_caller(), target_id=target_id, action=action, reason=reason,
                                        params=params, request_id=request_id)

    # -- screens ---------------------------------------------------------------

    def screen_path(self, subject_id: str) -> str:
        return f"/screens/customer/{subject_id}"

    def memory_app(self, subject_id: str, approver: Any = None, in_host: bool = False) -> tuple[Any, dict[str, Any]]:
        with self.store.transaction() as tx:
            get_or_404(tx, subject_id, "customer, order, invoice or ticket")
            view = customer_data(tx, subject_id, self.affects)
        return build_memory_app(view, self.screen_path(subject_id), approver, in_host=in_host), view

    def _register_screen_routes(self) -> None:
        from starlette.concurrency import run_in_threadpool
        from starlette.requests import Request
        from starlette.responses import HTMLResponse, Response

        core = self

        @self.mcp.custom_route("/screens/customer/{subject_id}", methods=["GET"])
        async def customer_screen(request: Request) -> Response:
            approver = core.approvals.approver_for(request)
            try:
                app, _ = await run_in_threadpool(core.memory_app, request.path_params["subject_id"], approver)
            except Refusal as refusal:
                return HTMLResponse(f"<p>{refusal.message}</p>", status_code=404)
            page = app.html(renderer_mode="bundled")
            return HTMLResponse(page, headers={"Cache-Control": "no-store"})

        @self.mcp.custom_route("/health", methods=["GET"])
        async def health(request: Request) -> Response:
            from starlette.responses import JSONResponse

            def count() -> dict[str, int]:
                with core.store.transaction() as tx:
                    return {"agents": len(tx.find("Agent")), "commitments": len(tx.find("Commitment"))}

            counts = await run_in_threadpool(count)
            return JSONResponse({"ok": True, "store": core.store.name, **counts})

        @self.mcp.custom_route("/data/customer/{subject_id}", methods=["GET"])
        async def customer_json(request: Request) -> Response:
            """One customer's memory told several ways, for the screens and the console. Read only."""
            from starlette.responses import JSONResponse

            def read() -> dict[str, Any]:
                with core.store.transaction() as tx:
                    return customer_data(tx, request.path_params["subject_id"], core.affects)

            try:
                data = await run_in_threadpool(read)
            except KeyError:
                return JSONResponse({"ok": False, "message": "No such customer, order, invoice or ticket."}, status_code=404)
            return JSONResponse(data, headers={"Cache-Control": "no-store"})

        @self.mcp.custom_route("/data/insights", methods=["GET"])
        async def insights_json(request: Request) -> Response:
            """Patterns across every agent. Read only."""
            from starlette.responses import JSONResponse

            def read() -> dict[str, Any]:
                with core.store.transaction() as tx:
                    return insights_data(tx)

            return JSONResponse(await run_in_threadpool(read), headers={"Cache-Control": "no-store"})

        @self.mcp.custom_route("/data/policy", methods=["GET"])
        async def policy_json(request: Request) -> Response:
            """What goes into the shared memory and who writes it, as the pack set it. Read only."""
            from starlette.responses import JSONResponse

            return JSONResponse(core.memory_policy, headers={"Cache-Control": "no-store"})

        @self.mcp.custom_route("/admin/reset", methods=["POST"])
        async def admin_reset(request: Request) -> Response:
            """Put the demo back to its start, for the console's one-click scenarios.
            Not an MCP tool: agents can't reach it. Needs ADMIN_TOKEN."""
            from starlette.responses import JSONResponse

            auth = request.headers.get("authorization", "")
            token = auth[7:] if auth.lower().startswith("bearer ") else None
            if not core.identities.admin_token:
                return JSONResponse({"ok": False, "message": "Set ADMIN_TOKEN in .env to allow resets."}, status_code=403)
            if not core.identities.is_admin(token):
                return JSONResponse({"ok": False, "message": "Wrong admin token."}, status_code=401)
            if core.reset_fn is None:
                return JSONResponse({"ok": False, "message": "No pack registered a reset."}, status_code=404)
            examples = request.query_params.get("examples") in ("1", "true", "yes")
            await run_in_threadpool(core.reset_fn, examples)
            message = ("The demo is back to its start, with the four example items." if examples
                       else "The shared memory is blank. The company's records are back to their start.")
            return JSONResponse({"ok": True, "examples": examples, "message": message})

        _ = COOKIE  # the screens read the same approver cookie as the approvals route

    # -- running -------------------------------------------------------------

    reset_fn: Callable[[bool], None] | None = None
    # A pack may say which teams an item matters to, for the screens' "Before you act".
    affects: Callable[[dict[str, Any]], set[str] | None] | None = None

    def on_reset(self, fn: Callable[[bool], None]) -> None:
        """A pack says how to put its demo back to its start (used by /admin/reset)."""
        self.reset_fn = fn

    def http_app(self, path: str = "/mcp") -> Any:
        return self.mcp.http_app(path=path)
