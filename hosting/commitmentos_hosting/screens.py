"""CommitmentOS's own pages and Ovenly's portal, served by the same app as the MCP server.

The pages are the laptop's, taken from agent/ and controlplane/. What changes online:

- The portal calls the MCP server inside this program, through the same gate and with each agent's own
  token. Over the public address its calls would stop at Vercel's login.
- An agent's reply runs inside the request that asked for it, because Vercel stops a program once it has
  answered. What each run has done so far is saved in the graph, so any copy can show it.
- Setting Ovenly up empties the memory and checks the agents. The tokens are fixed in Vercel's settings.
- The Warranty agent's token works only after it has joined, which is kept in the graph too.

These pages have no sign-in of their own. They are on only when SCREENS_BEHIND_VERCEL_LOGIN is "yes",
and the address must then stay behind Vercel's login.
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
import time
import zlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anyio
import httpx2
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route

from commitmentos.server import CommitmentServer
from commitmentos.store.base import GraphStore
from commitmentos_agent.console import Console, load_config
from commitmentos_agent.model import GeminiModel, Model
from commitmentos_agent.runner import ModelBusy, Runner
from commitmentos_controlplane.app import ARCHITECTURE, PAGE
from commitmentos_controlplane.onboard import AGENTS, FIRST_CALLS, JOINER, Onboarding, connect_command
from commitmentos_controlplane.topics import COMPANIES

from commitmentos_hosting.config import Config

HERE = Path(__file__).parent
SETUP_ID = "online-setup"
SAVE_EVERY = 0.8      # seconds between saves while a run is going
CUT_OFF_AFTER = 30.0  # a run that hasn't saved for this long has lost its program
LONGEST_RUN = 270.0   # Vercel stops a request at 300 seconds

# Words and addresses on the laptop's pages that aren't true online: file -> what to change.
# A page that no longer holds one of them fails the tests, so the two can't drift apart.
CHANGES: dict[str, tuple[tuple[str, str], ...]] = {
    "page.html": (
        ('"/api/', '"/setup/'),
        ("http://127.0.0.1:8766/#agents", "/ovenly#agents"),
        ("This program stopped answering. Is `uv run onboard` still running?", "The server stopped answering. Try again in a minute."),
        ("The server and the portal open", "The server and the portal answer"),
        ("in about ten seconds", "in a few seconds"),
    ),
    "console.html": (('<script src="/static/steps.js">', '<script src="/static/online.js"></script>\n<script src="/static/steps.js">'),),
    "insights.html": (('href="/"', 'href="/ovenly"'),),
    "agents.js": (
        ("It gets a token of its own. The server starts again with it, which takes a few seconds, and the memory stays as it is.",
         "It gets a token of its own, and the memory stays as it is."),
        ("The token is in .env on this computer.",
         "This address is behind a Vercel login, so Claude Code can't reach it until that is opened."),
    ),
    "console.js": (("No model key: set GEMINI_API_KEY in .env", "The agents can't reply online yet: no Gemini key is set"),),
}


def online(name: str, text: str) -> str:
    for old, new in CHANGES.get(name, ()):
        text = text.replace(old, new)
    return text


def pack(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, default=str).encode()
    return base64.b64encode(zlib.compress(raw, 6)).decode()


def unpack(text: str) -> Any:
    return json.loads(zlib.decompress(base64.b64decode(text)))


class RunBook:
    """The runs since the memory was last emptied, kept in the graph. Emptying the graph empties it."""

    def __init__(self, store: GraphStore, clock: Callable[[], float] = time.time) -> None:
        self.store = store
        self.clock = clock

    def add(self, state: dict[str, Any]) -> None:
        with self.store.transaction() as tx:
            tx.create("ConsoleRun", {"id": f"run-{state['key']}", "saved_at": self.clock(), "body": self._body(state)})
            tx.create("ConsoleWire", {"id": f"wire-{state['key']}", "body": pack([])})

    @staticmethod
    def _body(state: dict[str, Any]) -> str:
        return pack({k: v for k, v in state.items() if k != "wire"})

    def save(self, state: dict[str, Any], wire: bool = False) -> None:
        with self.store.transaction() as tx:
            if tx.get(f"run-{state['key']}") is None:  # someone pressed Start over meanwhile
                return
            tx.update(f"run-{state['key']}", {"saved_at": self.clock(), "body": self._body(state)})
            if wire:
                tx.update(f"wire-{state['key']}", {"body": pack(state["wire"])})

    def all(self) -> list[dict[str, Any]]:
        with self.store.transaction() as tx:
            nodes = tx.find("ConsoleRun")
        runs = []
        for node in sorted(nodes, key=lambda n: n["id"]):
            state = {"alone": False} | unpack(node["body"])
            if not state["done"] and self.clock() - node["saved_at"] > CUT_OFF_AFTER:
                state.update(done=True, error="This run was cut off before it finished. Send the message again.")
            runs.append(state)
        return runs

    def wire(self, key: str) -> list[dict[str, Any]] | None:
        with self.store.transaction() as tx:
            node = tx.get(f"wire-{key}")
        return unpack(node["body"]) if node and node["label"] == "ConsoleWire" else None


class Setup:
    """Whether Ovenly has been set up here, and whether the Warranty agent has joined."""

    def __init__(self, store: GraphStore) -> None:
        self.store = store

    def read(self) -> dict[str, bool]:
        with self.store.transaction() as tx:
            node = tx.get(SETUP_ID) or {}
        return {"done": bool(node.get("done")), "joined": bool(node.get("joined"))}

    def write(self, done: bool, joined: bool) -> None:
        with self.store.transaction() as tx:
            if tx.get(SETUP_ID) is None:
                tx.create("OnlineSetup", {"id": SETUP_ID, "done": done, "joined": joined})
            else:
                tx.update(SETUP_ID, {"done": done, "joined": joined})


class NoPrograms:
    """Online the server and the portal are this one program, so there is nothing to start or stop."""

    def stop(self, *names: str) -> None:
        return None


@dataclass
class OnlineOnboarding(Onboarding):
    setup: Setup | None = None
    fixed: dict[str, str] | None = None
    empty: Callable[[], None] | None = None

    def refresh(self) -> dict[str, bool]:
        now = self.setup.read()
        self.done = now["done"]
        names = [s.env for s in AGENTS] + ([JOINER.env] if now["joined"] else [])
        self.tokens = {name: self.fixed[name] for name in names}
        return now

    def _onboard(self) -> dict[str, Any]:
        self.empty()
        self.setup.write(done=True, joined=False)
        self.refresh()
        return {"ok": True, "endpoint": self.url, "agents": self.agents()}

    def join(self) -> dict[str, Any]:
        if not self.refresh()["done"]:
            return {"ok": False, "message": "Set up Ovenly first."}
        self.setup.write(done=True, joined=True)
        self.refresh()
        token = self.tokens[JOINER.env]
        return {"ok": True, "agent": self.joiner(), "token": token, "command": connect_command(self.url, token)}


class OnlineConsole(Console):
    def __init__(self, config: Config, core: CommitmentServer, door: Callable[[], Any], setup: Setup,
                 model_factory: Callable[[], Model] | None = None) -> None:
        self.settings = config
        self.core = core
        self.door = door  # the gate, which is built after this
        self.setup = setup
        self.book = RunBook(core.store)
        url = f"{config.public_url}/mcp"
        logs = Path(tempfile.gettempdir()) / "commitmentos-runs"
        runner = Runner(url, model_factory or GeminiModel, log_dir=logs, transport_factory=self.transport)
        super().__init__(load_config(), runner=runner, model_factory=model_factory)
        self.log_copies = Path(tempfile.mkdtemp(prefix="commitmentos-book-"))  # filled from the book when asked for
        self.has_model = model_factory is not None
        self.server_url = url
        self.control_url = config.public_url  # only says that there is one; see control()
        self.config |= {"server_url": url, "screens_url": f"{config.public_url}/screens/customer/cust-nimbus",
                        "approvals_url": f"{config.public_url}/approvals/sign-in?next=/screens/customer/cust-nimbus"}
        self.onboarding = OnlineOnboarding(url=url, launcher=NoPrograms(), setup=setup, fixed=config.tokens,
                                           whoami=self._whoami, call_tools=self._call_tools,
                                           empty=lambda: core.reset_fn(False))

    # -- the MCP server, reached without leaving this program -------------------

    def _client(self, **kw: Any) -> httpx2.AsyncClient:
        kw.pop("transport", None)
        return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=self.door()), **kw)

    def transport(self, token: str) -> StreamableHttpTransport:
        return StreamableHttpTransport(f"{self.settings.public_url}/mcp", headers={"Authorization": f"Bearer {token}"},
                                       httpx_client_factory=self._client)

    async def _call_tools(self, url: str, token: str, calls: Any) -> list[dict[str, Any]]:
        async with Client(self.transport(token)) as client:
            return [(await client.call_tool(tool, args, raise_on_error=False)).structured_content or {} for tool, args in calls]

    async def _whoami(self, url: str, token: str) -> dict[str, Any]:
        return (await self._call_tools(url, token, FIRST_CALLS[:1]))[0]

    async def whoami(self, token: str) -> dict[str, Any]:
        try:
            return await self._whoami("", token)
        except Exception as exc:  # noqa: BLE001 - shown on the page
            return {"ok": False, "error": {"message": f"server not reachable: {type(exc).__name__}"}}

    async def server_json(self, path: str) -> dict[str, Any]:
        try:
            async with self._client(base_url=self.settings.public_url) as http:
                resp = await http.get(path, headers={"Authorization": f"Bearer {self.settings.tokens['AUDITOR_TOKEN']}"})
            return resp.json()
        except Exception as exc:  # noqa: BLE001 - shown on the page
            return {"ok": False, "message": f"The server didn't answer: {type(exc).__name__}"}

    def _reset_now(self, examples: bool = False) -> dict[str, Any]:
        now = self.setup.read()
        self.core.reset_fn(examples)
        self.setup.write(**now)
        return {"ok": True, "examples": examples, "message": "The shared memory is blank."}

    async def control(self, method: str, path: str) -> dict[str, Any]:
        if path == "/api/joiner":
            return await run_in_threadpool(self.onboarding.join)
        await run_in_threadpool(self.onboarding.refresh)
        if path == "/api/joiner/first-calls":
            return await self.onboarding.first_calls()
        return self.onboarding.state()

    # -- runs -------------------------------------------------------------------

    def _start(self, pane_id: str, message: str, go: Any, wait: bool = False, alone: bool = False) -> Any:
        """The laptop starts a thread here. Online the run is handed back, for run_here to do in the request."""
        return pane_id, message, go

    async def run_here(self, pane_id: str, message: str, work: Callable[[Any], Awaitable[Any]],
                       alone: bool = False) -> dict[str, Any]:
        """One agent run, start to finish, inside this request."""
        state: dict[str, Any] = {"key": f"r{time.time_ns()}", "pane": pane_id, "message": message, "events": [],
                                 "wire": [], "done": False, "reply": None, "error": None, "alone": alone}
        await run_in_threadpool(self.book.add, state)

        def emit(event: dict[str, Any]) -> None:
            state["wire" if event.get("kind") == "wire" else "events"].append(event)

        async def keep_saving() -> None:
            while True:
                await anyio.sleep(SAVE_EVERY)
                try:
                    await run_in_threadpool(self.book.save, state)
                except Exception:  # noqa: BLE001 - the next save, or the last one, tries again
                    continue

        async with anyio.create_task_group() as tg:
            tg.start_soon(keep_saving)
            try:
                with anyio.fail_after(LONGEST_RUN):
                    result = await work(emit)
                state["reply"] = result.reply
            except TimeoutError:
                state["error"] = "This took too long, so it was stopped. Send the message again."
            except ModelBusy as exc:
                state["error"] = str(exc)
            except Exception as exc:  # noqa: BLE001 - shown in the pane
                state["error"] = f"{type(exc).__name__}: {exc}"
            tg.cancel_scope.cancel()
        state["done"] = True
        await run_in_threadpool(self.book.save, state, True)
        return state

    def state(self) -> dict[str, Any]:
        runs = self.book.all()
        alone = [r for r in runs if r["alone"]]
        return {"ok": True, "runs": [r for r in runs if not r["alone"]], "alone": alone[-1] if alone else None}

    def wire(self, key: str) -> list[dict[str, Any]] | None:
        return self.book.wire(key)

    def log_dir(self) -> Path:
        return self.log_copies

    def _logs(self) -> None:
        """Put the log of every run in the book on this copy's own disk, where the laptop's code reads it.
        Runs that are no longer in the book go."""
        for old in self.log_dir().glob("run-*.jsonl"):
            old.unlink()
        for state in self.book.all():
            if state["done"] and state["events"] and not state["alone"]:
                path = self.log_dir() / f"run-{state['events'][0]['run']}.jsonl"
                lines = [json.dumps(e, ensure_ascii=False, default=str) for e in state["events"]]
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def run_logs(self, limit: int = 30, since: str | None = None) -> list[dict[str, Any]]:
        self._logs()
        return super().run_logs(limit, since)

    def run_log(self, run_id: str) -> list[dict[str, Any]] | None:
        self._logs()
        return super().run_log(run_id)

    # -- pages ------------------------------------------------------------------

    def app(self) -> Starlette:
        portal = super().app()
        page = {route.path: route.endpoint for route in portal.routes}

        def reworded(path: str, name: str) -> Callable[[Request], Any]:
            async def show(request: Request) -> Response:
                got = await page[path](request)
                text = online(name or request.path_params["name"], bytes(got.body).decode())
                return Response(text, status_code=got.status_code, media_type=got.media_type,
                                headers={"Cache-Control": got.headers.get("cache-control", "no-store")})
            return show

        async def online_js(request: Request) -> Response:
            return Response((HERE / "online.js").read_text(encoding="utf-8"), media_type="text/javascript",
                            headers={"Cache-Control": "no-store"})

        async def customers(request: Request) -> Response:
            return Response(online("page.html", PAGE.read_text(encoding="utf-8")), media_type="text/html",
                            headers={"Cache-Control": "no-store"})

        async def architecture(request: Request) -> Response:
            return Response(ARCHITECTURE.read_text(encoding="utf-8"), media_type="text/html",
                            headers={"Cache-Control": "no-store"})

        async def state(request: Request) -> JSONResponse:
            return JSONResponse(await run_in_threadpool(self.state))

        async def run(request: Request) -> JSONResponse:
            body = await request.json()
            message, pane = str(body.get("message", "")).strip(), str(body.get("pane", ""))
            if not message:
                return JSONResponse({"ok": False, "message": "Type a message first."}, status_code=400)
            if pane not in {p["id"] for p in self.config["panes"]}:
                return JSONResponse({"ok": False, "message": "Unknown pane."}, status_code=404)
            return await answer(pane, message, lambda emit: self.runner._run(self.pane(pane), message, emit, None))

        async def without_memory(request: Request) -> JSONResponse:
            pane, message, go = self.start_alone()
            return await answer(pane, message, lambda emit: anyio.to_thread.run_sync(go, emit, abandon_on_cancel=True), alone=True)

        async def answer(pane: str, message: str, work: Any, alone: bool = False) -> JSONResponse:
            if not (self.has_model or os.environ.get("GEMINI_API_KEY")):
                return JSONResponse({"ok": False, "message": "The agents can't reply online yet: no Gemini key is set."}, status_code=409)
            runs = await run_in_threadpool(self.book.all)
            if any(r["pane"] == pane and r["alone"] == alone and not r["done"] for r in runs):
                return JSONResponse({"ok": False, "message": "This agent is still working on the last message."}, status_code=409)
            done = await self.run_here(pane, message, work, alone)
            return JSONResponse({"ok": True, "run": done["key"]})

        async def joiner(request: Request) -> JSONResponse:
            out = await self.control("POST", request.url.path)
            return JSONResponse(out, status_code=200 if out.get("ok") else 409)

        async def setup_state(request: Request) -> JSONResponse:
            return JSONResponse(await self.control("GET", "/api/state") | {"desktop": None, "companies": COMPANIES})

        async def set_up(request: Request) -> JSONResponse:
            out = await run_in_threadpool(self.onboarding.onboard)
            return JSONResponse(out, status_code=200 if out.get("ok") else 409)

        async def check(request: Request) -> JSONResponse:
            await run_in_threadpool(self.onboarding.refresh)
            return JSONResponse({"rows": await self.onboarding.check()})

        return Starlette(middleware=[Middleware(GZipMiddleware, minimum_size=2_000)], routes=[
            Route("/", customers),
            Route("/architecture", architecture),
            Route("/setup/state", setup_state),
            Route("/setup/onboard", set_up, methods=["POST"]),
            Route("/setup/check", check),
            Route("/ovenly", reworded("/", "console.html")),
            Route("/insights", reworded("/insights", "insights.html")),
            Route("/static/online.js", online_js),
            Route("/static/{name}", reworded("/static/{name}", "")),
            Route("/api/state", state),
            Route("/api/run", run, methods=["POST"]),
            Route("/api/without-memory", without_memory, methods=["POST"]),
            Route("/api/joiner", joiner, methods=["POST"]),
            Route("/api/joiner/first-calls", joiner, methods=["POST"]),
            Mount("/", portal),  # everything else, as on the laptop
        ])
