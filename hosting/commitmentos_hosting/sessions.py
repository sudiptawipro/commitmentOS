"""Head sign-ins that any copy of the server can check.

The core keeps sign-ins in memory. A serverless host runs several copies and
stops them at will, so here the cookie itself says who signed in and until
when, signed with SESSION_SECRET. Changing a head's token ends their sessions.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from collections.abc import Callable
from typing import Any

from commitmentos.approvals import Approvals
from commitmentos.org import Approver

HOURS = 12


class SignedSessions:
    """Stands in for the core's session dict: looks a cookie up by checking its signature."""

    def __init__(self, secret: str, head_tokens: dict[str, Approver], clock: Callable[[], float] = time.time) -> None:
        self._key = secret.encode()
        self._clock = clock
        self._heads = {who.person_id: (token, who) for token, who in head_tokens.items()}

    def _sign(self, body: str, token: str) -> str:
        return hmac.new(self._key, f"{body}|{token}".encode(), hashlib.sha256).hexdigest()

    def issue(self, approver: Approver) -> str:
        token, _ = self._heads[approver.person_id]
        claims = {"who": approver.person_id, "until": int(self._clock()) + HOURS * 3600}
        body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
        return f"{body}.{self._sign(body, token)}"

    def get(self, cookie: str, default: Any = None) -> Approver | None:
        body, _, signature = (cookie or "").partition(".")
        try:
            claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
            token, approver = self._heads[claims["who"]]
            until = int(claims["until"])
        except (ValueError, KeyError, TypeError):
            return default
        if not hmac.compare_digest(signature.encode(), self._sign(body, token).encode()):
            return default
        return approver if until > self._clock() else default

    def __getitem__(self, cookie: str) -> Approver:
        approver = self.get(cookie)
        if approver is None:
            raise KeyError("session")
        return approver


def use_signed_sessions(approvals: Approvals, secret: str) -> SignedSessions:
    """Swap the core's in-memory sign-ins for signed ones, without changing the core."""
    sessions = SignedSessions(secret, approvals.identities._heads)
    check_token = approvals.sign_in  # still decides who may sign in, and refuses agents

    def sign_in(token: str) -> str:
        approver = approvals.identities.head(token)
        if approver is None:
            return check_token(token)  # raises the core's own refusal
        return sessions.issue(approver)

    approvals.sign_in = sign_in  # type: ignore[method-assign]
    approvals._sessions = sessions  # type: ignore[assignment]
    return sessions
