"""The onboarding page and its three routes. Local only: it binds to 127.0.0.1."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

import anyio
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from commitmentos_controlplane.onboard import Onboarding

PAGE = Path(__file__).with_name("page.html")


def desktop_block() -> dict[str, Any]:
    from commitmentos_accounts.connect import desktop_config

    return desktop_config("auditor")


def build_app(onboarding: Onboarding | None = None) -> Starlette:
    ob = onboarding or Onboarding()

    async def page(request: Request) -> HTMLResponse:
        return HTMLResponse(PAGE.read_text())

    async def state(request: Request) -> JSONResponse:
        return JSONResponse(ob.state() | {"desktop": desktop_block()})

    async def onboard(request: Request) -> JSONResponse:
        # Starting processes and waiting for ports blocks, so it runs off the event loop.
        result = await anyio.to_thread.run_sync(ob.onboard)
        if result.get("ok"):
            result["desktop"] = desktop_block()
        return JSONResponse(result, status_code=200 if result.get("ok") else 409)

    async def check(request: Request) -> JSONResponse:
        return JSONResponse({"rows": await ob.check()})

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette):
        yield
        await anyio.to_thread.run_sync(ob.launcher.stop)

    app = Starlette(routes=[
        Route("/", page),
        Route("/api/state", state),
        Route("/api/onboard", onboard, methods=["POST"]),
        Route("/api/check", check),
    ], lifespan=lifespan)
    app.state.onboarding = ob
    return app
