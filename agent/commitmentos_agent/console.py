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


class Console:
    def __init__(self, config: dict[str, Any], runner: Runner | None = None, model_factory: Any = None) -> None:
        self.config = config
        self.server_url = os.environ.get("COMMITMENTOS_URL", config["server_url"])
        self.model_factory = model_factory or (lambda: GeminiModel())
        self.runner = runner or Runner(self.server_url, self.model_factory, log_dir=os.environ.get("LOG_DIR", "logs"))
        self.runs: dict[str, dict[str, Any]] = {}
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

    async def reset(self, examples: bool = False) -> dict[str, Any]:
        """Ask the server to put the demo back to its start (needs ADMIN_TOKEN in .env)."""
        import httpx

        token = os.environ.get("ADMIN_TOKEN", "")
        if not token:
            return {"ok": False, "message": "Set ADMIN_TOKEN in .env, then restart the server and the console."}
        try:
            async with httpx.AsyncClient(timeout=30) as http:
                resp = await http.post(f"{self.server_base()}/admin/reset" + ("?examples=1" if examples else ""),
                                       headers={"Authorization": f"Bearer {token}"})
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"The server didn't answer the reset: {type(exc).__name__}"}

    def start_run(self, pane_id: str, message: str, model: Model | None = None) -> str:
        pane = self.pane(pane_id)
        with self._lock:
            self._seq += 1
            key = f"r{self._seq}"
            self.runs[key] = {"pane": pane_id, "events": [], "done": False, "reply": None, "error": None}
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

        threading.Thread(target=work, daemon=True).start()
        return key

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
                "scenarios": console.config.get("scenarios", []),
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
            Route("/insights", insights_page),
            Route("/static/{name}", static),
            Route("/api/memory", memory),
            Route("/api/insights", insights),
            Route("/api/runlog/{run_id}", runlog),
            Route("/api/runs/{key}", poll),
        ])
