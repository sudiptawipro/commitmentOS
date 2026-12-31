"""Wayloom, the second customer: a team building a route app. The same setup as Ovenly's, on its own ports.

Its memory is separate because its database is: Neo4j Community holds one database, so Wayloom has a Neo4j of
its own on port 7688. Its portal opens on localhost while Ovenly's opens on 127.0.0.1: a browser shares sign-in
cookies between ports of one name, and a head signing in to one customer would sign the other's head out."""

from __future__ import annotations

import subprocess
from pathlib import Path

import commitmentos_product
from commitmentos_product.cli import DEFAULT_URI
from commitmentos_product.cli import PORT as WAYLOOM_PORT

from commitmentos_controlplane.onboard import AgentSlot, Customer, HeadSlot, port_busy

CONSOLE_PORT = 8776


def own_database(repo: Path, env: dict[str, str]) -> None:
    """Start Wayloom's Neo4j if it isn't running. A database somewhere else is left to whoever set it up."""
    if (env.get("COMMITMENTOS_STORE") or "neo4j").lower() != "neo4j" or port_busy(7688):
        return
    if (env.get("WAYLOOM_NEO4J_URI") or DEFAULT_URI) != DEFAULT_URI:
        return
    problem = ("Wayloom has a database of its own, and it didn't start. Is Docker Desktop running? "
               "Try `docker compose up -d`, then press Set up again.")
    try:
        done = subprocess.run(["docker", "compose", "up", "-d", "--wait", "neo4j-wayloom"], cwd=repo,
                              capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise RuntimeError(problem) from err
    if done.returncode != 0:
        raise RuntimeError(problem)


def _agent(key: str, agent: str, person: str, name: str, team: str) -> AgentSlot:
    return AgentSlot(f"WAYLOOM_{key}_TOKEN", agent, person, name, team, "the agent console")


WAYLOOM = Customer(
    id="product", name="Wayloom", kind="Team building a tech product",
    loads="Wayloom's customer, project, release and bug are loaded.",
    agents=(
        _agent("PRODUCT", "product-agent", "Nisha", "Product agent", "Product"),
        _agent("ENGINEERING", "engineering-agent", "Arjun", "Engineering agent", "Engineering"),
        _agent("DESIGN", "design-agent", "Zoya", "Design agent", "Design"),
        _agent("SUCCESS", "success-agent", "Rohan", "Customer success agent", "Customer success"),
        _agent("FOUNDER", "founder-agent", "Tara", "Founder's agent", "Founder"),
    ),
    heads=(
        HeadSlot("WAYLOOM_PRODUCT_HEAD_TOKEN", "Product head", "beat 1"),
        HeadSlot("WAYLOOM_DESIGN_HEAD_TOKEN", "Design head", "beat 6"),
        HeadSlot("WAYLOOM_ENGINEERING_HEAD_TOKEN", "Engineering head", ""),
        HeadSlot("WAYLOOM_SUCCESS_HEAD_TOKEN", "Customer success head", ""),
    ),
    demo_tokens={f"WAYLOOM_{key}_TOKEN": f"{key.lower().replace('_', '-')}-123" for key in (
        "PRODUCT", "ENGINEERING", "DESIGN", "SUCCESS", "FOUNDER",
        "PRODUCT_HEAD", "ENGINEERING_HEAD", "DESIGN_HEAD", "SUCCESS_HEAD")},
    command="wayloom", module="commitmentos_product.cli", server_port=WAYLOOM_PORT, console_port=CONSOLE_PORT,
    console_args=("--port", str(CONSOLE_PORT), "--config", str(Path(commitmentos_product.__file__).with_name("portal.json"))),
    env={"COMMITMENTOS_URL": f"http://127.0.0.1:{WAYLOOM_PORT}/mcp", "COMMITMENTOS_CONTROL_URL": "",
         "LOG_DIR": "logs/wayloom"},
    log_prefix="onboard-wayloom", database=own_database,
)
