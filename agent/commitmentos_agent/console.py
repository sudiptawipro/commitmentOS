"""The agent console: a small web page with one pane per agent.

A pane is started by typing as its person, or by a seeded event button such as
"Invoice 881 is overdue". Each run uses that pane's own token, so the server
knows which agent is calling.
"""

from __future__ import annotations

import json
import os
import threading
from importlib import resources
from pathlib import Path
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from commitmentos_agent.model import GeminiModel, Model, models_from_env
from commitmentos_agent.runner import ModelBusy, Pane, Runner


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    if path:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return json.loads(resources.files("commitmentos_agent").joinpath("panes.json").read_text(encoding="utf-8"))


def approval_notes(memory: dict[str, Any]) -> list[dict[str, Any]]:
    """A plain line for the asking agent's chat each time a head answers one of its requests.

    The console shows it in that team's chat, so the person sees the answer where they asked."""
    names = memory.get("names") or {}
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
        elif action == "account_hold":
            text = (f"The {head} approved putting Nimbus on hold, even though it goes against \"{what}\"."
                    if status == "approved" else f"The {head} declined the hold, so \"{what}\" stays as it is.")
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


class Console:
    def __init__(self, config: dict[str, Any], runner: Runner | None = None, model_factory: Any = None) -> None:
        self.config = config
        self.server_url = os.environ.get("COMMITMENTOS_URL", config["server_url"])
        self.model_factory = model_factory or (lambda: GeminiModel())
        self.runner = runner or Runner(self.server_url, self.model_factory, log_dir=os.environ.get("LOG_DIR", "logs"))
        self.runs: dict[str, dict[str, Any]] = {}
        self.history: list[str] = []  # run keys since the last reset, oldest first
        # Heads signed in from this console, per browser session: {session: {person_id: head}}.
        # Each head keeps the server's own approver cookie, so deciding goes through the
        # server's approval rules exactly as on the Approvals page.
        self.heads: dict[str, dict[str, dict[str, Any]]] = {}
        self.http_client: Any = None  # tests pass an httpx.AsyncClient factory that talks to the server in-process
        self._lock = threading.Lock()
        self._seq = 0


    def pane(self, pane_id: str) -> Pane:
        spec = next((p for p in self.config["panes"] if p["id"] == pane_id), None)
        if spec is None:
            raise KeyError(pane_id)
        tools = tuple(spec["tools"]) if spec.get("tools") else None
        return Pane(spec["id"], spec["title"], os.environ.get(spec["token_env"], ""), spec.get("started_by", ""), tools)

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
                self.history = []
        return out

    async def reset(self, examples: bool = False) -> dict[str, Any]:
        import anyio

        return await anyio.to_thread.run_sync(lambda: self._reset_now(examples))

    def start_run(self, pane_id: str, message: str, model: Model | None = None, wait: bool = False) -> str:
        """Start one agent run. Every run is kept here, so a reloaded page shows it again."""
        pane = self.pane(pane_id)
        with self._lock:
            self._seq += 1
            key = f"r{self._seq}"
            self.runs[key] = {"key": key, "pane": pane_id, "message": message, "events": [], "done": False,
                              "reply": None, "error": None}
            self.history.append(key)
        state = self.runs[key]

        def emit(event: dict[str, Any]) -> None:
            with self._lock:
                state["events"].append(event)

        def work() -> None:
            try:
                result = self.runner.run(pane, message, emit=emit, model=model)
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

    async def head_sign_in(self, session: str, token: str) -> dict[str, Any]:
        import httpx

        try:
            async with (self.http_client or httpx.AsyncClient)(timeout=10) as http:
                resp = await http.post(f"{self.server_base()}/approvals/sign-in", json={"token": token})
            out = resp.json()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"The server didn't answer: {type(exc).__name__}"}
        cookie = resp.cookies.get("cos_approver")
        if not out.get("ok") or not cookie or not out.get("approver"):
            err = out.get("error") or {}
            return {"ok": False, "message": err.get("message") or out.get("message") or "That token didn't sign in."}
        head = out["approver"] | {"cookie": cookie}
        with self._lock:
            self.heads.setdefault(session, {})[head["id"]] = head
        return {"ok": True, "head": {k: v for k, v in head.items() if k != "cookie"}}

    def signed_in_heads(self, session: str) -> list[dict[str, Any]]:
        with self._lock:
            return [{k: v for k, v in h.items() if k != "cookie"} for h in self.heads.get(session, {}).values()]

    def head_sign_out(self, session: str) -> None:
        with self._lock:
            self.heads.pop(session, None)

    async def decide(self, session: str, approval_id: str, approver: str, decision: str, note: str = "") -> dict[str, Any]:
        import httpx

        head = self.heads.get(session, {}).get(approver)
        if head is None:
            return {"ok": False, "message": "Sign in as this head first."}
        if not approval_id.replace("_", "").replace("-", "").isalnum():
            return {"ok": False, "message": "Unknown approval."}
        try:
            async with (self.http_client or httpx.AsyncClient)(timeout=15, cookies={"cos_approver": head["cookie"]}) as http:
                resp = await http.post(f"{self.server_base()}/approvals/{approval_id}/decide",
                                       json={"decision": decision, "note": note})
            out = resp.json()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"The server didn't answer: {type(exc).__name__}"}
        if out.get("ok") is False:
            err = out.get("error") or out
            if err.get("error_code") == "SIGN_IN_REQUIRED":  # the server restarted: sign in again
                with self._lock:
                    self.heads.get(session, {}).pop(approver, None)
                return {"ok": False, "message": "The server restarted, so please sign in again."}
            return {"ok": False, "message": err.get("message") or "That didn't go through."}
        return {"ok": True, "result": out}

    def state(self) -> dict[str, Any]:
        with self._lock:
            runs = [dict(self.runs[k], events=list(self.runs[k]["events"])) for k in self.history if k in self.runs]
            return {"ok": True, "runs": runs}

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
                "company": console.config.get("company", {}),
                "customer": console.config.get("customer", {}),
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
            subject = request.query_params.get("subject", "cust-nimbus")
            if not subject.replace("-", "").isalnum():
                return JSONResponse({"ok": False}, status_code=400)
            data = await console.server_json(f"/data/customer/{subject}")
            if data.get("ok"):
                data["notes"] = approval_notes(data)
                data["waiting_on"] = waiting_on(data)
            return JSONResponse(data)

        async def insights(request: Request) -> JSONResponse:
            data = await console.server_json("/data/insights")
            data["runs"] = console.run_logs(since=data.get("since"))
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

        def session_of(request: Request) -> str:
            sid = request.cookies.get("cos_console", "")
            return sid if sid.replace("-", "").replace("_", "").isalnum() else ""

        def with_session(request: Request, resp: JSONResponse) -> JSONResponse:
            if not session_of(request):
                import secrets

                resp.set_cookie("cos_console", secrets.token_urlsafe(18), httponly=True, samesite="strict")
            return resp

        async def heads(request: Request) -> JSONResponse:
            return with_session(request, JSONResponse({"ok": True, "heads": console.signed_in_heads(session_of(request))}))

        async def heads_sign_in(request: Request) -> JSONResponse:
            import secrets

            body = await request.json()
            sid = session_of(request) or secrets.token_urlsafe(18)
            out = await console.head_sign_in(sid, str(body.get("token", "")))
            resp = JSONResponse(out, status_code=200 if out.get("ok") else 400)
            if not session_of(request):
                resp.set_cookie("cos_console", sid, httponly=True, samesite="strict")
            return resp

        async def heads_sign_out(request: Request) -> JSONResponse:
            console.head_sign_out(session_of(request))
            return JSONResponse({"ok": True})

        async def decide(request: Request) -> JSONResponse:
            body = await request.json()
            out = await console.decide(session_of(request), request.path_params["approval_id"],
                                       str(body.get("approver", "")), str(body.get("decision", "")),
                                       str(body.get("note", "") or ""))
            return JSONResponse(out, status_code=200 if out.get("ok") else 400)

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

        async def poll(request: Request) -> JSONResponse:
            state = console.runs.get(request.path_params["key"])
            if state is None:
                return JSONResponse({"ok": False}, status_code=404)
            after = int(request.query_params.get("after", "0"))
            with console._lock:
                events = state["events"][after:]
            return JSONResponse({"ok": True, "events": events, "done": state["done"], "reply": state["reply"],
                                 "error": state["error"]})

        return Starlette(routes=[
            Route("/", index),
            Route("/api/config", config),
            Route("/api/run", run, methods=["POST"]),
            Route("/api/reset", reset, methods=["POST"]),
            Route("/api/state", state),
            Route("/api/heads", heads),
            Route("/api/heads/sign-in", heads_sign_in, methods=["POST"]),
            Route("/api/heads/sign-out", heads_sign_out, methods=["POST"]),
            Route("/api/approvals/{approval_id}/decide", decide, methods=["POST"]),
            Route("/insights", insights_page),
            Route("/static/{name}", static),
            Route("/api/memory", memory),
            Route("/api/insights", insights),
            Route("/api/policy", policy),
            Route("/api/runlog/{run_id}", runlog),
            Route("/api/runs/{key}", poll),
        ])
