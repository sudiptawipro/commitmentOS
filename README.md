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
tests/                    store tests and MCP contract tests (in memory by default, -m neo4j for Neo4j)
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

## The MCP server

```bash
uv run ovenly serve           # http://127.0.0.1:8765/mcp, Streamable HTTP
uv run ovenly pincode 560034  # checks the pincode lookup answers from this machine
```

Each agent sends its own bearer token from `.env`; the server maps the token to the agent and its team, so the prompt has no say in who is calling.

| Tool | Part | What it does |
|---|---|---|
| whoami | core | The caller's agent id, team and whether it may write |
| memory_check | core | Every live commitment linked to a customer, order, invoice or ticket |
| commitment_record | core | Writes a promise, handling item, decision, lesson, plan or note; takes a request_id |
| commitment_update | core | Changes one, with expected_version |
| commitment_close | core | Closes one as kept or withdrawn |
| approval_request | core | Asks the owning team's head; returns the approval id, status pending |
| customer_read | pack | Orders, invoices, tickets and contact details from the seeded systems |
| invoice_send | pack | Sends an invoice; refuses a line that breaks a live promise |
| account_hold | pack | Puts an account on hold; refuses one that crosses another team's plan |
| pincode_lookup | pack, internet | Gets a pincode's district online (India Post), then checks it against the install-area list |
| install_area_add | pack, local file | Adds a district to files/install_areas.json, or updates it |
| install_area_read | pack, local file | Reads the list |
| install_area_remove | pack, local file | Removes a district |

Every refusal has one shape, and `next_action` says what to do next:

```json
{"ok": false,
 "error": {"error_code": "PROMISE_IN_FORCE",
           "message": "sales-agent promised: Free installation on the 40-oven order (pending). Billing ₹15,000 for installation would break it.",
           "retryable": false,
           "next_action": {"instruction": "Don't bill installation. Send the invoice again without that line.",
                           "tool": "invoice_send",
                           "arguments": {"invoice_id": "inv-902", "lines": [{"item": "ovens", "what": "40 commercial ovens, balance 50%", "amount": 1200000}]}},
           "details": {"promise_id": "c-...", "owner": "sales", "made_by": "sales-agent", "status": "pending"}}}
```

If the India Post API can't be reached, set `PINCODE_SOURCE=offline` in `.env`: the same tool then answers from a small built-in table of the demo's pincodes. `PINCODE_FAULT=timeout` makes the lookup time out on purpose, for a planned take.

## Tests

```bash
uv run pytest -q              # in-memory store, no Docker, no network
uv run pytest -q -m neo4j     # the same tests against Neo4j (start it first)
```
