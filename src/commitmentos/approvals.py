"""Approvals: a department head approves or declines, over HTTP, never over MCP.

A head signs in with their own approver token, which sets a session cookie.
Approve or decline posts to /approvals/<id>/decide with that cookie. On approve,
the server re-checks the target's version and carries out the action; if the
target changed since the request, the approval expires and says why.

No MCP tool approves, and an agent's token can't sign in here, so an agent can
never approve its own request.
"""

from __future__ import annotations

import html
import secrets
import threading
from collections.abc import Callable
from typing import Any

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from commitmentos.commitments import maker_of, public, write_event
from commitmentos.errors import Refusal
from commitmentos.model import CLOSE_OUTCOMES, LIVE_STATUSES_SET, now
from commitmentos.org import Approver, Identities
from commitmentos.store.base import GraphStore, GraphTx, Node

COOKIE = "cos_approver"

# An applier carries out an approved action: (tx, approval, target, approver) -> summary
Applier = Callable[[GraphTx, Node, Node, Approver], str]


class ApprovalError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _apply_agree(tx: GraphTx, approval: Node, target: Node, approver: Approver) -> str:
    tx.update(target["id"], {"status": "in_force", "version": target["version"] + 1, "updated_at": now()})
    tx.link(target["id"], "AGREED_BY", approver.person_id)
    return f"{approver.name} agreed: {target['what']}"


def _update_applier(approvals: Approvals) -> Applier:
    def apply(tx: GraphTx, approval: Node, target: Node, approver: Approver) -> str:
        return _apply_update(tx, approval, target, approver, approvals.prepare_update)

    return apply


def _apply_update(tx: GraphTx, approval: Node, target: Node, approver: Approver,
                  prepare: Callable[[GraphTx, Node, Any], dict[str, Any]]) -> str:
    """The same checks as commitment_update, so an approval can't change what the tool may not."""
    try:
        changes = prepare(tx, target, (approval.get("params") or {}).get("changes"))
    except Refusal as refusal:
        raise ApprovalError(409, refusal.code, f"This change can't be made: {refusal.message}") from None
    tx.update(target["id"], {**changes, "version": target["version"] + 1, "updated_at": now()})
    return f"{approver.name} agreed to change {', '.join(sorted(changes)) or 'nothing'} on: {target['what']}"


def _apply_close(tx: GraphTx, approval: Node, target: Node, approver: Approver) -> str:
    outcome = (approval.get("params") or {}).get("outcome", "withdrawn")
    tx.update(
        target["id"],
        {"status": CLOSE_OUTCOMES.get(outcome, "closed"), "version": target["version"] + 1,
         "updated_at": now(), "closed_reason": approval.get("reason"), "closed_by": approver.person_id,
         "closed_at": now()},
    )
    return f"{approver.name} agreed to close as {outcome}: {target['what']}"


def _no_updates(tx: GraphTx, node: Node, changes: Any) -> dict[str, Any]:
    raise ApprovalError(500, "INTERNAL_ERROR", "No checks are set for updates.")


class Approvals:
    def __init__(self, store: GraphStore, identities: Identities) -> None:
        self.store = store
        self.identities = identities
        self.appliers: dict[str, Applier] = {
            "agree": _apply_agree,
            "commitment_update": _update_applier(self),
            "commitment_close": _apply_close,
        }
        # The server sets this to the memory service's checks on a change.
        self.prepare_update: Callable[[GraphTx, Node, Any], dict[str, Any]] = _no_updates
        self._sessions: dict[str, Approver] = {}
        self._lock = threading.Lock()

    def add_action(self, name: str, applier: Applier) -> None:
        self.appliers[name] = applier

    # -- sessions --------------------------------------------------------------

    def sign_in(self, token: str) -> str:
        approver = self.identities.head(token)
        if approver is None:
            if self.identities.agent(token) is not None:
                raise ApprovalError(403, "AGENT_CANNOT_APPROVE", "That is an agent's token. Only a department head can sign in to approve.")
            raise ApprovalError(401, "UNAUTHENTICATED", "That approver token is not known.")
        session = secrets.token_urlsafe(24)
        with self._lock:
            self._sessions[session] = approver
        return session

    def approver_for(self, request: Request) -> Approver | None:
        with self._lock:
            return self._sessions.get(request.cookies.get(COOKIE, ""))

    # -- deciding --------------------------------------------------------------

    def decide(self, approval_id: str, approver: Approver, decision: str, note: str = "") -> dict[str, Any]:
        if decision not in ("approve", "decline"):
            raise ApprovalError(400, "VALIDATION_ERROR", "decision must be approve or decline.")
        with self.store.transaction() as tx:
            approval = tx.get(approval_id)
            if approval is None or approval["label"] != "Approval":
                raise ApprovalError(404, "NOT_FOUND", f"No approval {approval_id}.")
            tx.lock(approval_id)
            assigned = tx.out(approval_id, "ASSIGNED_TO")
            if not assigned or assigned[0]["id"] != approver.person_id:
                owner = assigned[0].get("name") if assigned else "its owner"
                raise ApprovalError(403, "NOT_YOURS", f"This request is for the {owner}, not the {approver.name}.")
            if approval["status"] != "pending":
                raise ApprovalError(409, "ALREADY_DECIDED", f"This request is already {approval['status']}.")
            targets = tx.out(approval_id, "TARGETS")
            target = targets[0]
            subjects = list(target.get("about_ids", []))
            if decision == "decline":
                if approval["action"] == "agree":
                    tx.update(target["id"], {"status": "declined", "version": target["version"] + 1, "updated_at": now(),
                                             "closed_reason": note or f"Declined by the {approver.name}",
                                             "closed_by": approver.person_id, "closed_at": now()})
                summary = f"{approver.name} declined {approval['action']}" + (f": {note}" if note else "")
                return self._finish(tx, approval, approver, "declined", summary, note, subjects)
            if target["version"] != approval.get("target_version") or target.get("status") not in LIVE_STATUSES_SET:
                why = (
                    f"The {target['kind']} changed after the request (version {approval.get('target_version')} "
                    f"then, {target['version']} now, status {target['status']}). Ask again if it still matters."
                )
                return self._finish(tx, approval, approver, "expired", why, why, subjects)
            applier = self.appliers.get(approval["action"])
            summary = applier(tx, approval, target, approver) if applier else (
                f"{approver.name} approved {approval['action']}"
            )
            return self._finish(tx, approval, approver, "approved", summary, note, subjects)

    def _finish(self, tx: GraphTx, approval: Node, approver: Approver, status: str, summary: str,
                note: str, subjects: list[str]) -> dict[str, Any]:
        tx.update(approval["id"], {"status": status, "decided_at": now(), "outcome_note": note or summary,
                                   "head_note": note or None})
        tx.link(approval["id"], "DECIDED_BY", approver.person_id)
        targets = tx.out(approval["id"], "TARGETS")
        write_event(
            tx, actor=approver.person_id, action=f"approval_{status}", target=targets[0]["id"] if targets else None,
            summary=summary, subjects=subjects,
            details={"approval_id": approval["id"], "action": approval["action"]},
        )
        target = tx.get(targets[0]["id"]) if targets else None
        return {
            "ok": True,
            "approval_id": approval["id"],
            "status": status,
            "summary": summary,
            "target": public(target) if target else None,
            "requested_by": approval.get("requested_by"),
            "made_by": maker_of(tx, targets[0]["id"]) if targets else None,
        }

    # -- HTTP routes -------------------------------------------------------------

    def register_routes(self, mcp: Any) -> None:
        approvals = self

        def _err(e: ApprovalError) -> JSONResponse:
            return JSONResponse({"ok": False, "error_code": e.code, "message": e.message}, status_code=e.status)

        @mcp.custom_route("/approvals/sign-in", methods=["GET"])
        async def sign_in_page(request: Request) -> Response:
            nxt = html.escape(request.query_params.get("next", "/"), quote=True)
            who = approvals.approver_for(request)
            signed = f"<p>Signed in as <b>{html.escape(who.name)}</b>.</p>" if who else ""
            return HTMLResponse(
                f"""<!doctype html><html><head><meta charset="utf-8"><title>Sign in to approve</title>
<style>body{{font-family:system-ui,sans-serif;max-width:28rem;margin:4rem auto;padding:0 1rem;color:#222}}
input,button{{font:inherit;padding:.5rem;width:100%;box-sizing:border-box;margin:.25rem 0}}
button{{background:#222;color:#fff;border:0;border-radius:6px}}</style></head><body>
<h2>Approvals sign-in</h2><p>For department heads. Paste your approver token.</p>{signed}
<form method="post" action="/approvals/sign-in"><input type="hidden" name="next" value="{nxt}">
<input type="password" name="token" placeholder="Approver token" autocomplete="off" required>
<button type="submit">Sign in</button></form></body></html>"""
            )

        @mcp.custom_route("/approvals/sign-in", methods=["POST"])
        async def sign_in(request: Request) -> Response:
            ctype = request.headers.get("content-type", "")
            if ctype.startswith("application/json"):
                body = await request.json()
            else:
                body = dict(await request.form())
            try:
                session = approvals.sign_in(str(body.get("token", "")))
            except ApprovalError as e:
                return _err(e)
            nxt = str(body.get("next") or "")
            resp: Response
            if nxt.startswith("/") and not nxt.startswith("//"):
                resp = RedirectResponse(nxt, status_code=303)
            else:
                who = approvals._sessions[session]
                resp = JSONResponse({"ok": True, "approver": {"id": who.person_id, "name": who.name, "team": who.team}})
            resp.set_cookie(COOKIE, session, httponly=True, samesite="strict")
            return resp

        @mcp.custom_route("/approvals/sign-out", methods=["POST"])
        async def sign_out(request: Request) -> Response:
            resp = JSONResponse({"ok": True})
            resp.delete_cookie(COOKIE)
            return resp

        @mcp.custom_route("/approvals/{approval_id}/decide", methods=["POST"])
        async def decide(request: Request) -> Response:
            approver = approvals.approver_for(request)
            if approver is None:
                bearer = request.headers.get("authorization", "")[7:].strip()
                if bearer and approvals.identities.agent(bearer) is not None:
                    return _err(ApprovalError(403, "AGENT_CANNOT_APPROVE", "Agents can't approve. A department head decides here."))
                return _err(ApprovalError(401, "SIGN_IN_REQUIRED", "Sign in as a department head first, at /approvals/sign-in."))
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                body = {}
            try:
                result = approvals.decide(
                    request.path_params["approval_id"], approver,
                    str(body.get("decision", "")), str(body.get("note", "") or ""),
                )
            except ApprovalError as e:
                return _err(e)
            return JSONResponse(result)
