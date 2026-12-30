"""A spare copy of the company's records with nothing in the shared memory, for "without shared memory".

The portal shows the same agent doing the same job with its memory tools taken away. That run needs somewhere
to send its invoice without touching the real week, so this starts a second server on this machine for as long
as the run takes: the same code and the same starting records, held in memory, with a one-time token. Nobody
wrote Ravi's promise down there, which is the point: the server can only respect what is in the shared memory."""

from __future__ import annotations

import secrets
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import uvicorn

from commitmentos.store import MemoryStore

from commitmentos_accounts.app import build_server
from commitmentos_accounts.install_areas import InstallAreas
from commitmentos_accounts.seed import seed


@contextmanager
def spare_records(token_env: str) -> Iterator[tuple[str, str]]:
    """Yields (the copy's MCP address, a token that works only there). The copy is gone afterwards."""
    token = secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory() as tmp:
        store, areas = MemoryStore(), InstallAreas(Path(tmp) / "install_areas.json")
        areas.reset()
        seed(store, areas=areas)
        app = build_server(store, tokens={token_env: token}, areas=areas).http_app()
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            end = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() > end:
                    raise RuntimeError("The spare copy of the records didn't start.")
                time.sleep(0.02)
            port = server.servers[0].sockets[0].getsockname()[1]
            yield f"http://127.0.0.1:{port}/mcp", token
        finally:
            server.should_exit = True
            thread.join(timeout=5)
