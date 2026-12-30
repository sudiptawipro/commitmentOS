"""The install-area list, kept in the graph.

On a laptop the list is files/install_areas.json. A serverless host's disk is
read-only and not shared between copies, so here it is one node in the graph.
"""

from __future__ import annotations

from typing import Any

from commitmentos.store.base import GraphStore, GraphTx
from commitmentos_accounts.install_areas import DEFAULT_AREAS, InstallAreas

LIST_ID = "install-area-list"


class _Place:
    """Stands where the file's path stands in tool replies."""

    def __init__(self, store: GraphStore) -> None:
        self._store = store

    def __str__(self) -> str:
        return "the install-area list in the shared graph"

    def exists(self) -> bool:
        with self._store.transaction() as tx:
            return tx.get(LIST_ID) is not None


class _InTx(InstallAreas):
    """The list inside one transaction, so a read and the write after it can't interleave."""

    def __init__(self, tx: GraphTx) -> None:
        self._tx = tx

    def read(self) -> list[dict[str, Any]]:
        node = self._tx.get(LIST_ID)
        return list(node.get("areas") or []) if node else []

    def _write(self, areas: list[dict[str, Any]]) -> None:
        props = {"id": LIST_ID, "areas": sorted(areas, key=lambda a: a["district"].lower())}
        if self._tx.get(LIST_ID) is None:
            self._tx.create("InstallAreaList", props)
        else:
            self._tx.update(LIST_ID, props)


class GraphInstallAreas(InstallAreas):
    def __init__(self, store: GraphStore) -> None:
        self._store = store
        self.path = _Place(store)  # type: ignore[assignment]

    def read(self) -> list[dict[str, Any]]:
        with self._store.transaction() as tx:
            return _InTx(tx).read()

    def upsert(self, district: str, state: str, note: str = "",
               aliases: list[str] | None = None) -> tuple[dict[str, Any], bool]:
        with self._store.transaction() as tx:
            tx.lock(LIST_ID)
            return _InTx(tx).upsert(district, state, note, aliases)

    def remove(self, district: str) -> dict[str, Any] | None:
        with self._store.transaction() as tx:
            tx.lock(LIST_ID)
            return _InTx(tx).remove(district)

    def reset(self) -> None:
        with self._store.transaction() as tx:
            _InTx(tx)._write([dict(a) for a in DEFAULT_AREAS])
