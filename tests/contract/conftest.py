"""Contract-test harness: the real MCP server over HTTP, in this process.

No model and no network: the pincode lookup is faked, and the HTTP calls go
straight into the server's ASGI app.
"""

from __future__ import annotations

import json
from typing import Any

import anyio
import anyio.from_thread
import httpx2
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from commitmentos_accounts.app import build_server
from commitmentos_accounts.pincode import PincodeClient
from commitmentos_accounts.web_search import WebSearchClient
from tests.conftest import TODAY

TOKENS = {
    "SALES_TOKEN": "t-sales",
    "SUPPORT_TOKEN": "t-support",
    "BILLING_TOKEN": "t-billing",
    "INSTALL_TOKEN": "t-install",
    "AUDITOR_TOKEN": "t-auditor",
    "WARRANTY_TOKEN": "t-warranty",
    "SALES_HEAD_TOKEN": "t-sales-head",
    "SUPPORT_HEAD_TOKEN": "t-support-head",
    "ADMIN_TOKEN": "t-admin",
}


class FakeIndiaPost:
    """Answers like api.postalpincode.in for a few pincodes; can be told to time out."""

    def __init__(self) -> None:
        self.timeout = False
        self.calls: list[str] = []

    def __call__(self, url: str, timeout: float) -> Any:
        import httpx

        self.calls.append(url)
        if self.timeout:
            raise httpx.ReadTimeout("timed out")
        pin = url.rsplit("/", 1)[-1]
        table = {
            "560034": ("Koramangala VI Bk", "Bangalore", "Karnataka"),
            "570001": ("Mysore H.O.", "Mysuru", "Karnataka"),
            "600001": ("Chennai G.P.O.", "Chennai", "Tamil Nadu"),
        }
        if pin not in table:
            return [{"Status": "Error", "PostOffice": None}]
        name, district, state = table[pin]
        return [{"Status": "Success", "PostOffice": [{"Name": name, "District": district, "State": state}]}]


class FakeTavily:
    """Answers like Tavily's search API; set raises or results to change the answer."""

    def __init__(self) -> None:
        self.raises: Exception | None = None
        self.results: Any = [{"title": "Mysuru's cloud kitchens", "url": "https://www.example.com/mysuru",
                              "content": "Orders grew this year.", "score": 0.9}]
        self.calls: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def __call__(self, url: str, body: dict[str, Any], headers: dict[str, str], timeout: float) -> Any:
        self.calls.append((url, body, headers))
        if self.raises:
            raise self.raises
        return {"results": self.results}


class Harness:
    names = {k[:-len("_TOKEN")]: v for k, v in TOKENS.items()} | TOKENS

    def __init__(self, core, portal) -> None:
        self.core = core
        self.portal = portal
        self.app = core.http_app()
        self.cookies: dict[str, str] = {}

    def call(self, who: str, tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        token = self.names.get(who.upper(), who)

        async def run() -> dict[str, Any]:
            def factory(**kw: Any) -> httpx2.AsyncClient:
                kw.pop("follow_redirects", None)
                return httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=self.app), base_url="http://localhost", **kw
                )

            transport = StreamableHttpTransport(
                "http://localhost/mcp", headers={"Authorization": f"Bearer {token}"},
                httpx_client_factory=factory,
            )
            async with Client(transport) as client:
                result = await client.call_tool(tool, args or {}, raise_on_error=False)
            if result.structured_content is not None:
                return result.structured_content
            return json.loads(result.content[0].text)

        return self.portal.call(run)

    def _client(self, who: str):
        token = self.names.get(who.upper(), who)

        def factory(**kw: Any) -> httpx2.AsyncClient:
            kw.pop("follow_redirects", None)
            return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=self.app), base_url="http://localhost", **kw)

        return Client(StreamableHttpTransport("http://localhost/mcp", headers={"Authorization": f"Bearer {token}"},
                                              httpx_client_factory=factory))

    def prompts(self, who: str = "sales") -> list[dict[str, Any]]:
        async def run() -> list[dict[str, Any]]:
            async with self._client(who) as client:
                return [{"name": p.name, "description": p.description} for p in await client.list_prompts()]

        return self.portal.call(run)

    def prompt(self, name: str, args: dict[str, Any], who: str = "sales") -> str:
        async def run() -> str:
            async with self._client(who) as client:
                got = await client.get_prompt(name, args)
                return "\n".join(m.content.text for m in got.messages)

        return self.portal.call(run)

    def http(self, method: str, path: str, **kwargs: Any) -> Any:
        """A plain HTTP request to the server, keeping cookies between calls."""

        async def run() -> Any:
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.app), base_url="http://localhost", cookies=self.cookies,
            ) as client:
                resp = await client.request(method, path, **kwargs)
                self.cookies.update(resp.cookies)
                return resp

        return self.portal.call(run)

    def sign_in(self, who: str) -> Any:
        token = self.names.get(who.upper(), who)
        return self.http("POST", "/approvals/sign-in", json={"token": token})

    def tools(self) -> list[str]:
        async def run() -> list[str]:
            def factory(**kw: Any) -> httpx2.AsyncClient:
                kw.pop("follow_redirects", None)
                return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=self.app), base_url="http://localhost", **kw)

            transport = StreamableHttpTransport("http://localhost/mcp", httpx_client_factory=factory)
            async with Client(transport) as client:
                return sorted(t.name for t in await client.list_tools())

        return self.portal.call(run)


@pytest.fixture
def india_post():
    return FakeIndiaPost()


@pytest.fixture
def tavily():
    return FakeTavily()


@pytest.fixture
def mcp(seeded, areas, india_post, tavily):
    core = build_server(
        seeded, tokens=TOKENS, areas=areas,
        pincode=PincodeClient(source="india_post", fault="", fetch=india_post),
        today=lambda: TODAY, web=WebSearchClient(api_key="tvly-test", post=tavily),
    )
    with anyio.from_thread.start_blocking_portal() as portal:
        h = Harness(core, portal)
        with portal.wrap_async_context_manager(h.app.router.lifespan_context(h.app)):
            yield h


WAYLOOM_TOKENS = {f"WAYLOOM_{k}_TOKEN": f"w-{k.lower()}" for k in (
    "PRODUCT", "ENGINEERING", "DESIGN", "SUCCESS", "FOUNDER", "PRODUCT_HEAD", "ENGINEERING_HEAD", "DESIGN_HEAD", "SUCCESS_HEAD")}
WAYLOOM_WHO = {k[len("WAYLOOM_"):-len("_TOKEN")]: v for k, v in WAYLOOM_TOKENS.items()} | WAYLOOM_TOKENS


class WayloomHarness(Harness):
    """The same harness over Wayloom's server. Callers are named product, engineering, design, success and founder."""

    names = WAYLOOM_WHO


@pytest.fixture
def wayloom(store):
    from commitmentos_product.app import build_server as build_wayloom
    from commitmentos_product.seed import seed

    seed(store)
    core = build_wayloom(store, tokens={**WAYLOOM_TOKENS, "ADMIN_TOKEN": "t-admin"})
    with anyio.from_thread.start_blocking_portal() as portal:
        h = WayloomHarness(core, portal)
        with portal.wrap_async_context_manager(h.app.router.lifespan_context(h.app)):
            yield h
