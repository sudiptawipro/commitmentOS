"""The install-area list, kept in the graph.

On a laptop the list is files/install_areas.json. A serverless host's disk is
read-only and not shared between copies, so here it is one node in the graph.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from commitmentos.errors import Refusal
from commitmentos.store.base import GraphStore, GraphTx
from commitmentos_accounts.install_areas import DEFAULT_AREAS, InstallAreas

LIST_ID = "install-area-list"

# The list before and after each edit made inside undo_on_error.
_edits: ContextVar[list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] | None] = ContextVar("edits", default=None)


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
        if node is None:  # never an empty list, which would say Ovenly installs nowhere
            raise Refusal(
                "INTERNAL_ERROR", "The install-area list is missing, so nobody can tell where Ovenly installs.",
                instruction="Stop. Don't promise or refuse an installation from this. Tell the person the "
                            "install-area list must be put back first.",
            )
        return list(node.get("areas") or [])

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

    def _edit(self, change: str, *args: Any, **kwargs: Any) -> Any:
        with self._store.transaction() as tx:
            tx.lock(LIST_ID)
            areas = _InTx(tx)
            before = areas.read()
            result = getattr(areas, change)(*args, **kwargs)
            after = areas.read()
        edits = _edits.get()
        if edits is not None:
            edits.append((before, after))
        return result

    def upsert(self, *args: Any, **kwargs: Any) -> tuple[dict[str, Any], bool]:
        return self._edit("upsert", *args, **kwargs)

    def remove(self, district: str) -> dict[str, Any] | None:
        return self._edit("remove", district)

    @contextmanager
    def undo_on_error(self) -> Iterator[None]:
        """Take back this block's own edits if it fails. Other districts are left as they are now,
        because another copy of the server may have changed them meanwhile."""
        edits: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = []
        token = _edits.set(edits)
        try:
            yield
        except BaseException:
            if edits:
                self._take_back(edits)
            raise
        finally:
            _edits.reset(token)

    def _take_back(self, edits: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]]) -> None:
        with self._store.transaction() as tx:
            tx.lock(LIST_ID)
            areas = _InTx(tx)
            current = {a["district"]: a for a in areas.read()}
            for before, after in reversed(edits):
                old, new = ({a["district"]: a for a in side} for side in (before, after))
                for district in old.keys() | new.keys():
                    if old.get(district) != new.get(district) and current.get(district) == new.get(district):
                        if district in old:
                            current[district] = old[district]
                        else:
                            current.pop(district, None)
            areas._write(list(current.values()))

    def reset(self) -> None:
        with self._store.transaction() as tx:
            _InTx(tx)._write([dict(a) for a in DEFAULT_AREAS])
