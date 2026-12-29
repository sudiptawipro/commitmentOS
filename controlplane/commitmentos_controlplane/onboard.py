"""Onboarding one company for the demo.

What "Onboard Ovenly" does, in order:

1. Makes a fresh token for each of Ovenly's agents and for Lata, the auditor.
2. Writes them into .env, the file the server, the console and the Claude Desktop connector already read.
   Every other line of .env stays as it was.
3. Starts the shared memory from a blank slate with the Ovenly pack (`ovenly reset`).
4. Starts the MCP server and the agent console with the new tokens. The server reads tokens once, when it
   starts, so this program starts both itself instead of asking for a restart.
5. Checks each new token with `whoami` over MCP, the way any agent would connect.

Nothing in the core changes. The core still maps tokens from the environment, as it always has.
"""

from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

REPO = Path(__file__).resolve().parents[2]
SERVER_PORT = 8765
CONSOLE_PORT = 8766


@dataclass(frozen=True)
class AgentSlot:
    env: str        # the .env line that holds its token
    agent_id: str   # what whoami must answer
    person: str
    name: str
    team: str
    client: str     # where the agent runs in the story


AGENTS: tuple[AgentSlot, ...] = (
    AgentSlot("SALES_TOKEN", "sales-agent", "Ravi", "Sales agent", "Sales", "the agent console"),
    AgentSlot("SUPPORT_TOKEN", "support-agent", "Meera", "Customer care agent", "Customer care", "the agent console"),
    AgentSlot("BILLING_TOKEN", "billing-agent", "Anita", "Finance agent", "Finance", "the agent console"),
    AgentSlot("INSTALL_TOKEN", "install-agent", "Suresh", "Installation agent", "Installation", "the agent console"),
    AgentSlot("AUDITOR_TOKEN", "auditor", "Lata", "Auditor", "Audit", "Claude Desktop"),
)


def new_token() -> str:
    """A long random token. The prefix makes a leaked one easy to spot in logs."""
    return "cos_live_" + secrets.token_urlsafe(24)


def new_tokens() -> dict[str, str]:
    return {slot.env: new_token() for slot in AGENTS}


def mask(token: str) -> str:
    return token[:9] + "•" * 12 + token[-4:]


def write_env(path: Path, values: dict[str, str], example: Path | None = None) -> None:
    """Set each key in .env, keeping every other line, comment and blank line as it was.

    A key that is missing is added at the end. With no .env yet, it starts from .env.example."""
    if path.exists():
        lines = path.read_text().splitlines()
    elif example is not None and example.exists():
        lines = example.read_text().splitlines()
    else:
        lines = []
    left = dict(values)
    out: list[str] = []
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if key in left:
            out.append(f"{key}={left.pop(key)}")
        else:
            out.append(line)
    if left:
        out.append("")
        out.append("# Written by `uv run onboard`")
        out.extend(f"{k}={v}" for k, v in left.items())
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(out) + "\n")
    tmp.replace(path)


def read_env(path: Path) -> dict[str, str]:
    from dotenv import dotenv_values

    return {k: v for k, v in dotenv_values(path).items() if v is not None} if path.exists() else {}


def port_busy(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


class Launcher:
    """Starts and stops the MCP server and the console as child processes of this program."""

    def __init__(self, repo: Path = REPO) -> None:
        self.repo = repo
        self.children: dict[str, subprocess.Popen] = {}

    def _env(self, tokens: dict[str, str]) -> dict[str, str]:
        # Like load_dotenv: .env first, the shell on top of it, then the new tokens on top of both.
        return {**read_env(self.repo / ".env"), **os.environ, **tokens}

    def stop(self) -> None:
        for proc in self.children.values():
            if proc.poll() is None:
                proc.terminate()
        for proc in self.children.values():
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
        self.children.clear()
        for port in (SERVER_PORT, CONSOLE_PORT):
            for _ in range(40):
                if not port_busy(port):
                    break
                time.sleep(0.1)

    def blocked_ports(self) -> list[int]:
        """Ports already taken by something this program didn't start, such as `ovenly serve` in a terminal."""
        return [p for p in (SERVER_PORT, CONSOLE_PORT) if port_busy(p)]

    def reset(self, tokens: dict[str, str]) -> None:
        done = subprocess.run([sys.executable, "-m", "commitmentos_accounts.cli", "reset"], cwd=self.repo,
                              env=self._env(tokens), capture_output=True, text=True, timeout=120)
        if done.returncode != 0:
            tail = (done.stderr or done.stdout).strip().splitlines()[-3:]
            raise RuntimeError("Starting the shared memory from blank failed: " + " ".join(tail)
                               + " Is Neo4j running? Try `docker compose up -d`.")

    def _start(self, name: str, args: list[str], port: int, tokens: dict[str, str]) -> None:
        log = open(self.repo / "logs" / f"onboard-{name}.log", "w")
        self.children[name] = subprocess.Popen([sys.executable, "-m", *args], cwd=self.repo,
                                               env=self._env(tokens), stdout=log, stderr=subprocess.STDOUT)
        for _ in range(300):
            if port_busy(port):
                return
            if self.children[name].poll() is not None:
                raise RuntimeError(f"The {name} stopped while starting. See logs/onboard-{name}.log.")
            time.sleep(0.1)
        raise RuntimeError(f"The {name} didn't start within 30 seconds. See logs/onboard-{name}.log.")

    def start(self, tokens: dict[str, str]) -> None:
        (self.repo / "logs").mkdir(exist_ok=True)
        self._start("server", ["commitmentos_accounts.cli", "serve"], SERVER_PORT, tokens)
        self._start("console", ["commitmentos_agent.cli"], CONSOLE_PORT, tokens)


Whoami = Callable[[str, str], Awaitable[dict[str, Any]]]


async def whoami_over_mcp(url: str, token: str) -> dict[str, Any]:
    """Connect as an agent would, with only the address and a Bearer token, and ask who we are."""
    import json

    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    transport = StreamableHttpTransport(url, headers={"Authorization": f"Bearer {token}"})
    async with Client(transport) as client:
        result = await client.call_tool("whoami", {}, raise_on_error=False)
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)


@dataclass
class Onboarding:
    """The state of the one company this demo onboards."""

    repo: Path = REPO
    url: str = f"http://127.0.0.1:{SERVER_PORT}/mcp"
    launcher: Any = None
    whoami: Whoami = whoami_over_mcp
    tokens: dict[str, str] = field(default_factory=dict)
    shown: bool = False
    done: bool = False

    def __post_init__(self) -> None:
        if self.launcher is None:
            self.launcher = Launcher(self.repo)

    def onboard(self) -> dict[str, Any]:
        """Run the whole setup. Returns the tokens in full only this once."""
        self.launcher.stop()
        busy = self.launcher.blocked_ports()
        if busy:
            return {"ok": False, "message": (
                "Something is already running on port " + " and ".join(str(p) for p in busy) + ". Stop "
                "`uv run ovenly serve` and `uv run console` in your terminals, then press Onboard again. "
                "This page starts both for you, with the new tokens.")}
        tokens = new_tokens()
        write_env(self.repo / ".env", tokens, example=self.repo / ".env.example")
        try:
            self.launcher.reset(tokens)
            self.launcher.start(tokens)
        except RuntimeError as err:
            self.launcher.stop()
            return {"ok": False, "message": str(err)}
        self.tokens, self.shown, self.done = tokens, True, True
        return {"ok": True, "endpoint": self.url, "agents": self.agents(full=True)}

    def agents(self, full: bool = False) -> list[dict[str, Any]]:
        return [{"env": s.env, "agent": s.agent_id, "person": s.person, "name": s.name, "team": s.team,
                 "client": s.client, "token": (self.tokens.get(s.env, "") if full else mask(self.tokens[s.env]))
                 if s.env in self.tokens else ""} for s in AGENTS]

    async def check(self) -> list[dict[str, Any]]:
        """whoami with each new token. A row is connected only if the server names the right agent."""
        rows = []
        for slot in AGENTS:
            token = self.tokens.get(slot.env)
            row = {"env": slot.env, "agent": slot.agent_id, "ok": False, "detail": "No token yet"}
            if token:
                try:
                    got = await self.whoami(self.url, token)
                except Exception as err:  # noqa: BLE001 - shown on the page, not hidden
                    row["detail"] = f"Couldn't reach the server: {type(err).__name__}"
                else:
                    if got.get("ok") and got.get("agent") == slot.agent_id:
                        row.update(ok=True, detail=("whoami answered: auditor, reads only" if not got.get("may_write")
                                                    else f"whoami answered: {got['agent']}"))
                    else:
                        row["detail"] = (got.get("error") or {}).get("message") or f"Answered as {got.get('agent')}"
            rows.append(row)
        return rows

    def state(self) -> dict[str, Any]:
        return {"done": self.done, "endpoint": self.url, "agents": self.agents() if self.done else
                [dict(a, token="") for a in self.agents()]}
