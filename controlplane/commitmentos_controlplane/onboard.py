"""Setting up a customer for the demo. Ovenly is described here, and Wayloom, the second one, in wayloom.py.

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

Each customer has its own server, portal, tokens and database, so setting up one never touches the other's.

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


@dataclass(frozen=True)
class Customer:
    """What setting up one customer needs. Its id is also its entry in topics.COMPANIES."""

    id: str
    name: str
    kind: str
    loads: str                    # the records it starts with, for the setup page
    agents: tuple[AgentSlot, ...]
    heads: tuple[HeadSlot, ...]
    demo_tokens: dict[str, str]
    command: str                  # its command line, such as ovenly
    module: str                   # the module behind that command
    server_port: int
    console_port: int
    joiner: AgentSlot | None = None
    console_args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)  # settings only its own programs get
    log_prefix: str = "onboard"
    database: Callable[[Path, dict[str, str]], None] | None = None  # makes sure its own database runs

    def setup_tokens(self) -> dict[str, str]:
        """Everyone's token except the joiner's, which joins later."""
        return {slot.env: self.demo_tokens[slot.env] for slot in (*self.agents, *self.heads)}


OVENLY = Customer(
    id="equipment", name="Ovenly", kind="B2B equipment seller", loads="Ovenly's customer, orders and invoices are loaded.",
    agents=AGENTS, heads=HEADS, joiner=JOINER, demo_tokens=DEMO_TOKENS,
    command="ovenly", module="commitmentos_accounts.cli", server_port=SERVER_PORT, console_port=CONSOLE_PORT,
)


def mask(token: str) -> str:
    """Hide a real token. A demo value is in the README, so hiding it would only pretend it is a secret."""
    return token if len(token) < 24 and token.endswith("-123") else token[:9] + "•" * 12 + token[-4:]


_ENV_LOCK = threading.Lock()  # two customers may be set up at once, and both write this one file


def write_env(path: Path, values: dict[str, str], example: Path | None = None) -> None:
    """Set each key in .env, keeping every other line, comment and blank line as it was.

    A key that is missing is added at the end. With no .env yet, it starts from .env.example."""
    with _ENV_LOCK:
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

    def __init__(self, repo: Path = REPO, control_url: str = "http://127.0.0.1:8760",
                 customer: Customer = OVENLY) -> None:
        self.customer = customer
        self.repo = repo
        self.control_url = control_url
        self.children: dict[str, subprocess.Popen] = {}

    def _env(self, tokens: dict[str, str]) -> dict[str, str]:
        # Like load_dotenv: .env first, the shell on top of it, then the new tokens on top of both.
        return {**read_env(self.repo / ".env"), **os.environ, **tokens,
                "COMMITMENTOS_CONTROL_URL": self.control_url, **self.customer.env}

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
        ports = {"server": self.customer.server_port, "console": self.customer.console_port}
        for port in [ports[n] for n in going]:
            for _ in range(40):
                if not port_busy(port):
                    break
                time.sleep(0.1)

    def blocked_ports(self) -> list[int]:
        """Ports already taken by something this program didn't start, such as `ovenly serve` in a terminal."""
        return [p for p in (self.customer.server_port, self.customer.console_port) if port_busy(p)]

    def reset(self, tokens: dict[str, str]) -> None:
        if self.customer.database:
            self.customer.database(self.repo, self._env(tokens))
        done = subprocess.run([sys.executable, "-m", self.customer.module, "reset"], cwd=self.repo,
                              env=self._env(tokens), capture_output=True, text=True, timeout=120)
        if done.returncode != 0:
            tail = (done.stderr or done.stdout).strip().splitlines()[-3:]
            raise RuntimeError("Starting the shared memory from blank failed: " + " ".join(tail)
                               + " Is Neo4j running? Try `docker compose up -d`.")

    def _start(self, name: str, args: list[str], port: int, tokens: dict[str, str]) -> None:
        log_name = f"logs/{self.customer.log_prefix}-{name}.log"
        log = open(self.repo / log_name, "w")
        self.children[name] = subprocess.Popen([sys.executable, "-m", *args], cwd=self.repo,
                                               env=self._env(tokens), stdout=log, stderr=subprocess.STDOUT)
        for _ in range(300):
            if port_busy(port):
                return
            if self.children[name].poll() is not None:
                raise RuntimeError(f"The {name} stopped while starting. See {log_name}.")
            time.sleep(0.1)
        raise RuntimeError(f"The {name} didn't start within 30 seconds. See {log_name}.")

    def start(self, tokens: dict[str, str]) -> None:
        (self.repo / "logs").mkdir(exist_ok=True)
        self._start("server", [self.customer.module, "serve"], self.customer.server_port, tokens)
        self._start("console", ["commitmentos_agent.cli", *self.customer.console_args], self.customer.console_port, tokens)

    def restart_server(self, tokens: dict[str, str]) -> None:
        """Start only the MCP server again, so it reads one more token. The console keeps running."""
        if (self._env(tokens).get("COMMITMENTOS_STORE") or "").lower() == "memory":
            raise RuntimeError("The shared memory is only held in the server, so a restart would lose it. "
                               "Use Neo4j to add an agent.")
        self.stop("server")
        self._start("server", [self.customer.module, "serve"], self.customer.server_port, tokens)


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
    """The state of one customer this demo sets up."""

    repo: Path = REPO
    customer: Customer = OVENLY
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
            self.launcher = Launcher(self.repo, customer=self.customer)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.customer.server_port}/mcp"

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
                f"`uv run {self.customer.command} serve` and `uv run console` in your terminals, then press Set up again. "
                "This page starts both for you.")}
        joiner = self.customer.joiner
        tokens = self.customer.setup_tokens() | ({joiner.env: ""} if joiner else {})  # the Warranty agent joins later, so its line is emptied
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
            if self.customer.joiner is None:
                return {"ok": False, "message": f"{self.customer.name} has no agent waiting to join."}
            if not self.done:
                return {"ok": False, "message": f"Set up {self.customer.name} first."}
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

    def joiner(self) -> dict[str, Any] | None:
        if self.customer.joiner is None:
            return None
        from commitmentos_accounts.seed import ORG

        spec = next(a for a in ORG.agents if a.id == JOINER.agent_id)
        token = self.tokens.get(JOINER.env)
        return {"agent": JOINER.agent_id, "name": JOINER.name, "team": JOINER.team, "client": JOINER.client,
                "rights": list(spec.rights), "may_write": not spec.read_only, "joined": bool(token),
                "token": mask(token) if token else ""}

    def agents(self, full: bool = False) -> list[dict[str, Any]]:
        return [{"env": s.env, "agent": s.agent_id, "person": s.person, "name": s.name, "team": s.team,
                 "client": s.client, "token": (self.tokens.get(s.env, "") if full else mask(self.tokens[s.env]))
                 if s.env in self.tokens else ""} for s in self.customer.agents]

    def heads(self) -> list[dict[str, Any]]:
        """What each department head types to approve or decline."""
        return [{"name": h.name, "approves": h.approves, "token": mask(self.tokens[h.env])} for h in self.customer.heads if self.tokens.get(h.env)]

    async def check(self) -> list[dict[str, Any]]:
        """whoami with each new token. A row is connected only if the server names the right agent."""
        return [await self._check_one(slot) for slot in self.customer.agents]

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
                    row.update(ok=True, detail=(f"whoami answered: {got['agent']}, reads only" if not got.get("may_write")
                                                else f"whoami answered: {got['agent']}"))
                else:
                    row["detail"] = (got.get("error") or {}).get("message") or f"Answered as {got.get('agent')}"
        return row

    async def usage(self) -> dict[str, Any]:
        """Each customer's health and usage, in counts only. Nothing until it is set up."""
        if not self.done:
            return {"customers": []}
        slots = [s for s in (*self.customer.agents, *([self.customer.joiner] if self.customer.joiner else [])) if self.tokens.get(s.env)]
        up, counts, connected = True, None, 0
        try:
            counts = counts_only(await self.read_usage(self.url.removesuffix("/mcp") + "/data/usage"))
        except Exception:  # noqa: BLE001 - shown on the page as a server that didn't answer
            up = False
        if up:
            connected = sum([(await self._check_one(slot))["ok"] for slot in slots])
        return {"customers": [{"name": self.customer.name, "up": up, "agents": len(slots), "connected": connected,
                               "counts": counts}]}

    def state(self) -> dict[str, Any]:
        # The portal is opened by a name of its own (see wayloom.py), so each keeps its heads' sign-in.
        host = "127.0.0.1" if self.customer is OVENLY else "localhost"
        return {"name": self.customer.name, "kind": self.customer.kind, "loads": self.customer.loads,
                "portal": f"http://{host}:{self.customer.console_port}/#agents", "done": self.done, "step": self.step, "took": dict(self.took), "endpoint": self.url, "agents": self.agents(),
                "heads": self.heads(), "joiner": self.joiner()}
