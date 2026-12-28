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

from commitmentos_agent.demo import approval_decided, met
from commitmentos_agent.model import GeminiModel, Model, models_from_env
from commitmentos_agent.runner import ModelBusy, Pane, Runner


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    if path:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return json.loads(resources.files("commitmentos_agent").joinpath("panes.json").read_text(encoding="utf-8"))


class Console:
    def __init__(self, config: dict[str, Any], runner: Runner | None = None, model_factory: Any = None) -> None:
        self.config = config
        self.server_url = os.environ.get("COMMITMENTOS_URL", config["server_url"])
        self.model_factory = model_factory or (lambda: GeminiModel())
        self.runner = runner or Runner(self.server_url, self.model_factory, log_dir=os.environ.get("LOG_DIR", "logs"))
        self.runs: dict[str, dict[str, Any]] = {}
        self.history: list[str] = []  # run keys since the last reset, oldest first
        self.demo = self._blank_demo()
        # Heads signed in from this console, per browser session: {session: {person_id: head}}.
        # Each head keeps the server's own approver cookie, so deciding goes through the
        # server's approval rules exactly as on the Approvals page.
        self.heads: dict[str, dict[str, dict[str, Any]]] = {}
        self.http_client: Any = None  # tests pass an httpx.AsyncClient factory that talks to the server in-process
        self._lock = threading.Lock()
        self._seq = 0

    @staticmethod
    def _blank_demo() -> dict[str, Any]:
        return {"next": 0, "done": {}, "waiting": None, "running": None, "error": None}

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
        """Ask the server to put the demo back to its start (needs ADMIN_TOKEN in .env).

        Only Start at step 1, Restart demo and a direct POST /api/reset come here; loading
        or reloading the page never does."""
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

    def _get_now(self, path: str) -> dict[str, Any]:
        import httpx

        try:
            with httpx.Client(timeout=10) as http:
                return http.get(f"{self.server_base()}{path}").json()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"The server didn't answer: {type(exc).__name__}"}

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

    # The demo bar. Where it stands is kept here, not in the page, so a reload comes back
    # to the same step with the same runs, and never resets the shared memory.

    def demo_steps(self) -> list[dict[str, Any]]:
        return self.config.get("demo", [])

    def demo_next(self) -> dict[str, Any]:
        steps = self.demo_steps()
        with self._lock:
            d = self.demo
            i = d["next"]
            if d["running"] is not None:
                return {"ok": False, "message": "A step is already running."}
            if d["waiting"] is not None:
                return {"ok": False, "message": "This step is waiting on a head's answer."}
            if i >= len(steps):
                return {"ok": False, "message": "All the steps are done. Press Restart demo to run them again."}
            d["running"], d["error"] = i, None
        threading.Thread(target=self._run_step, args=(i,), daemon=True).start()
        return {"ok": True, "step": i}

    def _run_step(self, i: int) -> None:
        st = self.demo_steps()[i]
        try:
            if i == 0:
                out = self._reset_now()
                if not out.get("ok"):
                    with self._lock:
                        self.demo.update(running=None, error=out.get("message") or "The reset didn't work.")
                    return
                with self._lock:
                    self.demo = self._blank_demo() | {"running": 0}
            runs: dict[str, list[dict[str, Any]]] = {}
            failed = None
            for run in st["runs"]:
                key = self.start_run(run["pane"], run["message"], wait=True)
                state = self.runs[key]
                runs.setdefault(run["pane"], []).extend(state["events"])
                if state["error"]:
                    failed = (self.pane(run["pane"]).title, state["error"])
                    break
            memory = self._get_now("/data/customer/cust-nimbus")
            insights = self._get_now("/data/insights") if any("insights_stopped" in x for x in st["expect"]) else None
            results = [met(x, runs, memory, insights) for x in st["expect"]]
            with self._lock:
                self.demo["done"][str(i)] = {"results": results, "allMet": all(results)}
                if failed:
                    # Stay on this step, so Next runs it again once the model answers.
                    self.demo["error"] = f"The {failed[0]} didn't finish: {failed[1]} Press Next to run this step again."
                    return
                self.demo["next"] = i + 1
                if st.get("approval"):
                    self.demo["waiting"] = i
        except Exception as exc:  # noqa: BLE001 - shown on the step card
            with self._lock:
                self.demo["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            with self._lock:
                self.demo["running"] = None

    def demo_restart(self) -> dict[str, Any]:
        with self._lock:
            if self.demo["running"] is not None:
                return {"ok": False, "message": "Wait for the running step to finish."}
        out = self._reset_now()
        if out.get("ok"):
            with self._lock:
                self.demo = self._blank_demo()
        return out

    def demo_skip(self) -> dict[str, Any]:
        with self._lock:
            w = self.demo["waiting"]
            if w is not None:
                self.demo["done"][str(w)]["approved"] = False
                self.demo["waiting"] = None
        return {"ok": True}

    def check_approval(self) -> None:
        """Move on once the head of the waiting step has answered."""
        w = self.demo["waiting"]
        if w is None:
            return
        approval = self.demo_steps()[w]["approval"]
        if approval_decided(approval, self._get_now("/data/customer/cust-nimbus")):
            with self._lock:
                if self.demo["waiting"] == w:
                    self.demo["done"][str(w)]["approved"] = True
                    self.demo["waiting"] = None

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
        import anyio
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
            err = out.get("error") or {}
            if err.get("error_code") == "SIGN_IN_REQUIRED":  # the server restarted: sign in again
                with self._lock:
                    self.heads.get(session, {}).pop(approver, None)
            return {"ok": False, "message": err.get("message") or "That didn't go through."}
        await anyio.to_thread.run_sync(self.check_approval)
        return {"ok": True, "result": out}

    def state(self) -> dict[str, Any]:
        with self._lock:
            runs = [dict(self.runs[k], events=list(self.runs[k]["events"])) for k in self.history if k in self.runs]
            return {"ok": True, "demo": json.loads(json.dumps(self.demo)), "runs": runs}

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

    def run_logs(self, limit: int = 30) -> list[dict[str, Any]]:
        """The newest runs from logs/, newest first, each summed up for the insights page."""
        from commitmentos_agent.timings import summarize

        out = []
        for path in sorted(self.log_dir().glob("run-*.jsonl"))[-limit:][::-1]:
            try:
                events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            except (OSError, json.JSONDecodeError):
                continue
            if not events:
                continue
            row = summarize(path)
            first, last = events[0], events[-1]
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
                "demo": console.config.get("demo", []),
            })

        async def static(request: Request) -> Response:
            name = request.path_params["name"]
            types = {"js": "text/javascript", "css": "text/css"}
            ext = name.rsplit(".", 1)[-1]
            if ext not in types or "/" in name or name.startswith("."):
                return Response(status_code=404)
            file = resources.files("commitmentos_agent").joinpath(f"static/{name}")
            if not file.is_file():
                return Response(status_code=404)
            return Response(file.read_text(encoding="utf-8"), media_type=types[ext], headers={"Cache-Control": "no-store"})

        async def insights_page(request: Request) -> HTMLResponse:
            page = resources.files("commitmentos_agent").joinpath("static/insights.html").read_text(encoding="utf-8")
            return HTMLResponse(page)

        async def memory(request: Request) -> JSONResponse:
            subject = request.query_params.get("subject", "cust-nimbus")
            if not subject.replace("-", "").isalnum():
                return JSONResponse({"ok": False}, status_code=400)
            return JSONResponse(await console.server_json(f"/data/customer/{subject}"))

        async def insights(request: Request) -> JSONResponse:
            data = await console.server_json("/data/insights")
            data["runs"] = console.run_logs()
            return JSONResponse(data)

        async def runlog(request: Request) -> JSONResponse:
            events = console.run_log(request.path_params["run_id"])
            if events is None:
                return JSONResponse({"ok": False, "message": "No such run."}, status_code=404)
            return JSONResponse({"ok": True, "events": events})

        async def reset(request: Request) -> JSONResponse:
            out = await console.reset(examples=request.query_params.get("examples") == "1")
            if out.get("ok"):
                console.demo = console._blank_demo()
            return JSONResponse(out, status_code=200 if out.get("ok") else 400)

        async def state(request: Request) -> JSONResponse:
            import anyio

            await anyio.to_thread.run_sync(console.check_approval)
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

        async def demo_action(request: Request) -> JSONResponse:
            import anyio

            act = {"next": console.demo_next, "restart": console.demo_restart, "skip": console.demo_skip}.get(
                request.path_params["action"])
            if act is None:
                return JSONResponse({"ok": False}, status_code=404)
            out = await anyio.to_thread.run_sync(act)
            return JSONResponse(out, status_code=200 if out.get("ok") else 409)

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
            Route("/api/demo/{action}", demo_action, methods=["POST"]),
            Route("/insights", insights_page),
            Route("/static/{name}", static),
            Route("/api/memory", memory),
            Route("/api/insights", insights),
            Route("/api/runlog/{run_id}", runlog),
            Route("/api/runs/{key}", poll),
        ])
