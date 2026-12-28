"""The error envelope: one shape for every refusal.

    {"ok": false,
     "error": {"error_code": ..., "message": ..., "retryable": ...,
               "next_action": {"instruction": ..., "tool": ..., "arguments": {...}},
               "details": {...}}}

next_action tells the agent what to do next. When it names a tool, its
arguments can be passed as they stand.
"""

from __future__ import annotations

from typing import Any

# code -> (retryable, default instruction)
CODES: dict[str, tuple[bool, str]] = {
    "UNAUTHENTICATED": (False, "Stop; don't retry. This agent's token is not known to the server."),
    "PERMISSION_DENIED_READ_ONLY": (False, "Stop; don't retry. Tell the person this agent may not make that change."),
    "OWNER_APPROVAL_REQUIRED": (False, "Don't change it yourself. Ask the owning team's head with approval_request."),
    "PROMISE_IN_FORCE": (False, "Don't break the promise. Do the action again without the part that breaks it."),
    "CROSSES_PLAN": (False, "Don't go ahead. Ask the head of the team whose plan this crosses with approval_request."),
    "OUTSIDE_INSTALL_AREA": (False, "Don't promise free installation there. Offer paid installation instead."),
    "ALREADY_HANDLED": (False, "Someone is already on it. Leave a note on their item with commitment_record instead."),
    "REASON_REQUIRED": (False, "Record it again with a reason."),
    "VERSION_CONFLICT": (False, "Read the current version with memory_check, then apply the change again."),
    "UPSTREAM_TIMEOUT": (True, "Retry once. If it fails again, tell the person the lookup is down."),
    "UPSTREAM_ERROR": (False, "Tell the person the lookup failed; don't guess the answer."),
    "KIND_NOT_ALLOWED": (False, "Don't write this kind. Tell the person what you did instead."),
    "VALIDATION_ERROR": (False, "Fix the input the message names, then call the tool again."),
    "NOT_FOUND": (False, "Check the id the message names, then call the tool again."),
    "INTERNAL_ERROR": (False, "Stop and tell the person something went wrong on the server."),
}


class Refusal(Exception):
    """Raised by a rule or a tool; the server turns it into the envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        instruction: str | None = None,
        tool: str | None = None,
        arguments: dict[str, Any] | None = None,
        details: dict[str, Any] | None = None,
        retryable: bool | None = None,
    ) -> None:
        if code not in CODES:
            raise ValueError(f"unknown error code {code}")
        super().__init__(f"{code}: {message}")
        default_retryable, default_instruction = CODES[code]
        self.code = code
        self.message = message
        self.retryable = default_retryable if retryable is None else retryable
        self.next_action: dict[str, Any] = {"instruction": instruction or default_instruction}
        if tool:
            self.next_action["tool"] = tool
            self.next_action["arguments"] = arguments or {}
        self.details = details or {}

    def envelope(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error": {
                "error_code": self.code,
                "message": self.message,
                "retryable": self.retryable,
                "next_action": self.next_action,
                "details": self.details,
            },
        }


def envelope(code: str, message: str, **kwargs: Any) -> dict[str, Any]:
    return Refusal(code, message, **kwargs).envelope()
