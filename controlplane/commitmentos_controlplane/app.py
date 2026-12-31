"""The CommitmentOS side of the demo: Customers, and adding one. Local only: it binds to 127.0.0.1.

Ovenly's portal (the console, port 8766) asks this program for the Warranty agent's token, because this
program started the MCP server and is the one that can start it again."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

import anyio
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.routing import Route

from commitmentos_controlplane.offerings import catalogue
from commitmentos_controlplane.onboard import Onboarding
from commitmentos_controlplane.topics import COMPANIES
from commitmentos_controlplane.wayloom import WAYLOOM

PAGE = Path(__file__).with_name("page.html")
ARCHITECTURE = Path(__file__).with_name("architecture.html")


def desktop_block() -> dict[str, Any]:
    from commitmentos_accounts.connect import desktop_config

    return desktop_config("auditor")


async def same_origin(request: Request, call_next: Any) -> Any:
    """These routes make tokens and start programs, so another website's page may not call them."""
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and origin.split("://", 1)[-1] != request.headers.get("host"):
        return JSONResponse({"ok": False, "message": "This page may not do that."}, status_code=403)
    return await call_next(request)


def build_app(*onboardings: Onboarding) -> Starlette:
    """The page over these customers, or over both of the demo's. The first is the one a call without ?customer= means."""
    obs = {o.customer.id: o for o in onboardings or (Onboarding(), Onboarding(customer=WAYLOOM))}
    ob = next(iter(obs.values()))

    def for_customer(handler: Any) -> Any:
        async def route(request: Request) -> JSONResponse:
            named = obs.get(request.query_params.get("customer") or ob.customer.id)
            if named is None:
                return JSONResponse({"ok": False, "message": "There is no such customer to set up."}, status_code=404)
            return await handler(named)

        return route

    async def page(request: Request) -> HTMLResponse:
        return HTMLResponse(PAGE.read_text(encoding="utf-8"))

    async def architecture(request: Request) -> HTMLResponse:
        return HTMLResponse(ARCHITECTURE.read_text(encoding="utf-8"))

    async def offerings(request: Request) -> JSONResponse:
        return JSONResponse(catalogue())

    async def offerings_file(request: Request) -> FileResponse:
        return FileResponse(PAGE.with_name(request.url.path.lstrip("/")), headers={"Cache-Control": "no-cache"})

    async def state(request: Request) -> JSONResponse:
        return JSONResponse(ob.state() | {"desktop": desktop_block(), "companies": COMPANIES,
                                          "customers": {key: o.state() for key, o in obs.items()}})

    async def onboard(named: Onboarding) -> JSONResponse:
        # Starting processes and waiting for ports blocks, so it runs off the event loop.
        result = await anyio.to_thread.run_sync(named.onboard)
        if result.get("ok") and named is ob:
            result["desktop"] = desktop_block()
        return JSONResponse(result, status_code=200 if result.get("ok") else 409)

    async def check(named: Onboarding) -> JSONResponse:
        return JSONResponse({"rows": await named.check()})

    async def usage(request: Request) -> JSONResponse:
        return JSONResponse({"customers": [c for o in obs.values() for c in (await o.usage())["customers"]]}, headers={"Cache-Control": "no-store"})

    async def join(request: Request) -> JSONResponse:
        result = await anyio.to_thread.run_sync(ob.join)
        return JSONResponse(result, status_code=200 if result.get("ok") else 409)

    async def first_calls(request: Request) -> JSONResponse:
        result = await ob.first_calls()
        return JSONResponse(result, status_code=200 if result.get("ok") else 409)

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette):
        yield
        for o in obs.values():
            await anyio.to_thread.run_sync(o.launcher.stop)

    app = Starlette(routes=[
        Route("/", page),
        Route("/architecture", architecture),
        Route("/offerings.js", offerings_file),
        Route("/offerings.css", offerings_file),
        Route("/api/offerings", offerings),
        Route("/api/state", state),
        Route("/api/onboard", for_customer(onboard), methods=["POST"]),
        Route("/api/check", for_customer(check)),
        Route("/api/usage", usage),
        Route("/api/joiner", join, methods=["POST"]),
        Route("/api/joiner/first-calls", first_calls, methods=["POST"]),
    ], lifespan=lifespan, middleware=[
        Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]),
        Middleware(BaseHTTPMiddleware, dispatch=same_origin),
    ])
    app.state.onboarding = ob
    return app
