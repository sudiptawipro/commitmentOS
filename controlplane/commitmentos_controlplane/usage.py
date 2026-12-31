"""Usage and health: what CommitmentOS may see of a customer. Counts only.

The customer's server does the counting (`/data/usage`). This side still keeps only the numbers and names it
expects, so nothing else could reach the browser even if the server sent more."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from commitmentos.insights import MEMORY_RULES, RULE_WORDS

from commitmentos_controlplane.topics import COMPANIES

TOPICS = [(t["kind"], t["name"]) for t in COMPANIES[0]["topics"]] + [("note", "Notes")]


async def read_usage(url: str) -> dict[str, Any] | None:
    """The server's counts, or None when it answers without them. Raises httpx.TransportError when it is down."""
    import httpx

    # The server is on this computer, so a proxy set in the shell must not get in the way.
    async with httpx.AsyncClient(trust_env=False, timeout=5) as client:
        resp = await client.get(url)
    try:
        return resp.json() if resp.status_code == 200 else None
    except ValueError:
        return None


def _count(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("not a count")
    return value


def counts_only(raw: Any) -> dict[str, Any] | None:
    """The page's numbers, or None if any of them is missing or isn't a count. A missing count is never shown as 0."""
    try:
        saved = [{"name": name, "count": _count(raw["saved"][kind])} for kind, name in TOPICS]
        stopped = [{"name": RULE_WORDS[code], "count": _count(n)} for code, n in raw["stopped"].items()
                   if code in MEMORY_RULES]
        waiting = _count(raw["waiting"])
        since = datetime.fromisoformat(raw["since"]).isoformat() if raw.get("since") else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    stopped.sort(key=lambda r: (-r["count"], r["name"]))
    return {"since": since, "saved": sum(r["count"] for r in saved), "saved_by_topic": saved,
            "stopped": sum(r["count"] for r in stopped), "stopped_by_rule": stopped, "waiting": waiting}
