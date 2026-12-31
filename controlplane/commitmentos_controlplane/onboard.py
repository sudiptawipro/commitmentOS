"""Setting up one company, Ovenly, for the demo.

What "Set up Ovenly" does, in order:

1. Gives each of Ovenly's agents, Lata the auditor and each department head a token of their own.
   These are fixed demo values, the same on every try, so a retake needs nothing new typed or copied.
   They are safe only because the server listens on this computer alone.
2. Writes them into .env, the file the server, the console and the Claude Desktop connector already read.
   Every other line of .env stays as it was.
3. Starts the shared memory from a blank slate with the Ovenly pack (`ovenly reset`).
4. Starts the MCP server and the agent console with the new tokens. The server reads tokens once, when it
   starts, so this program starts both itself instead of asking for a restart.
5. Checks each new token with `whoami` over MCP, the way any agent would connect.

Later, from the Agents page of Ovenly's portal, one more agent can join: `join` makes the Warranty agent's
token and restarts only the MCP server, so the portal stays open and the Neo4j memory stays as it is.

Nothing in the core changes. The core still maps tokens from the environment, as it always has.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from commitmentos_controlplane.usage import counts_only, read_usage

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

# Known to Ovenly's pack from the start, but with no token until it joins.
JOINER = AgentSlot("WARRANTY_TOKEN", "warranty-agent", "", "Warranty agent", "Customer care", "Claude Code")
FIRST_CALLS: tuple[tuple[str, dict[str, Any]], ...] = (
    ("whoami", {}),
    ("memory_check", {"subject_id": "cust-nimbus"}),
    ("account_hold", {"customer_id": "cust-nimbus", "reason": "Checking what this agent is allowed to do"}),
)


@dataclass(frozen=True)
class HeadSlot:
    env: str
    name: str
    approves: str


HEADS: tuple[HeadSlot, ...] = (
    HeadSlot("SALES_HEAD_TOKEN", "Sales head", "beats 1 and 7"),
    HeadSlot("SUPPORT_HEAD_TOKEN", "Customer care head", "beat 3"),
    HeadSlot("FINANCE_HEAD_TOKEN", "Finance head", ""),
    HeadSlot("INSTALL_LEAD_TOKEN", "Installation lead", ""),
)

# Demo values, for one computer only. The server tells callers apart by token, so each needs its own.
DEMO_TOKENS: dict[str, str] = {
    "SALES_TOKEN": "sales-123",
    "SUPPORT_TOKEN": "care-123",
    "BILLING_TOKEN": "finance-123",
    "INSTALL_TOKEN": "install-123",
    "AUDITOR_TOKEN": "auditor-123",
    "WARRANTY_TOKEN": "warranty-123",
    "SALES_HEAD_TOKEN": "sales-head-123",
    "SUPPORT_HEAD_TOKEN": "care-head-123",
    "FINANCE_HEAD_TOKEN": "finance-head-123",
    "INSTALL_LEAD_TOKEN": "install-lead-123",
}


def setup_tokens() -> dict[str, str]:
    """Everyone's token except the Warranty agent's, which joins later."""
    return {slot.env: DEMO_TOKENS[slot.env] for slot in (*AGENTS, *HEADS)}


def mask(token: str) -> str:
    """Hide a real token. A demo value is in the README, so hiding it would only pretend it is a secret."""
    return token if token in DEMO_TOKENS.values() else token[:9] + "•" * 12 + token[-4:]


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

    def __init__(self, repo: Path = REPO, control_url: str = "http://127.0.0.1:8760") -> None:
        self.repo = repo
        self.control_url = control_url
        self.children: dict[str, subprocess.Popen] = {}

    def _env(self, tokens: dict[str, str]) -> dict[str, str]:
        # Like load_dotenv: .env first, the shell on top of it, then the new tokens on top of both.
        return {**read_env(self.repo / ".env"), **os.environ, **tokens,
                "COMMITMENTOS_CONTROL_URL": self.control_url}

    def stop(self, *names: str) -> None:
        """Stop the named children, or all of them."""
        going = {n: p for n, p in self.children.items() if not names or n in names}
        for proc in going.values():
            if proc.poll() is None:
                proc.terminate()
        for name, proc in going.items():
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
            del self.children[name]
        ports = {"server": SERVER_PORT, "console": CONSOLE_PORT}
        for port in [ports[n] for n in going]:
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

    def restart_server(self, tokens: dict[str, str]) -> None:
        """Start only the MCP server again, so it reads one more token. The console keeps running."""
        if (self._env(tokens).get("COMMITMENTOS_STORE") or "").lower() == "memory":
            raise RuntimeError("The shared memory is only held in the server, so a restart would lose it. "
                               "Use Neo4j to add an agent.")
        self.stop("server")
        self._start("server", ["commitmentos_accounts.cli", "serve"], SERVER_PORT, tokens)


Whoami = Callable[[str, str], Awaitable[dict[str, Any]]]
CallTools = Callable[[str, str, tuple[tuple[str, dict[str, Any]], ...]], Awaitable[list[dict[str, Any]]]]


async def call_over_mcp(url: str, token: str, calls: tuple[tuple[str, dict[str, Any]], ...]) -> list[dict[str, Any]]:
    """Connect as an agent would, with only the address and a Bearer token, and make these calls in order."""
    import json

    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    out = []
    async with Client(StreamableHttpTransport(url, headers={"Authorization": f"Bearer {token}"})) as client:
        for tool, args in calls:
            result = await client.call_tool(tool, args, raise_on_error=False)
            out.append(result.structured_content if result.structured_content is not None
                       else json.loads(result.content[0].text))
    return out


async def whoami_over_mcp(url: str, token: str) -> dict[str, Any]:
    return (await call_over_mcp(url, token, (("whoami", {}),)))[0]


def connect_command(url: str, token: str) -> str:
    """The one line that connects Claude Code to this server as the agent the token belongs to."""
    return f'claude mcp add --transport http commitmentos {url} --header "Authorization: Bearer {token}"'


@dataclass
class Onboarding:
    """The state of the one company this demo onboards."""

    repo: Path = REPO
    url: str = f"http://127.0.0.1:{SERVER_PORT}/mcp"
    launcher: Any = None
    whoami: Whoami = whoami_over_mcp
    call_tools: CallTools = call_over_mcp
    read_usage: Callable[[str], Awaitable[dict[str, Any] | None]] = read_usage
    tokens: dict[str, str] = field(default_factory=dict)
    done: bool = False
    step: int = 0  # which of the page's four steps is running, 0 when none is
    took: dict[int, float] = field(default_factory=dict)  # seconds each finished step really took
    _since: float = field(default=0.0, repr=False)
    _busy: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        if self.launcher is None:
            self.launcher = Launcher(self.repo)

    def onboard(self) -> dict[str, Any]:
        """Run the whole setup."""
        if not self._busy.acquire(blocking=False):
            return {"ok": False, "message": "A setup is already running. Give it a moment."}
        try:
            return self._onboard()
        finally:
            self.step = 0
            self._busy.release()

    def _begin(self, step: int) -> None:
        now = time.monotonic()
        if self.step and self.step != step:
            self.took[self.step] = round(now - self._since, 1)
        self.step, self._since = step, now

    def _onboard(self) -> dict[str, Any]:
        self.done, self.took, self.tokens = False, {}, {}
        self._begin(1)
        self.launcher.stop()
        busy = self.launcher.blocked_ports()
        if busy:
            return {"ok": False, "message": (
                "Something is already running on port " + " and ".join(str(p) for p in busy) + ". Stop "
                "`uv run ovenly serve` and `uv run console` in your terminals, then press Set up again. "
                "This page starts both for you.")}
        tokens = setup_tokens() | {JOINER.env: ""}  # the Warranty agent joins later, so its line is emptied
        write_env(self.repo / ".env", tokens, example=self.repo / ".env.example")
        self.tokens = tokens
        try:
            self._begin(2)
            self.launcher.reset(tokens)
            self._begin(3)
            self.launcher.start(tokens)
        except RuntimeError as err:
            self.launcher.stop()
            self.tokens = {}
            return {"ok": False, "message": str(err)}
        self._begin(4)
        self.done = True
        return {"ok": True, "endpoint": self.url, "agents": self.agents(full=True)}

    def join(self) -> dict[str, Any]:
        """Let the Warranty agent in: a token of its own, and a server that knows it."""
        if not self._busy.acquire(blocking=False):
            return {"ok": False, "message": "Another change is still running. Give it a moment."}
        try:
            if not self.done:
                return {"ok": False, "message": "Set up Ovenly first."}
            token = DEMO_TOKENS[JOINER.env]
            tokens = {**self.tokens, JOINER.env: token}
            try:
                self.launcher.restart_server(tokens)
            except RuntimeError as err:
                return {"ok": False, "message": str(err)}
            write_env(self.repo / ".env", {JOINER.env: token}, example=self.repo / ".env.example")
            self.tokens = tokens
            return {"ok": True, "agent": self.joiner(), "token": token, "command": connect_command(self.url, token)}
        finally:
            self._busy.release()

    async def first_calls(self) -> dict[str, Any]:
        """Three real calls with the Warranty agent's own token: who am I, read, and one it may not make."""
        token = self.tokens.get(JOINER.env)
        if not token:
            return {"ok": False, "message": "The Warranty agent has no token yet."}
        try:
            answers = await self.call_tools(self.url, token, FIRST_CALLS)
        except Exception as err:  # noqa: BLE001 - shown on the page, not hidden
            return {"ok": False, "message": f"Couldn't reach the server: {type(err).__name__}"}
        return {"ok": True, "calls": [{"tool": tool, "arguments": args, "result": got}
                                      for (tool, args), got in zip(FIRST_CALLS, answers)]}

    def joiner(self) -> dict[str, Any]:
        from commitmentos_accounts.seed import ORG

        spec = next(a for a in ORG.agents if a.id == JOINER.agent_id)
        token = self.tokens.get(JOINER.env)
        return {"agent": JOINER.agent_id, "name": JOINER.name, "team": JOINER.team, "client": JOINER.client,
                "rights": list(spec.rights), "may_write": not spec.read_only, "joined": bool(token),
                "token": mask(token) if token else ""}

    def agents(self, full: bool = False) -> list[dict[str, Any]]:
        return [{"env": s.env, "agent": s.agent_id, "person": s.person, "name": s.name, "team": s.team,
                 "client": s.client, "token": (self.tokens.get(s.env, "") if full else mask(self.tokens[s.env]))
                 if s.env in self.tokens else ""} for s in AGENTS]

    def heads(self) -> list[dict[str, Any]]:
        """What each department head types to approve or decline."""
        return [{"name": h.name, "approves": h.approves, "token": mask(self.tokens[h.env])} for h in HEADS if self.tokens.get(h.env)]

    async def check(self) -> list[dict[str, Any]]:
        """whoami with each new token. A row is connected only if the server names the right agent."""
        return [await self._check_one(slot) for slot in AGENTS]

    async def _check_one(self, slot: AgentSlot) -> dict[str, Any]:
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
        return row

    async def usage(self) -> dict[str, Any]:
        """Each customer's health and usage, in counts only. Ovenly is the one customer, once it is set up."""
        if not self.done:
            return {"customers": []}
        slots = [s for s in (*AGENTS, JOINER) if self.tokens.get(s.env)]
        up, counts, connected = True, None, 0
        try:
            counts = counts_only(await self.read_usage(self.url.removesuffix("/mcp") + "/data/usage"))
        except Exception:  # noqa: BLE001 - shown on the page as a server that didn't answer
            up = False
        if up:
            connected = sum([(await self._check_one(slot))["ok"] for slot in slots])
        return {"customers": [{"name": "Ovenly", "up": up, "agents": len(slots), "connected": connected,
                               "counts": counts}]}

    def state(self) -> dict[str, Any]:
        return {"done": self.done, "step": self.step, "took": dict(self.took), "endpoint": self.url, "agents": self.agents(),
                "heads": self.heads(), "joiner": self.joiner()}
