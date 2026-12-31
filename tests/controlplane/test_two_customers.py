"""Ovenly and Wayloom side by side: setting up one never touches the other's programs, tokens or memory."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx2
import pytest
from commitmentos_product.app import build_server
from commitmentos_product.seed import ORG, seed
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from starlette.testclient import TestClient

from commitmentos.store import MemoryStore
from commitmentos_controlplane import wayloom
from commitmentos_controlplane.app import build_app
from commitmentos_controlplane.onboard import OVENLY, Launcher, Onboarding, mask
from commitmentos_controlplane.wayloom import WAYLOOM

from tests.controlplane.test_onboard import COUNTS, FakeLauncher, whoami_in_process

ROOT = Path(__file__).resolve().parents[2]


def wayloom_whoami(launcher: FakeLauncher) -> Any:
    async def call(url: str, token: str) -> dict[str, Any]:
        assert url == "http://127.0.0.1:8775/mcp"  # never Ovenly's server
        store = MemoryStore()
        seed(store)
        app = build_server(store, tokens=launcher.tokens).http_app()

        def factory(**kw: Any) -> httpx2.AsyncClient:
            kw.pop("follow_redirects", None)
            return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://localhost", **kw)

        transport = StreamableHttpTransport("http://localhost/mcp", headers={"Authorization": f"Bearer {token}"},
                                            httpx_client_factory=factory)
        async with app.router.lifespan_context(app):
            async with Client(transport) as client:
                return (await client.call_tool("whoami", {}, raise_on_error=False)).structured_content

    return call


@pytest.fixture
def both(tmp_path: Path):
    async def read(url: str) -> Any:
        return COUNTS

    (tmp_path / ".env").write_text("GEMINI_API_KEY=abc\n")
    one, two = FakeLauncher(), FakeLauncher()
    app = build_app(Onboarding(repo=tmp_path, launcher=one, whoami=whoami_in_process(one), read_usage=read),
                    Onboarding(repo=tmp_path, launcher=two, whoami=wayloom_whoami(two), read_usage=read, customer=WAYLOOM))
    with TestClient(app) as client:
        yield client, one, two, tmp_path / ".env"


def test_each_customer_is_set_up_and_checked_on_its_own(both) -> None:
    client, ovenly, loom, env = both
    first = client.post("/api/onboard?customer=product").json()
    assert first["ok"] and loom.calls == ["stop", "reset", "start"] and ovenly.calls == []
    state = client.get("/api/state").json()
    assert state["customers"]["product"]["done"] and not state["customers"]["equipment"]["done"] and not state["done"]
    rows = client.get("/api/check?customer=product").json()["rows"]
    assert len(rows) == 5 and all(r["ok"] for r in rows) and rows[-1]["detail"] == "whoami answered: founder-agent, reads only"

    before = env.read_text()
    assert client.post("/api/onboard").json()["ok"]  # no name means Ovenly, as before
    assert ovenly.calls == ["stop", "reset", "start"] and loom.calls == ["stop", "reset", "start"]
    text = env.read_text()
    assert "GEMINI_API_KEY=abc" in text and "SALES_TOKEN=sales-123" in text
    assert all(line in text for line in before.splitlines())  # Wayloom's lines are still there
    assert all(r["ok"] for r in client.get("/api/check").json()["rows"])

    assert [c["name"] for c in client.get("/api/usage").json()["customers"]] == ["Ovenly", "Wayloom"]
    portals = {k: v["portal"] for k, v in client.get("/api/state").json()["customers"].items()}
    # Two host names, so a head signed in to one portal stays signed in while the other is used.
    assert portals == {"equipment": "http://127.0.0.1:8766/#agents", "product": "http://localhost:8776/#agents"}


def test_an_unknown_customer_sets_up_nothing(both) -> None:
    client, ovenly, loom, _ = both
    assert client.post("/api/onboard?customer=lab").status_code == 404
    assert client.get("/api/check?customer=lab").status_code == 404
    assert ovenly.calls == loom.calls == []


def test_the_two_share_no_token_port_or_database() -> None:
    from dotenv import dotenv_values

    assert not set(OVENLY.demo_tokens) & set(WAYLOOM.demo_tokens)
    assert not set(OVENLY.demo_tokens.values()) & set(WAYLOOM.demo_tokens.values())
    assert len({OVENLY.server_port, OVENLY.console_port, WAYLOOM.server_port, WAYLOOM.console_port}) == 4
    example = dotenv_values(ROOT / ".env.example")
    assert WAYLOOM.demo_tokens == {k: example[k] for k in WAYLOOM.demo_tokens}
    assert example["WAYLOOM_NEO4J_URI"] != example["NEO4J_URI"]
    assert {a.token_env for a in ORG.agents} | {t.head_token_env for t in ORG.teams if t.head_token_env} == set(WAYLOOM.demo_tokens)
    assert all(mask(t) == t for t in WAYLOOM.demo_tokens.values())


def test_wayloom_starts_its_own_programs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    launcher = Launcher(tmp_path, customer=WAYLOOM)
    started: list[Any] = []
    monkeypatch.setattr(launcher, "_start", lambda *args: started.append(args[:3]))
    launcher.start({})
    assert [(name, args[0], port) for name, args, port in started] == [
        ("server", "commitmentos_product.cli", 8775), ("console", "commitmentos_agent.cli", 8776)]
    panes = json.loads(Path(started[1][1][-1]).read_text(encoding="utf-8"))
    env = launcher._env({})
    assert panes["company"]["name"] == "Wayloom" and panes["server_url"] == env["COMMITMENTOS_URL"]
    assert env["COMMITMENTOS_CONTROL_URL"] == "" and env["LOG_DIR"] == "logs/wayloom"


def test_a_missing_second_database_says_what_to_do(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[Any] = []

    def no_docker(cmd: Any, **kw: Any) -> Any:
        ran.append(cmd)
        raise FileNotFoundError("docker")

    monkeypatch.setattr(wayloom.subprocess, "run", no_docker)
    monkeypatch.setattr(wayloom, "port_busy", lambda port: False)
    with pytest.raises(RuntimeError, match="docker compose up -d"):
        wayloom.own_database(tmp_path, {})
    assert ran[0][-1] == "neo4j-wayloom"  # it starts only its own database
    wayloom.own_database(tmp_path, {"COMMITMENTOS_STORE": "memory"})
    wayloom.own_database(tmp_path, {"WAYLOOM_NEO4J_URI": "neo4j+s://elsewhere"})
    assert len(ran) == 1
