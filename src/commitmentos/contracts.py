"""What each tool returns, as the output schema a client sees.

Every result is one of two shapes: a success with the tool's own fields, or the
error envelope. A pack describes its tools with output(field=schema, ...).
"""

from __future__ import annotations

from typing import Any

from commitmentos.errors import CODES
from commitmentos.model import KINDS, STATUSES

ERROR: dict[str, Any] = {
    "type": "object",
    "properties": {
        "error_code": {"type": "string", "enum": sorted(CODES)},
        "message": {"type": "string"},
        "retryable": {"type": "boolean"},
        "next_action": {
            "type": "object",
            "properties": {"instruction": {"type": "string"}, "tool": {"type": "string"},
                           "arguments": {"type": "object"}},
            "required": ["instruction"],
        },
        "details": {"type": "object"},
    },
    "required": ["error_code", "message", "retryable", "next_action", "details"],
}

COMMITMENT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "kind": {"type": "string", "enum": list(KINDS)},
        "what": {"type": "string"},
        "status": {"type": "string", "enum": list(STATUSES)},
        "version": {"type": "integer"},
        "value": {"type": "integer"},
        "terms": {"type": "object"},
        "reason": {"type": "string"},
        "about": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["id", "kind", "what", "status", "version"],
}


def output(**fields: dict[str, Any]) -> dict[str, Any]:
    """The schema of a tool that returns these fields on success, or the error envelope.
    A result may carry more fields than these; the ones named here are always there."""
    return {
        "type": "object",
        "properties": {"ok": {"type": "boolean"}},
        "required": ["ok"],
        "anyOf": [
            {"properties": {"ok": {"const": True}, **fields}, "required": ["ok", *fields]},
            {"properties": {"ok": {"const": False}, "error": ERROR}, "required": ["ok", "error"]},
        ],
    }
