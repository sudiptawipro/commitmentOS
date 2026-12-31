"""The agent console: a small web page with one pane per agent.

A pane is started by typing as its person, or by a seeded event button such as
"Invoice 881 is overdue". Each run uses that pane's own token, so the server
knows which agent is calling.
"""

from __future__ import annotations

import copy
import json
import os
import threading
from dataclasses import replace
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from commitmentos_agent.model import GeminiModel, Model, models_from_env
from commitmentos_agent.runner import MEMORY_TOOLS, ModelBusy, Pane, Runner


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    if path:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return json.loads(resources.files("commitmentos_agent").joinpath("panes.json").read_text(encoding="utf-8"))


# How a request to cross another team's plan reads. A panes file for another company brings its own under "actions".
ACTIONS = {"account_hold": {"ask": "Put Nimbus on hold", "doing": "putting Nimbus on hold", "noun": "the hold"}}


def approval_notes(memory: dict[str, Any], actions: dict[str, dict[str, str]] | None = None) -> list[dict[str, Any]]:
    """A plain line for the asking agent's chat each time a head answers one of its requests.

    The console shows it in that team's chat, so the person sees the answer where they asked."""
    names = memory.get("names") or {}
    actions = ACTIONS if actions is None else actions
    notes = []
    for a in memory.get("approvals") or []:
        status = a.get("status")
        if status not in ("approved", "declined", "expired") or not a.get("requested_by"):
            continue
        head = a.get("approver_name") or names.get(a.get("approver") or "", "The head")
        what = ((a.get("target") or {}).get("what") or "the request").rstrip(".")
        action = a.get("action")
        if status == "expired":
            text = f"The request to the {head} about \"{what}\" lapsed, because the item changed before they answered."
        elif action == "agree":
            text = (f"The {head} approved \"{what}\". It's in force now, and every agent sees it."
                    if status == "approved" else f"The {head} declined \"{what}\", so it won't happen.")
        elif action in actions:
            words = actions[action]
            text = (f"The {head} approved {words['doing']}, even though it goes against \"{what}\"."
                    if status == "approved" else f"The {head} declined {words['noun']}, so \"{what}\" stays as it is.")
        else:
            verb = (action or "the request").replace("_", " ")
            text = f"The {head} {status} the request to {verb} \"{what}\"."
        if a.get("head_note"):
            text += f" Their note: {a['head_note']}"
        notes.append({"agent": a["requested_by"], "at": a.get("decided_at"), "status": status, "text": text})
    notes.sort(key=lambda n: n.get("at") or "")
    return notes


def waiting_on(memory: dict[str, Any]) -> dict[str, list[str]]:
    """For each agent, the heads its requests still wait on. Empty once they've answered,
    so a team's chat stops saying "waiting" the moment the head decides."""
    out: dict[str, list[str]] = {}
    for a in memory.get("approvals") or []:
        if a.get("status") == "pending" and a.get("requested_by"):
            out.setdefault(a["requested_by"], []).append(a.get("approver_name") or "head")
    return out


def mask(token: str) -> str:
    """Enough of a token to tell two apart, and no more. The laptop's demo values (sales-123) are in the README,
    so they show as they are, the same as on the setup page."""
    if len(token) < 24 and token.endswith("-123"):
        return token
    return "" if not token else "••••••••" + (token[-4:] if len(token) >= 24 else "")


def screens_url(config: dict[str, Any], server_url: str) -> str:
    """The screens' address, on the server the console really talks to. COMMITMENTOS_URL can move that one,
    and a head's card must never open against another server. localhost keeps the heads' sign-in cookies."""
    url, server = urlsplit(config.get("screens_url") or ""), urlsplit(server_url)
    if server_url == config["server_url"]:
        return url.geturl()
    host = server.netloc.replace("127.0.0.1", "localhost")
    return urlunsplit((server.scheme, host, url.path, url.query, ""))


class Console:
    def __init__(self, config: dict[str, Any], runner: Runner | None = None, model_factory: Any = None) -> None:
        self.config = config
        self.server_url = os.environ.get("COMMITMENTOS_URL", config["server_url"])
        self.config = {**config, "screens_url": screens_url(config, self.server_url)}
        self.model_factory = model_factory or (lambda: GeminiModel())
        self.runner = runner or Runner(self.server_url, self.model_factory, log_dir=os.environ.get("LOG_DIR", "logs"))
        self.runs: dict[str, dict[str, Any]] = {}
        self.history: list[str] = []  # run keys since the last reset, oldest first
        self.alone: str | None = None  # the latest "without shared memory" run, never part of the week
        # The latest tool search comparison: a run key for "off" and "on". Never part of the week either.
        self.searches: dict[str, str] = {}
        self.comparing = False
        # Set by `uv run onboard`, which starts this console: where to ask for a new agent's token.
        self.control_url = os.environ.get("COMMITMENTOS_CONTROL_URL", "").rstrip("/")
        self.control_client: Any = None  # tests pass a client factory that talks to the control plane in-process
        self._lock = threading.Lock()
        self._seq = 0


    def pane(self, pane_id: str) -> Pane:
        spec = next((p for p in self.config["panes"] if p["id"] == pane_id), None)
        if spec is None:
            raise KeyError(pane_id)
        tools = tuple(spec["tools"]) if spec.get("tools") else None
        return Pane(spec["id"], spec["title"], os.environ.get(spec["token_env"], ""), spec.get("started_by", ""), tools,
                    system="\n".join(self.config.get("system") or []))

    def server_base(self) -> str:
        url = self.server_url.rstrip("/")
        return url[: -len("/mcp")] if url.endswith("/mcp") else url

    def _reset_now(self, examples: bool = False) -> dict[str, Any]:
        """Ask the server for a blank shared memory (needs ADMIN_TOKEN in .env).

        Only the console's Start over button (POST /api/reset) comes here; loading or
        reloading the page never does."""
        import httpx

        token = os.environ.get("ADMIN_TOKEN", "")
        if not token:
            return {"ok": False, "message": "Set ADMIN_TOKEN in .env, then restart the server and the console."}
        try:
            with httpx.Client(timeout=30) as http:
                resp = http.post(f"{self.server_base()}/admin/reset" + ("?examples=1" if examples else ""),
                                 headers={"Authorization": f"Bearer {token}"})
            out = resp.json()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"The server didn't answer the reset: {type(exc).__name__}"}
        if out.get("ok"):
            with self._lock:
                self.history, self.alone, self.searches = [], None, {}
        return out

    async def reset(self, examples: bool = False) -> dict[str, Any]:
        import anyio

        return await anyio.to_thread.run_sync(lambda: self._reset_now(examples))

    def start_run(self, pane_id: str, message: str, model: Model | None = None, wait: bool = False) -> str:
        """Start one agent run. Every run is kept here, so a reloaded page shows it again."""
        pane = self.pane(pane_id)
        return self._start(pane_id, message, lambda emit: self.runner.run(pane, message, emit=emit, model=model), wait)

    def start_alone(self, model: Model | None = None, wait: bool = False) -> str:
        """The week's own invoice message, sent to the same agent without its memory tools.

        A real run of the same model. It works on a spare copy of the records, so the invoice it sends
        never reaches the week, and it is kept out of the chats and out of Insights."""
        from commitmentos_accounts.spare import spare_records

        spec = self.config["without_memory"]
        pane = self.pane(spec["pane"])
        message = next(r["message"] for b in self.config["beats"] for r in b["runs"] if r["pane"] == pane.id)
        token_env = next(p["token_env"] for p in self.config["panes"] if p["id"] == pane.id)
        tools = tuple(t for t in pane.tools or () if t not in MEMORY_TOOLS)

        def go(emit: Any) -> Any:
            with spare_records(token_env) as (url, token):
                runner = Runner(url, self.model_factory, log_dir=self.log_dir() / "without-memory")
                return runner.run(replace(pane, token=token, tools=tools, alone=True), message, emit=emit, model=model)

        return self._start(pane.id, message, go, wait, alone=True)

    def start_search_pair(self, make_model: Any = None, wait: bool = False) -> bool:
        """One read-only question, first with every tool listed, then with tool search on.

        False if a comparison is already running. The auditor asks it, so it can't change anything."""
        with self._lock:
            if self.comparing:
                return False
            self.comparing, self.searches = True, {}
        spec = self.config["tool_search"]
        pane = self.pane(spec["pane"])

        def both() -> None:
            try:
                for which in ("off", "on"):
                    runner = copy.copy(self.runner)
                    runner.tool_search, runner.log_dir = which == "on", self.log_dir() / "tool-search"
                    model = make_model() if make_model else None
                    self._start(pane.id, spec["message"], wait=True, keep=which,
                                go=lambda emit, r=runner, m=model: r.run(pane, spec["message"], emit=emit, model=m))
            finally:
                self.comparing = False

        if wait:
            both()
        else:
            threading.Thread(target=both, daemon=True).start()
        return True

    def _start(self, pane_id: str, message: str, go: Any, wait: bool, alone: bool = False, keep: str = "") -> str:
        with self._lock:
            self._seq += 1
            key = f"r{self._seq}"
            self.runs[key] = {"key": key, "pane": pane_id, "message": message, "events": [], "wire": [], "done": False,
                              "reply": None, "error": None}
            if keep:
                self.searches[keep] = key
            elif alone:
                self.alone = key
            else:
                self.history.append(key)
        state = self.runs[key]

        def emit(event: dict[str, Any]) -> None:
            with self._lock:
                # The raw MCP messages are kept apart: only Under the hood asks for them, one run at a time.
                state["wire" if event.get("kind") == "wire" else "events"].append(event)

        def work() -> None:
            try:
                result = go(emit)
                state["reply"] = result.reply
                state["log"] = result.log_path
            except ModelBusy as exc:
                state["error"] = str(exc)
            except Exception as exc:  # noqa: BLE001 - shown in the pane
                state["error"] = f"{type(exc).__name__}: {exc}"
            finally:
                state["done"] = True

        if wait:
            work()
        else:
            threading.Thread(target=work, daemon=True).start()
        return key

    def state(self) -> dict[str, Any]:
        with self._lock:
            def view(key: str) -> dict[str, Any]:
                return {k: v for k, v in dict(self.runs[key], events=list(self.runs[key]["events"])).items() if k != "wire"}

            return {"ok": True, "runs": [view(key) for key in self.history if key in self.runs],
                    "alone": view(self.alone) if self.alone else None,
                    "tool_search": {k: view(key) for k, key in self.searches.items()} | {"running": self.comparing}}

    async def server_json(self, path: str) -> dict[str, Any]:
        """Read one of the server's read-only views (/data/...)."""
        import httpx

        try:
            async with httpx.AsyncClient(timeout=10) as http:
                resp = await http.get(f"{self.server_base()}{path}")
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"The server didn't answer: {type(exc).__name__}"}

    def log_dir(self) -> Path:
        return Path(getattr(self.runner, "log_dir", "logs"))

    def run_logs(self, limit: int = 30, since: str | None = None) -> list[dict[str, Any]]:
        """The newest runs from logs/, newest first, each summed up for the insights page.

        since is when the shared memory last started (the server's last reset): runs from
        before it are left out, so Insights never shows a run the memory no longer holds."""
        from datetime import datetime

        from commitmentos_agent.timings import summarize

        start = None
        if since:
            try:
                start = datetime.fromisoformat(since)
            except ValueError:
                start = None
        out = []
        for path in sorted(self.log_dir().glob("run-*.jsonl"))[-limit:][::-1]:
            try:
                events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            except (OSError, json.JSONDecodeError):
                continue
            if not events:
                continue
            first, last = events[0], events[-1]
            if start is not None:
                try:
                    began = datetime.fromisoformat(first.get("t", "")).astimezone()
                except ValueError:
                    continue
                if began < start:
                    continue
            row = summarize(path)
            refused = [e["result"]["error"]["error_code"] for e in events if e.get("kind") == "tool_result"
                       and (e.get("result") or {}).get("ok") is False and (e["result"].get("error") or {}).get("error_code")]
            out.append({"run": first.get("run"), "pane": first.get("pane"), "at": first.get("t"),
                        "message": first.get("message"), "reply": last.get("reply") if last.get("kind") == "final" else None,
                        "finished": row["finished"], "refused": refused, "total_s": row["total_s"],
                        "tool_calls": row["tool_calls"], "model_calls": row["model_calls"]})
        return out

    def run_log(self, run_id: str) -> list[dict[str, Any]] | None:
        if not run_id.replace("-", "").isalnum():
            return None
        path = self.log_dir() / f"run-{run_id}.jsonl"
        if not path.exists():
            return None
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def wire(self, key: str) -> list[dict[str, Any]] | None:
        with self._lock:
            return list(self.runs[key]["wire"]) if key in self.runs else None

    async def agents(self) -> dict[str, Any]:
        """Who connects to this company's memory: each agent as the server names it from its own token."""
        import anyio

        rows: list[dict[str, Any]] = [{} for _ in self.config["panes"]]

        async def one(i: int, spec: dict[str, Any]) -> None:
            token = os.environ.get(spec["token_env"], "")
            who = await self.whoami(token) if token else {"ok": False, "error": {"message": "It has no token in .env"}}
            rows[i] = {"id": spec["id"], "name": spec["title"], "person": spec["person"], "team": spec["team_name"],
                       "token": mask(token), "connected": bool(who.get("ok")), "rights": who.get("rights") or [],
                       "may_write": bool(who.get("may_write")), "problem": (who.get("error") or {}).get("message"), "limits": spec.get("limits")}

        async with anyio.create_task_group() as tg:
            for i, spec in enumerate(self.config["panes"]):
                tg.start_soon(one, i, spec)
        control = await self.control("GET", "/api/state") if self.control_url else {}
        return {"ok": True, "company": (self.config.get("company") or {}).get("name", "Ovenly"),
                "ask_aside": self.config.get("ask_aside"), "agents": rows, "server_url": self.server_url, "joiner": control.get("joiner"),
                "desktop": control.get("desktop")}

    async def control(self, method: str, path: str) -> dict[str, Any]:
        """Ask the CommitmentOS side, which started the server and can let one more agent in."""
        import httpx

        if not self.control_url:
            return {"ok": False, "message": "Start with `uv run onboard` to let a new agent join from this page."}
        try:
            async with (self.control_client or httpx.AsyncClient)(timeout=60) as http:
                return (await http.request(method, f"{self.control_url}{path}")).json()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"CommitmentOS didn't answer: {type(exc).__name__}"}

    async def whoami(self, token: str) -> dict[str, Any]:
        try:
            async with Client(StreamableHttpTransport(self.server_url, headers={"Authorization": f"Bearer {token}"})) as c:
                r = await c.call_tool("whoami", {}, raise_on_error=False)
                return r.structured_content or {}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": {"message": f"server not reachable: {type(exc).__name__}"}}

    def app(self) -> Starlette:
        console = self

        async def index(request: Request) -> HTMLResponse:
            page = resources.files("commitmentos_agent").joinpath("static/console.html").read_text(encoding="utf-8")
            return HTMLResponse(page)

        async def config(request: Request) -> JSONResponse:
            panes = []
            for spec in console.config["panes"]:
                token = os.environ.get(spec["token_env"], "")
                who = await console.whoami(token) if token else {"ok": False, "error": {"message": f"{spec['token_env']} is not set in .env"}}
                panes.append({k: v for k, v in spec.items() if k != "token_env"} | {"whoami": who})
            main_model, backup_model = models_from_env()
            model_ready = bool((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")) and main_model)
            return JSONResponse({
                "panes": panes,
                "screens_url": console.config.get("screens_url"),
                "approvals_url": console.config.get("approvals_url"),
                "model": main_model,
                "backup_model": backup_model,
                "model_ready": model_ready,
                "opening": console.config.get("opening"),
                "beats": console.config.get("beats", []),
                "without_memory": console.config.get("without_memory"),
                "tool_search": console.config.get("tool_search"),
                "company": console.config.get("company", {}),
                "customer": console.config.get("customer", {}),
                "actions": console.config.get("actions", ACTIONS),
                "names": console.config.get("names"),
                "backs": console.config.get("backs"),
                "ask_aside": console.config.get("ask_aside"),
            })

        async def static(request: Request) -> Response:
            name = request.path_params["name"]
            types = {"js": "text/javascript", "css": "text/css", "svg": "image/svg+xml"}
            ext = name.rsplit(".", 1)[-1]
            if ext not in types or "/" in name or name.startswith("."):
                return Response(status_code=404)
            file = resources.files("commitmentos_agent").joinpath(f"static/{name}")
            if not file.is_file():
                return Response(status_code=404)
            cache = "max-age=3600" if ext == "svg" else "no-store"
            return Response(file.read_text(encoding="utf-8"), media_type=types[ext], headers={"Cache-Control": cache})

        async def insights_page(request: Request) -> HTMLResponse:
            page = resources.files("commitmentos_agent").joinpath("static/insights.html").read_text(encoding="utf-8")
            return HTMLResponse(page)

        async def memory(request: Request) -> JSONResponse:
            subject = request.query_params.get("subject") or (console.config.get("customer") or {}).get("id", "cust-nimbus")
            if not subject.replace("-", "").isalnum():
                return JSONResponse({"ok": False}, status_code=400)
            data = await console.server_json(f"/data/customer/{subject}")
            if data.get("ok"):
                data["notes"] = approval_notes(data, console.config.get("actions"))
                data["waiting_on"] = waiting_on(data)
            return JSONResponse(data)

        async def insights(request: Request) -> JSONResponse:
            data = await console.server_json("/data/insights")
            data["runs"] = console.run_logs(since=data.get("since"))
            data["panes"] = {p["id"]: {"title": p["title"], "team": p.get("team", "")} for p in console.config["panes"]}
            return JSONResponse(data)

        async def policy(request: Request) -> JSONResponse:
            return JSONResponse(await console.server_json("/data/policy"))

        async def runlog(request: Request) -> JSONResponse:
            events = console.run_log(request.path_params["run_id"])
            if events is None:
                return JSONResponse({"ok": False, "message": "No such run."}, status_code=404)
            return JSONResponse({"ok": True, "events": events})

        async def reset(request: Request) -> JSONResponse:
            out = await console.reset(examples=request.query_params.get("examples") == "1")
            return JSONResponse(out, status_code=200 if out.get("ok") else 400)

        async def state(request: Request) -> JSONResponse:
            return JSONResponse(console.state())

        async def run(request: Request) -> JSONResponse:
            body = await request.json()
            message = str(body.get("message", "")).strip()
            if not message:
                return JSONResponse({"ok": False, "message": "Type a message first."}, status_code=400)
            try:
                key = console.start_run(str(body.get("pane", "")), message)
            except KeyError:
                return JSONResponse({"ok": False, "message": "Unknown pane."}, status_code=404)
            return JSONResponse({"ok": True, "run": key})

        async def alone(request: Request) -> JSONResponse:
            if not console.config.get("without_memory"):
                return JSONResponse({"ok": False, "message": "This portal has no such comparison."}, status_code=404)
            running = console.runs.get(console.alone or "")
            if running and not running["done"]:
                return JSONResponse({"ok": False, "message": "It is already running."}, status_code=409)
            return JSONResponse({"ok": True, "run": console.start_alone()})

        async def tool_search(request: Request) -> JSONResponse:
            if not console.config.get("tool_search"):
                return JSONResponse({"ok": False, "message": "This portal has no such comparison."}, status_code=404)
            if not console.start_search_pair():
                return JSONResponse({"ok": False, "message": "It is already running."}, status_code=409)
            return JSONResponse({"ok": True})

        async def poll(request: Request) -> JSONResponse:
            state = console.runs.get(request.path_params["key"])
            if state is None:
                return JSONResponse({"ok": False}, status_code=404)
            after = int(request.query_params.get("after", "0"))
            with console._lock:
                events = state["events"][after:]
            return JSONResponse({"ok": True, "events": events, "done": state["done"], "reply": state["reply"],
                                 "error": state["error"]})

        async def wire(request: Request) -> JSONResponse:
            messages = console.wire(request.path_params["key"])
            if messages is None:
                return JSONResponse({"ok": False, "message": "No such run."}, status_code=404)
            return JSONResponse({"ok": True, "messages": messages})

        async def agents(request: Request) -> JSONResponse:
            return JSONResponse(await console.agents())

        def from_this_page(request: Request) -> bool:
            """A new token is made and shown only to this page, opened on this machine."""
            host = request.headers.get("host", "")
            origin = request.headers.get("origin", "")
            return host.split(":")[0] in ("127.0.0.1", "localhost") and origin.split("://", 1)[-1] in ("", host)

        async def joiner(request: Request) -> JSONResponse:
            if not from_this_page(request):
                return JSONResponse({"ok": False, "message": "This page may not do that."}, status_code=403)
            path = "/api/joiner/first-calls" if request.url.path.endswith("/first-calls") else "/api/joiner"
            out = await console.control("POST", path)
            return JSONResponse(out, status_code=200 if out.get("ok") else 409)

        return Starlette(routes=[
            Route("/", index),
            Route("/api/config", config),
            Route("/api/run", run, methods=["POST"]),
            Route("/api/without-memory", alone, methods=["POST"]),
            Route("/api/tool-search", tool_search, methods=["POST"]),
            Route("/api/reset", reset, methods=["POST"]),
            Route("/api/state", state),
            Route("/insights", insights_page),
            Route("/static/{name}", static),
            Route("/api/memory", memory),
            Route("/api/insights", insights),
            Route("/api/policy", policy),
            Route("/api/runlog/{run_id}", runlog),
            Route("/api/runs/{key}", poll),
            Route("/api/wire/{key}", wire),
            Route("/api/agents", agents),
            Route("/api/joiner", joiner, methods=["POST"]),
            Route("/api/joiner/first-calls", joiner, methods=["POST"]),
        ])
