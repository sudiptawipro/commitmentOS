# CommitmentOS

A shared memory for a company's AI agents: promises, who is handling what, decisions with their reasons, what was learned about a customer, and plans in progress. Agents reach it through one MCP server, and the server applies the rules before anything is saved.

The demo company is Ovenly, which sells and installs commercial ovens, and its customer Nimbus Kitchens. Every company, person and number here is made up.

Work in progress: the build lands in small pull requests, in the order of the feature list.

## Layout

```
docker-compose.yml        Neo4j 5 Community, 1 GB heap, data in ./data
src/commitmentos/         core: graph store, commitments, rules, server (no pack imports)
packs/accounts/           customer-accounts pack: Ovenly's seed data, install-area list, pack tools
files/install_areas.json  the local file: districts Ovenly installs in
tests/                    contract tests (in memory by default, -m neo4j for Neo4j)
```

## Setup on a Mac

You need Docker Desktop and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env          # then change the tokens and the Neo4j password
docker compose up -d          # Neo4j on localhost:7687, browser on localhost:7474
uv sync                       # installs the exact pinned versions
uv run ovenly reset           # empty graph, demo seed, default install-area list
uv run ovenly check inv-881   # what is linked to invoice 881
```

## Tests

```bash
uv run pytest -q              # in-memory store, no Docker, no network
uv run pytest -q -m neo4j     # the same store tests against Neo4j (start it first)
```
