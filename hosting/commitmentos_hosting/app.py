"""Puts the hosted server together: the Ovenly server behind the gate, on Aura."""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from typing import Any

from neo4j.exceptions import ConstraintError, TransientError
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import JSONResponse

from commitmentos.server import CommitmentServer
from commitmentos.store.base import GraphStore
from commitmentos_accounts.app import build_server
from commitmentos_accounts.pincode import PincodeClient
from commitmentos_accounts.seed import seed

from commitmentos_hosting.areas import LIST_ID, GraphInstallAreas
from commitmentos_hosting.config import Config, ConfigError
from commitmentos_hosting.gate import Gate
from commitmentos_hosting.limits import ToolLimits
from commitmentos_hosting.sessions import use_signed_sessions
from commitmentos_hosting.store import AuraStore, LazyStore

log = logging.getLogger("commitmentos.hosting")


def fill_demo(store: GraphStore) -> None:
    """Fill a brand new database with the demo company. One that has it already is left alone."""
    areas = GraphInstallAreas(store)

    def filled() -> bool:
        with store.transaction() as tx:
            return bool(tx.find("Agent")) and tx.get(LIST_ID) is not None

    for attempt in range(4):
        if filled():
            return
        try:
            seed(store, areas=areas)
        except (ConstraintError, TransientError):
            # Another copy of the server is filling it at this moment, with the same data.
            time.sleep(0.2 * (attempt + 1))
    if not filled():
        raise RuntimeError("could not fill the empty database")


def build_app(config: Config, store: GraphStore, pincode: PincodeClient | None = None,
              model_factory: Any = None) -> tuple[Any, CommitmentServer]:
    core = build_server(store, tokens=config.tokens, areas=GraphInstallAreas(store), pincode=pincode)
    core.public_url = config.public_url
    core.mcp.add_middleware(ToolLimits(core))
    use_signed_sessions(core.approvals, config.session_secret)
    # The memory screen is a 7 MB page and Vercel stops ordinary replies at 4.5 MB, so large replies are compressed.
    app = core.mcp.http_app(path="/mcp", stateless_http=True, json_response=True,
                            middleware=[Middleware(GZipMiddleware, minimum_size=50_000)],
                            allowed_hosts=list(config.hosts),
                            allowed_origins=[f"https://{host}" for host in config.hosts])
    if not config.screens:
        return Gate(app, core), core
    from commitmentos_hosting.screens import OnlineConsole, Setup

    setup = Setup(store)
    console = OnlineConsole(config, core, lambda: gate, setup, model_factory)
    gate = Gate(app, core, console.app(), joined=lambda: setup.read()["joined"], hosts=config.hosts)
    return gate, core


async def _not_set_up(scope: Any, receive: Any, send: Any) -> None:
    if scope["type"] == "lifespan":
        while True:
            message = await receive()
            await send({"type": f"{message['type']}.complete"})
            if message["type"] == "lifespan.shutdown":
                return
    if scope["type"] == "http":
        await JSONResponse({"ok": False, "message": "This server isn't set up yet."}, status_code=503)(scope, receive, send)


def app_from_env(env: Mapping[str, str]) -> Any:
    """The app, or one that answers 503 to everything if a setting is missing or unsafe."""
    try:
        config = Config.from_env(env)
    except ConfigError as problem:
        log.error("Not starting: %s", problem)
        return _not_set_up
    store = LazyStore(
        lambda: AuraStore(config.neo4j_uri, config.neo4j_user, config.neo4j_password, config.neo4j_database),
        first_use=fill_demo,
    )
    return build_app(config, store)[0]
