"""Builds the Ovenly server: the CommitmentOS core with the customer-accounts pack."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from commitmentos.org import Identities
from commitmentos.server import CommitmentServer
from commitmentos.store.base import GraphStore

from commitmentos_accounts.install_areas import InstallAreas
from commitmentos_accounts.pincode import PincodeClient
from commitmentos_accounts.seed import ORG
from commitmentos_accounts.tools import AccountsPack


def build_server(
    store: GraphStore,
    tokens: dict[str, str] | None = None,
    areas: InstallAreas | None = None,
    pincode: PincodeClient | None = None,
    today: Callable[[], date] = date.today,
) -> CommitmentServer:
    core = CommitmentServer(store, Identities(ORG, tokens), name="CommitmentOS (Ovenly)")
    pack = AccountsPack(areas=areas, pincode=pincode, today=today)
    pack.register(core)
    core.pack = pack  # type: ignore[attr-defined]
    return core
