"""The CommitmentOS side of the demo: tokens into .env, then each agent checked over MCP.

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
from commitmentos_controlplane.onboard import AGENTS, DEMO_TOKENS, JOINER, Launcher, Onboarding, mask, write_env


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

    def restart_server(self, tokens: dict[str, str]) -> None:
        self.calls.append("restart_server")
        self.tokens = dict(tokens)


def calls_in_process(launcher: FakeLauncher):
    """Tool calls against the real server, built with whatever tokens the launcher was started with."""

    async def call(url: str, token: str, calls: Any) -> list[dict[str, Any]]:
        store = MemoryStore()
        seed(store)
        app = build_server(store, tokens=launcher.tokens).http_app()

        def factory(**kw: Any) -> httpx2.AsyncClient:
            kw.pop("follow_redirects", None)
            return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://localhost", **kw)

        transport = StreamableHttpTransport("http://localhost/mcp", headers={"Authorization": f"Bearer {token}"},
                                            httpx_client_factory=factory)
        out = []
        async with app.router.lifespan_context(app):
            async with Client(transport) as client:
                for tool, args in calls:
                    result = await client.call_tool(tool, args, raise_on_error=False)
                    out.append(result.structured_content or json.loads(result.content[0].text))
        return out

    return call


def whoami_in_process(launcher: FakeLauncher):
    calls = calls_in_process(launcher)

    async def call(url: str, token: str) -> dict[str, Any]:
        return (await calls(url, token, (("whoami", {}),)))[0]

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


def test_onboarding_gives_each_agent_its_own_token_and_the_same_one_every_time(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("GEMINI_API_KEY=abc\nSALES_TOKEN=change-me-sales\n")
    launcher = FakeLauncher()
    ob = Onboarding(repo=tmp_path, launcher=launcher, whoami=whoami_in_process(launcher))

    result = ob.onboard()

    assert result["ok"] and launcher.calls == ["stop", "reset", "start"]
    tokens = {a["env"]: a["token"] for a in result["agents"]}
    assert len(set(tokens.values())) == len(AGENTS) and tokens["SALES_TOKEN"] == "sales-123"
    env = (tmp_path / ".env").read_text()
    assert "GEMINI_API_KEY=abc" in env and "change-me-sales" not in env
    assert all(f"{k}={v}" in env for k, v in tokens.items())

    rows = anyio.run(ob.check)
    assert [r["ok"] for r in rows] == [True] * len(AGENTS)
    assert rows[-1]["detail"] == "whoami answered: auditor, reads only"

    # The heads' sign-ins are fixed too, and a retake changes none of them.
    assert "SALES_HEAD_TOKEN=sales-head-123" in env
    assert {a["env"]: a["token"] for a in ob.onboard()["agents"]} == tokens
    assert (tmp_path / ".env").read_text() == env


def test_the_example_settings_hold_the_same_demo_tokens_and_a_real_token_stays_hidden() -> None:
    """Starting by hand and starting with one click give the same sign-ins."""
    from dotenv import dotenv_values

    example = dotenv_values(Path(__file__).resolve().parents[2] / ".env.example")
    assert {k: v for k, v in DEMO_TOKENS.items() if k != JOINER.env} == {k: example[k] for k in DEMO_TOKENS if k != JOINER.env}
    assert len(set(DEMO_TOKENS.values())) == len(DEMO_TOKENS)  # the server tells callers apart by token
    real = "cos_live_" + "x" * 32
    assert mask("sales-123") == "sales-123" and real not in mask(real) and "•" in mask(real)


def test_the_page_can_show_each_step_as_it_runs(tmp_path: Path) -> None:
    seen: list[dict[str, Any]] = []

    class Watched(FakeLauncher):
        def reset(self, tokens: dict[str, str]) -> None:
            seen.append(ob.state())

        def start(self, tokens: dict[str, str]) -> None:
            seen.append(ob.state())
            super().start(tokens)

    ob = Onboarding(repo=tmp_path, launcher=Watched())
    ob.onboard()
    assert [s["step"] for s in seen] == [2, 3] and not any(s["done"] for s in seen)
    assert seen[0]["agents"][0]["token"] == "sales-123" and list(seen[1]["took"]) == [1, 2]
    assert [h["name"] for h in seen[0]["heads"] if h["approves"]] == ["Sales head", "Customer care head"]
    assert ob.state()["done"] and ob.state()["step"] == 0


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


def test_the_warranty_agent_joins_later_and_only_the_server_starts_again(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("WARRANTY_TOKEN=left-from-last-time\nGEMINI_API_KEY=abc\n")
    launcher = FakeLauncher()
    ob = Onboarding(repo=tmp_path, launcher=launcher, whoami=whoami_in_process(launcher),
                    call_tools=calls_in_process(launcher))
    assert not ob.join()["ok"] and "Set up Ovenly" in ob.join()["message"]
    ob.onboard()
    assert "WARRANTY_TOKEN=\n" in (tmp_path / ".env").read_text() and not ob.state()["joiner"]["joined"]
    assert not anyio.run(ob.first_calls)["ok"]

    before = dict(ob.tokens)
    got = ob.join()

    assert got["ok"] and launcher.calls == ["stop", "reset", "start", "restart_server"]
    assert f"Bearer {got['token']}" in got["command"] and got["command"].startswith("claude mcp add --transport http")
    assert {k: v for k, v in ob.tokens.items() if k != JOINER.env} == {k: v for k, v in before.items() if k != JOINER.env}
    assert f"WARRANTY_TOKEN={got['token']}" in (tmp_path / ".env").read_text()
    assert got["token"] == "warranty-123" and ob.state()["joiner"]["joined"]

    calls = anyio.run(ob.first_calls)["calls"]
    assert calls[0]["result"]["agent"] == "warranty-agent" and calls[1]["result"]["ok"]
    assert calls[2]["result"]["error"]["error_code"] == "PERMISSION_DENIED_READ_ONLY"

    ob.onboard()  # a retake starts without the Warranty agent again
    assert not ob.state()["joiner"]["joined"]


def test_another_website_cannot_make_tokens(tmp_path: Path) -> None:
    launcher = FakeLauncher()
    with TestClient(build_app(Onboarding(repo=tmp_path, launcher=launcher))) as client:
        for path in ("/api/onboard", "/api/joiner"):
            assert client.post(path, headers={"Origin": "http://evil.example"}).status_code == 403
            assert client.post(path, headers={"Host": "evil.example"}).status_code == 400
    assert "reset" not in launcher.calls


def test_the_launcher_tells_the_portal_where_this_program_is_and_keeps_an_in_memory_server(tmp_path: Path) -> None:
    import pytest

    launcher = Launcher(tmp_path, control_url="http://127.0.0.1:9999")
    assert launcher._env({"SALES_TOKEN": "x"})["COMMITMENTOS_CONTROL_URL"] == "http://127.0.0.1:9999"
    with pytest.raises(RuntimeError, match="would lose it"):
        launcher.restart_server({"COMMITMENTOS_STORE": "memory"})


def test_setup_from_the_page_connects_every_agent(tmp_path: Path) -> None:
    launcher = FakeLauncher()
    ob = Onboarding(repo=tmp_path, launcher=launcher, whoami=whoami_in_process(launcher))
    with TestClient(build_app(ob)) as client:
        page = client.get("/").text
        assert "No customers yet" in page and "Who is joining?" in page  # it starts empty
        first = client.post("/api/onboard").json()
        assert first["ok"] and first["desktop"]["mcpServers"]["commitmentos-auditor"]["args"][-2:] == ["--as", "auditor"]
        assert all(r["ok"] for r in client.get("/api/check").json()["rows"])


def test_onboarding_shows_the_topics_the_memory_really_keeps():
    """Each customer's topics are the kinds the core saves and the columns the portal shows, in that order."""
    import re

    from commitmentos.model import KINDS

    static = Path(__file__).resolve().parents[2] / "agent" / "commitmentos_agent" / "static" / "console.js"
    sections = re.search(r"const SECTIONS = \[(.*?)\];", static.read_text(encoding="utf-8"), re.S).group(1)
    columns = re.findall(r'\["(\w+)", "([^"]+)"\]', sections)

    with TestClient(build_app(Onboarding(launcher=FakeLauncher()))) as client:
        companies = client.get("/api/state").json()["companies"]
    ready = [c for c in companies if c["ready"]]
    assert [c["company"] for c in ready] == ["Ovenly", "Wayloom"]
    for company in ready:
        shown = [(t["kind"], t["name"]) for t in company["topics"]]
        # A note is not a topic of its own: it is left on one of the five.
        assert shown == [c for c in columns if c[0] != "note"]
        assert [k for k, _ in shown] == [k for k in KINDS if k != "note"]
        assert "note" in company["also"]
    assert len(companies) > 1 and all(c["topics"] and t["example"] for c in companies for t in c["topics"])


def test_the_architecture_page_opens_from_the_customers_page() -> None:
    """It starts with one simple picture and names all 15 tools' server, never a tool count that has drifted."""
    from commitmentos.store import MemoryStore as Store

    with TestClient(build_app(Onboarding(launcher=FakeLauncher()))) as client:
        assert 'href="/architecture"' in client.get("/").text
        page = client.get("/architecture").text
    tools = anyio.run(build_server(Store()).mcp.list_tools)
    assert f"{len(tools)} tools" in page and "let at = 1" in page


COUNTS = {"ok": True, "since": "2026-12-30T04:30:00+00:00", "waiting": 1, "stopped": {"CROSSES_PLAN": 1, "PROMISE_IN_FORCE": 2},
          "saved": {"promise": 1, "handling": 2, "decision": 1, "learned": 1, "plan": 1, "note": 1}}


def usage_page(tmp_path: Path, answer: Any, join: bool = False) -> dict[str, Any]:
    """What the browser receives when Ovenly's server answers like this."""
    launcher = FakeLauncher()

    async def read(url: str) -> Any:
        assert url == "http://127.0.0.1:8765/data/usage"
        if isinstance(answer, Exception):
            raise answer
        return answer

    ob = Onboarding(repo=tmp_path, launcher=launcher, whoami=whoami_in_process(launcher), read_usage=read)
    with TestClient(build_app(ob)) as client:
        assert client.get("/api/usage").json() == {"customers": []}  # nothing before Ovenly is set up
        ob.onboard()
        if join:
            ob.join()
        [customer] = client.get("/api/usage").json()["customers"]
    return customer


def test_usage_shows_counts_and_drops_anything_else_the_server_sends(tmp_path: Path) -> None:
    secret = "Free installation for Nimbus"
    got = usage_page(tmp_path, COUNTS | {"items": [secret], "stopped": COUNTS["stopped"] | {secret: 4},
                                         "saved": COUNTS["saved"] | {secret: 9}})
    assert secret not in json.dumps(got) and "123" not in json.dumps(got)  # no text and no token
    assert got["up"] and got["connected"] == got["agents"] == len(AGENTS)
    assert (got["counts"]["saved"], got["counts"]["stopped"], got["counts"]["waiting"]) == (7, 3, 1)
    assert got["counts"]["stopped_by_rule"][0] == {"name": "A promise is in force", "count": 2}


def test_usage_never_shows_a_missing_count_as_zero(tmp_path: Path) -> None:
    down = usage_page(tmp_path, OSError("refused"))
    assert not down["up"] and down["counts"] is None and down["connected"] == 0
    for answer in (None, {}, COUNTS | {"waiting": "Ravi is waiting"}, COUNTS | {"saved": {}}, COUNTS | {"since": "Ravi"}):
        got = usage_page(tmp_path, answer)
        assert got["up"] and got["counts"] is None


def test_usage_counts_the_warranty_agent_once_it_joins(tmp_path: Path) -> None:
    got = usage_page(tmp_path, COUNTS, join=True)
    assert got["connected"] == got["agents"] == len(AGENTS) + 1
