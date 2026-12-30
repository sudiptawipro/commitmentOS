"""The demo onboarding program: tokens into .env, then each agent checked over MCP.

No processes are started here. A fake launcher stands in for the server and console, and whoami goes to
the real MCP server in this process, built with the tokens the onboarding just made.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import anyio
import httpx2
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from starlette.testclient import TestClient

from commitmentos.store import MemoryStore
from commitmentos_accounts.app import build_server
from commitmentos_accounts.seed import seed
from commitmentos_controlplane.app import build_app
from commitmentos_controlplane.onboard import AGENTS, Onboarding, mask, write_env


class FakeLauncher:
    def __init__(self, busy: list[int] | None = None) -> None:
        self.busy = busy or []
        self.calls: list[str] = []
        self.tokens: dict[str, str] = {}

    def stop(self) -> None:
        self.calls.append("stop")

    def blocked_ports(self) -> list[int]:
        return self.busy

    def reset(self, tokens: dict[str, str]) -> None:
        self.calls.append("reset")

    def start(self, tokens: dict[str, str]) -> None:
        self.calls.append("start")
        self.tokens = dict(tokens)


def whoami_in_process(launcher: FakeLauncher):
    """whoami against the real server, built with whatever tokens the launcher was started with."""

    async def call(url: str, token: str) -> dict[str, Any]:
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
                result = await client.call_tool("whoami", {}, raise_on_error=False)
        return result.structured_content or json.loads(result.content[0].text)

    return call


def test_write_env_changes_only_the_token_lines(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("# keep me\nGEMINI_API_KEY=abc\nSALES_TOKEN=old\n\nADMIN_TOKEN=admin\n")
    write_env(env, {"SALES_TOKEN": "new-sales", "AUDITOR_TOKEN": "new-auditor"})
    text = env.read_text()
    assert "# keep me\nGEMINI_API_KEY=abc\nSALES_TOKEN=new-sales\n\nADMIN_TOKEN=admin\n" in text
    assert "AUDITOR_TOKEN=new-auditor" in text and "old" not in text


def test_write_env_starts_from_the_example_when_there_is_no_env(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text("NEO4J_PASSWORD=x\nSALES_TOKEN=change-me\n")
    write_env(tmp_path / ".env", {"SALES_TOKEN": "fresh"}, example=tmp_path / ".env.example")
    assert (tmp_path / ".env").read_text() == "NEO4J_PASSWORD=x\nSALES_TOKEN=fresh\n"


def test_onboarding_gives_each_agent_a_new_token_that_the_server_maps_to_it(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("GEMINI_API_KEY=abc\nSALES_TOKEN=change-me-sales\n")
    launcher = FakeLauncher()
    ob = Onboarding(repo=tmp_path, launcher=launcher, whoami=whoami_in_process(launcher))

    result = ob.onboard()

    assert result["ok"] and launcher.calls == ["stop", "reset", "start"]
    tokens = {a["env"]: a["token"] for a in result["agents"]}
    assert len(set(tokens.values())) == len(AGENTS) and all(t.startswith("cos_live_") for t in tokens.values())
    env = (tmp_path / ".env").read_text()
    assert "GEMINI_API_KEY=abc" in env and "change-me-sales" not in env
    assert all(f"{k}={v}" in env for k, v in tokens.items())

    rows = anyio.run(ob.check)
    assert [r["ok"] for r in rows] == [True] * len(AGENTS)
    assert rows[-1]["detail"] == "whoami answered: auditor, reads only"

    # After the first answer, the page only ever gets masked tokens back.
    later = ob.state()["agents"]
    assert all(a["token"] == mask(tokens[a["env"]]) for a in later)


def test_a_token_that_maps_to_the_wrong_agent_is_not_shown_as_connected(tmp_path: Path) -> None:
    launcher = FakeLauncher()
    ob = Onboarding(repo=tmp_path, launcher=launcher, whoami=whoami_in_process(launcher))
    ob.onboard()
    launcher.tokens["SALES_TOKEN"], launcher.tokens["AUDITOR_TOKEN"] = (
        launcher.tokens["AUDITOR_TOKEN"], launcher.tokens["SALES_TOKEN"])
    rows = {r["env"]: r for r in anyio.run(ob.check)}
    assert not rows["SALES_TOKEN"]["ok"] and not rows["AUDITOR_TOKEN"]["ok"]
    assert rows["SUPPORT_TOKEN"]["ok"]


def test_onboarding_stops_before_touching_env_when_the_ports_are_taken(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("SALES_TOKEN=mine\n")
    launcher = FakeLauncher(busy=[8765])
    result = Onboarding(repo=tmp_path, launcher=launcher).onboard()
    assert not result["ok"] and "8765" in result["message"] and "uv run ovenly serve" in result["message"]
    assert (tmp_path / ".env").read_text() == "SALES_TOKEN=mine\n"
    assert "reset" not in launcher.calls


def test_the_page_shows_the_tokens_once(tmp_path: Path) -> None:
    launcher = FakeLauncher()
    ob = Onboarding(repo=tmp_path, launcher=launcher, whoami=whoami_in_process(launcher))
    with TestClient(build_app(ob)) as client:
        assert "Onboard Ovenly" in client.get("/").text
        first = client.post("/api/onboard").json()
        assert first["ok"] and first["desktop"]["mcpServers"]["commitmentos-auditor"]["args"][-2:] == ["--as", "auditor"]
        full = {a["env"]: a["token"] for a in first["agents"]}
        again = client.get("/api/state").json()
        assert all("•" in a["token"] and a["token"] != full[a["env"]] for a in again["agents"])
        assert all(r["ok"] for r in client.get("/api/check").json()["rows"])
