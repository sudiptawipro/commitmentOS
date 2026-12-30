"""One name for each of the four teams and the auditor, everywhere a person reads it.

The table is the one at the top of the demo's expected-state page. A test fails if an old
name, such as Billing for Finance, shows up again in text a person reads."""

from __future__ import annotations

import json
import re
from pathlib import Path

from commitmentos_accounts.seed import ORG

from commitmentos_agent.console import load_config

ROOT = Path(__file__).resolve().parents[2]

# pane id: (team, person, agent, head)
TEAMS = {
    "sales": ("Sales", "Ravi", "Sales agent", "Sales head"),
    "support": ("Customer care", "Meera", "Customer care agent", "Customer care head"),
    "billing": ("Finance", "Anita", "Finance agent", "Finance head"),
    "install": ("Installation", "Suresh", "Installation agent", "Installation lead"),
    "auditor": ("Audit", "Lata", "Auditor", "Audit lead"),
}
OLD_NAMES = [r"\bBilling\b", r"\bbilling agent\b", r"\bAccounts\b", r"\bAccount manager agent\b",
             r"\bAccount team\b", r"\bCollections\b", r"\bSupport (head|agent|team)\b", r"\bKabir\b", r"\bImran\b"]
UI_FILES = [
    "agent/commitmentos_agent/static/console.html",
    "agent/commitmentos_agent/static/console.js",
    "agent/commitmentos_agent/static/agents.js",
    "agent/commitmentos_agent/static/wire.js",
    "agent/commitmentos_agent/static/map.js",
    "agent/commitmentos_agent/static/hood.js",
    "agent/commitmentos_agent/static/insights.html",
    "agent/commitmentos_agent/static/steps.js",
    "agent/commitmentos_agent/runner.py",
    "src/commitmentos/screens.py",
    "src/commitmentos/insights.py",
    "src/commitmentos/rules.py",
    "src/commitmentos/server.py",
    "packs/accounts/commitmentos_accounts/tools.py",
    "packs/accounts/commitmentos_accounts/answer.py",
    "packs/accounts/commitmentos_accounts/decision.py",
    "packs/accounts/commitmentos_accounts/report.py",
    "controlplane/commitmentos_controlplane/page.html",
    "controlplane/commitmentos_controlplane/architecture.html",
    "README.md",
]


def _person_text(value, key=""):
    """Every string in panes.json that a person reads (not ids, tokens or tool names)."""
    if key in ("id", "token_env", "tools", "pane", "approver", "tool_ok", "no_tool_ok", "tool_called", "code", "wrote"):
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for v in value:
            yield from _person_text(v, key)
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _person_text(v, k)


def test_every_pane_uses_the_one_name_for_its_team():
    panes = {p["id"]: p for p in load_config()["panes"]}
    assert set(panes) == set(TEAMS)
    # The Warranty agent has no pane: it joins from the Agents page.
    agents = {a.team: a.name for a in ORG.agents if a.id != "warranty-agent"}
    teams = {t.id: t for t in ORG.teams}
    team_of_pane = {"sales": "sales", "support": "support", "billing": "finance",
                    "install": "installation", "auditor": "audit"}
    for pane_id, (team, person, agent, head) in TEAMS.items():
        p = panes[pane_id]
        assert (p["team_name"], p["person"], p["title"]) == (team, person, agent), pane_id
        t = teams[team_of_pane[pane_id]]
        assert t.name == team and t.head_name == head, pane_id
        assert agents[t.id] == agent, pane_id


def test_no_old_team_name_in_text_a_person_reads():
    texts = {"panes.json": "\n".join(_person_text(load_config()))}
    for rel in UI_FILES:
        texts[rel] = (ROOT / rel).read_text(encoding="utf-8")
    for where, text in texts.items():
        for pattern in OLD_NAMES:
            hit = re.search(pattern, text)
            assert hit is None, f"{where} still says {hit.group(0)!r}"


def test_the_beats_name_teams_the_same_way():
    for beat in load_config()["beats"]:
        assert "Billing" not in json.dumps(beat, ensure_ascii=False)


def test_the_page_and_the_server_agree_on_what_counts_as_blocked_by_a_rule():
    from commitmentos.insights import MEMORY_RULES

    js = (ROOT / "agent/commitmentos_agent/static/steps.js").read_text(encoding="utf-8")
    listed = re.search(r"const MEMORY_RULES = new Set\(\[(.*?)\]\)", js, re.S).group(1)
    assert set(re.findall(r'"([A-Z_]+)"', listed)) == MEMORY_RULES
