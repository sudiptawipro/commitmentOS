"""Settings for the hosted server. It refuses to start with a missing, sample, short or repeated secret."""

from __future__ import annotations

import base64
import hashlib
import hmac
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

AGENT_TOKENS = ("SALES_TOKEN", "SUPPORT_TOKEN", "BILLING_TOKEN", "INSTALL_TOKEN", "AUDITOR_TOKEN")
HEAD_TOKENS = ("SALES_HEAD_TOKEN", "SUPPORT_HEAD_TOKEN", "FINANCE_HEAD_TOKEN", "INSTALL_LEAD_TOKEN")
SECRETS = (*AGENT_TOKENS, *HEAD_TOKENS, "ADMIN_TOKEN", "SESSION_SECRET")
MIN_SECRET = 32


def warranty_token(secret: str) -> str:
    """The Warranty agent's token. It joins later, from the portal, so it isn't one of the settings."""
    made = hmac.new(secret.encode(), b"warranty-agent token", hashlib.sha256).digest()
    return "cos_live_" + base64.urlsafe_b64encode(made).decode().rstrip("=")


class ConfigError(Exception):
    """The settings aren't safe to go online with. The message names settings, never values."""


@dataclass(frozen=True)
class Config:
    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str = field(repr=False)
    neo4j_database: str | None
    session_secret: str = field(repr=False)
    tokens: dict[str, str] = field(repr=False)
    public_url: str
    hosts: tuple[str, ...]  # the only Host names /mcp answers to
    screens: bool = False  # CommitmentOS's pages and the portal. They have no sign-in of their own.

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Config:
        problems = []
        # Aura's own credentials file says NEO4J_USERNAME; the repo's .env says NEO4J_USER.
        user = env.get("NEO4J_USERNAME") or env.get("NEO4J_USER") or ""
        uri = env.get("NEO4J_URI", "")
        password = env.get("NEO4J_PASSWORD", "")
        for name, value in (("NEO4J_URI", uri), ("NEO4J_USERNAME", user), ("NEO4J_PASSWORD", password)):
            if not value:
                problems.append(f"{name} is missing")
        if uri and not uri.startswith(("neo4j+s://", "bolt+s://")):
            problems.append("NEO4J_URI must start with neo4j+s:// so the connection is encrypted")
        seen: dict[str, str] = {}
        for name in SECRETS:
            value = env.get(name, "")
            if not value:
                problems.append(f"{name} is missing")
            elif value.startswith("change-me") or len(value) < MIN_SECRET:
                problems.append(f"{name} must be a random value of {MIN_SECRET} characters or more")
            elif value in seen:
                problems.append(f"{name} is the same as {seen[value]}")
            else:
                seen[value] = name
        if problems:
            raise ConfigError("; ".join(problems))
        given = [env.get("VERCEL_PROJECT_PRODUCTION_URL"), env.get("VERCEL_BRANCH_URL"), env.get("VERCEL_URL")]
        hosts = [host for host in given if host]
        public_url = (env.get("PUBLIC_URL") or f"https://{hosts[0] if hosts else 'localhost'}").rstrip("/")
        screens = env.get("SCREENS_BEHIND_VERCEL_LOGIN", "").strip().lower() == "yes"
        tokens = {name: env[name] for name in (*AGENT_TOKENS, *HEAD_TOKENS, "ADMIN_TOKEN")}
        if screens:
            tokens["WARRANTY_TOKEN"] = warranty_token(env["SESSION_SECRET"])
        return cls(
            neo4j_uri=uri, neo4j_user=user, neo4j_password=password,
            neo4j_database=env.get("NEO4J_DATABASE") or None,
            session_secret=env["SESSION_SECRET"],
            tokens=tokens,
            public_url=public_url,
            hosts=tuple(dict.fromkeys([urlsplit(public_url).netloc, *hosts])),
            screens=screens,
        )
