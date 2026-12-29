"""Lets a desktop app such as Claude Desktop use the running CommitmentOS server as one agent.

Claude Desktop starts MCP servers as local commands that talk over stdin and stdout. This module is
that command: it reads the agent's token from .env and passes every call on to the server's /mcp
address with that token. It adds no rules of its own. The server decides who the caller is and what
it may do, so the auditor stays read-only whatever app or prompt it is used from.

    uv run ovenly connect --as auditor            # the command Claude Desktop runs
    uv run ovenly connect --as auditor --print-config
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

# The agents a desktop app may connect as, and the .env line that holds each one's token.
AGENTS = {
    "auditor": "AUDITOR_TOKEN",
    "sales": "SALES_TOKEN",
    "support": "SUPPORT_TOKEN",
    "billing": "BILLING_TOKEN",
    "install": "INSTALL_TOKEN",
}
DEFAULT_URL = "http://127.0.0.1:8765/mcp"
REPO = Path(__file__).resolve().parents[3]


def token_for(agent: str) -> str:
    name = AGENTS[agent]
    token = os.environ.get(name, "").strip()
    if not token:
        raise SystemExit(f"{name} is not set. Add it to {REPO / '.env'} (see .env.example).")
    return token


def proxy_for(target: Any, agent: str) -> Any:
    """A stdio-facing server that forwards everything to `target`, a FastMCP client transport."""
    from fastmcp import Client
    from fastmcp.server import create_proxy

    return create_proxy(Client(target), name=f"CommitmentOS ({agent})")


def desktop_config(agent: str) -> dict[str, Any]:
    """The block to paste into Claude Desktop's claude_desktop_config.json, with this machine's paths."""
    uv = shutil.which("uv") or "uv"
    return {
        "mcpServers": {
            f"commitmentos-{agent}": {
                "command": uv,
                "args": ["--directory", str(REPO), "run", "--quiet", "ovenly", "connect", "--as", agent],
            }
        }
    }


def server_is_up(url: str) -> bool:
    """The server answers on /health beside /mcp. Without this check a stopped server would show in the
    desktop app as a server with no tools, and every call as an unknown tool."""
    import httpx

    health = url.rsplit("/mcp", 1)[0] + "/health"
    try:
        return httpx.get(health, timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def run(agent: str, url: str, print_config: bool = False) -> int:
    if print_config:
        print(json.dumps(desktop_config(agent), indent=2))
        return 0
    token_for(agent)
    if not server_is_up(url):
        print(f"CommitmentOS is not running at {url}. Start it with `uv run ovenly serve`, "
              "then restart the desktop app.", file=sys.stderr)
        return 1
    from fastmcp.client.transports import StreamableHttpTransport

    transport = StreamableHttpTransport(url, headers={"Authorization": f"Bearer {token_for(agent)}"})
    # stdout carries MCP messages, so anything for a person goes to stderr.
    print(f"CommitmentOS: connecting as {agent} to {url}", file=sys.stderr)
    proxy_for(transport, agent).run(transport="stdio", show_banner=False)
    return 0
