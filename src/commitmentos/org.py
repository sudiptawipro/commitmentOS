"""Teams, their heads and their agents.

A pack describes its organisation with these specs; the core writes them to
the graph and maps each token to an agent or a head.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from commitmentos.store.base import GraphTx, Node


@dataclass(frozen=True)
class TeamSpec:
    id: str
    name: str
    head_id: str
    head_name: str
    head_token_env: str | None = None
    # Values at or above these need the team head: {"promise": 15000}
    limits: dict[str, int] = field(default_factory=dict)
    # The kinds this team's agents may record; None means every kind.
    kinds: tuple[str, ...] | None = None


@dataclass(frozen=True)
class AgentSpec:
    id: str
    name: str
    team: str
    token_env: str
    started_by: str
    read_only: bool = False
    # Extra rights a pack checks, such as "install_areas"
    rights: tuple[str, ...] = ()


@dataclass(frozen=True)
class OrgSpec:
    teams: tuple[TeamSpec, ...]
    agents: tuple[AgentSpec, ...]

    def team(self, team_id: str) -> TeamSpec:
        return next(t for t in self.teams if t.id == team_id)


def upsert(tx: GraphTx, label: str, props: dict[str, Any]) -> Node:
    """Create the node, or update it if it is already there."""
    if tx.get(props["id"]) is None:
        return tx.create(label, props)
    return tx.update(props["id"], props)


def apply_org(tx: GraphTx, spec: OrgSpec) -> None:
    for team in spec.teams:
        upsert(tx, "Person", {"id": team.head_id, "name": team.head_name, "team": team.id})
        props = {"id": team.id, "name": team.name, "limits": dict(team.limits)}
        if team.kinds is not None:
            props["kinds"] = list(team.kinds)
        upsert(tx, "Team", props)
        tx.link(team.id, "HEADED_BY", team.head_id)
    for agent in spec.agents:
        upsert(
            tx,
            "Agent",
            {
                "id": agent.id,
                "name": agent.name,
                "team": agent.team,
                "read_only": agent.read_only,
                "started_by": agent.started_by,
                "rights": list(agent.rights),
            },
        )
        tx.link(agent.id, "MEMBER_OF", agent.team)


@dataclass(frozen=True)
class Caller:
    """Who is calling a tool. Set by the server from the token, never by the prompt."""

    agent_id: str
    name: str
    team: str
    read_only: bool
    rights: tuple[str, ...] = ()

    def may(self, right: str) -> bool:
        return right in self.rights


@dataclass(frozen=True)
class Approver:
    person_id: str
    name: str
    team: str


class Identities:
    """Maps bearer tokens to agents and to department heads."""

    def __init__(self, spec: OrgSpec, tokens: dict[str, str] | None = None) -> None:
        """tokens maps an env name (SALES_TOKEN) to its value; defaults to os.environ."""
        source = tokens if tokens is not None else dict(os.environ)
        # ADMIN_TOKEN guards the demo reset route; agents and heads can't use it.
        self.admin_token: str | None = source.get("ADMIN_TOKEN") or None
        self._agents: dict[str, Caller] = {}
        self._heads: dict[str, Approver] = {}
        for agent in spec.agents:
            value = source.get(agent.token_env)
            if value:
                self._agents[value] = Caller(
                    agent.id, agent.name, agent.team, agent.read_only, tuple(agent.rights)
                )
        for team in spec.teams:
            if team.head_token_env and source.get(team.head_token_env):
                self._heads[source[team.head_token_env]] = Approver(
                    team.head_id, team.head_name, team.id
                )

    def is_admin(self, token: str | None) -> bool:
        return bool(self.admin_token) and token == self.admin_token

    def agent(self, token: str | None) -> Caller | None:
        return self._agents.get(token or "")

    def head(self, token: str | None) -> Approver | None:
        return self._heads.get(token or "")
