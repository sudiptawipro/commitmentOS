"""The front door: every address is closed unless it is listed here.

    /health                 open, and says only that the server is up
    /approvals/sign-in      open; it checks a head's token itself
    /approvals/...          a signed-in head (the route itself says why it refuses)
    /mcp                    an agent's token, or HTTP 401
    /data/..., /screens/... an agent's token or a signed-in head
    /admin/reset            the admin token
    anything else           404
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response

from commitmentos.server import CommitmentServer


def _deny(message: str) -> Response:
    return JSONResponse({"ok": False, "error_code": "UNAUTHENTICATED", "message": message}, status_code=401,
                        headers={"WWW-Authenticate": 'Bearer realm="commitmentos"', "Cache-Control": "no-store"})


class Gate:
    def __init__(self, app: Any, core: CommitmentServer) -> None:
        self.app = app
        self.core = core

    def _refusal(self, request: Request) -> Response | None:
        path = request.url.path
        kind, _, value = request.headers.get("authorization", "").partition(" ")
        token = value.strip() if kind.lower() == "bearer" else ""
        ids = self.core.identities
        if path == "/health":
            return JSONResponse({"ok": True})
        if path.startswith("/approvals/"):
            return None
        if path == "/mcp":
            return None if ids.agent(token) else _deny("Send an agent's token as Authorization: Bearer <token>.")
        if path == "/admin/reset":
            return None if ids.is_admin(token) else _deny("This needs the admin token.")
        if path.startswith(("/data/", "/screens/")):
            if ids.agent(token) or self.core.approvals.approver_for(request):
                return None
            if path.startswith("/screens/") and request.method == "GET":
                return RedirectResponse(f"/approvals/sign-in?next={quote(path, safe='/')}", status_code=303)
            return _deny("Sign in as a department head, or send an agent's token.")
        return JSONResponse({"ok": False, "message": "Not found."}, status_code=404)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            return
        refusal = self._refusal(Request(scope))
        if refusal is not None:
            await refusal(scope, receive, send)
            return

        async def secured(message: Any) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (k, v + b"; Secure" if k.lower() == b"set-cookie" and b"secure" not in v.lower() else v)
                    for k, v in message.get("headers", [])
                ]
                headers += [(b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"),
                            (b"x-content-type-options", b"nosniff")]
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, secured)
