# CommitmentOS TDD

Dec 26, 2026 · @Sudipta

This is how CommitmentOS is built. Why it exists, the five gaps, who uses it and what counts as done are in the [CommitmentOS PRD](https://claude.ai/artifact/FD4eat9hbuY9Dcjp9D9EPY) and are not repeated here.

## Architecture

*Diagram: Every agent reaches the shared memory through one MCP server (CommitmentOS architecture · 7 agent panes, 1 server, 1 graph)*

Agent console · web page, one pane per department agent · started by a person or by an event\
Memory and Approvals screens · Prefab page served by the server · a department head approves or declines here\
Agent runner · one MCP client per pane, each with its own token · the model picks tools and follows next\_action\
MCP over HTTP\
HTTP, approver sign-in\
CommitmentOS MCP server · tools, rules, errors with next\_action, approvals, history · the core package, with the customer-accounts pack plugged in\
Cypher\
files\
HTTPS\
Neo4j Community · the shared memory graph · in Docker, data in ./data\
install\_areas.json · the districts Ovenly installs in · add, read, update, remove\
Pincode lookup · public India Post API · which district is this pincode in?

Agents never touch the graph directly. Every read and write goes through the server, which applies the rules before anything is saved. Approvals arrive on a separate HTTP route that needs a department head’s sign-in, so no MCP tool can approve anything.

## Components

| Component | Job | Built with |
| --- | --- | --- |
| Agent console | One pane per agent (Sales, Support, Account, Billing, Collections, Installation, Auditor). A pane is started by typing, or by a seeded event such as “invoice 881 is overdue” | A small web page served by the runner |
| Agent runner | Runs each pane’s agent loop with its own MCP client and token. Caps a run at 15 steps and 20 tool calls | Python, FastAPI, fastmcp.Client; Gemini Flash by default behind a model adapter |
| MCP server | Exposes the tools, maps each token to an agent, turns every refusal into the error envelope | FastMCP 4.2.11 over Streamable HTTP on localhost:8765/mcp |
| Rules | The checks below, in one service layer that every tool calls | Python, core package |
| Graph store | Saves and walks the shared memory. A GraphStore interface with a Neo4j adapter and an in-memory adapter for tests | neo4j Python driver; Neo4j 5 Community in Docker, heap capped at 1 GB |
| Approvals route | Takes a head’s approve or decline. Re-checks the target’s version before applying | FastAPI route on the same server, approver cookie |
| Screens | The shared memory of one customer, and the Approvals queue | prefab-ui 0.22.0, served as a browser page |
| Customer-accounts pack | Customers, orders, invoices, tickets and contacts as seeded stand-ins for the company’s systems; the pack’s tools | Python package in packs/accounts |

Pin fastmcp, prefab-ui and mcp 2.4.1 to exact versions; Prefab is young and changes often.

## Graph model

The question every agent asks is “what is linked to this?”. That is a walk from one node to its neighbours, which is what a graph database does in one query. Neo4j Community is the pick: Kuzu was archived in October 2025, and LadybugDB, its fork, is still young.

**Core nodes:** Agent, Team, Person (a department head), Commitment, Approval, Event.\
**Pack nodes:** Customer, Order, Invoice, Ticket.

A Commitment has a kind:

| Kind | Example | Must carry |
| --- | --- | --- |
| promise | Free installation on the 40-oven order | what, ends when |
| handling | Support is on the late-delivery complaint | since |
| decision | ₹10,000 goodwill credit | reason |
| learned | Don’t call between 12 and 3 | when it applies |
| plan | Extra week on invoice 881 | when it happens |
| note | “An ₹8,000 refund is fine”, left on a handling item | the item it is on |

Every Commitment also has id, status (pending, in\_force, kept, closed, declined), version, request\_id and created\_at.

**Links:** (Agent)-\[:MADE\]->(Commitment), (Commitment)-\[:ABOUT\]->(Customer, Order, Invoice or Ticket), (Commitment)-\[:OWNED\_BY\]->(Team), (Commitment)-\[:AGREED\_BY\]->(Person), (Order or Invoice or Ticket)-\[:FOR\]->(Customer), (Team)-\[:HEADED\_BY\]->(Person), (Approval)-\[:TARGETS\]->(Commitment), (Approval)-\[:DECIDED\_BY\]->(Person), (Event)-\[:ON\]->(Commitment).

The check before acting is one query:

```cypher
MATCH (s {id: $subject})-[:FOR*0..2]-(t)<-[:ABOUT]-(c:Commitment)
WHERE c.status IN ['pending', 'in_force']
MATCH (c)<-[:MADE]-(a:Agent), (c)-[:OWNED_BY]->(team:Team)
OPTIONAL MATCH (c)-[:AGREED_BY]->(p:Person)
RETURN c, a.id AS made_by, team.id AS owner, p.id AS agreed_by
```

From an invoice it reaches the order and the customer, so the billing agent finds the installation promise made on the order.

## Tools

Fourteen tools. Each returns {“ok”: true, ...} or the error envelope below.

| Tool | Part | What it does |
| --- | --- | --- |
| whoami | core | The caller’s agent id, team and whether it may write |
| memory\_check | core | Every live commitment linked to a customer, order, invoice or ticket |
| commitment\_record | core | Writes a promise, handling, decision, learned, plan or note; takes a request\_id |
| commitment\_update | core | Changes one, with expected\_version |
| commitment\_close | core | Closes one as kept or withdrawn |
| approval\_request | core | Asks the owning team’s head; returns the approval id and status pending |
| install\_area\_add | pack, local file | Adds a district to the install-area list, or updates it if it is already listed |
| install\_area\_read | pack, local file | Reads the list |
| install\_area\_remove | pack, local file | Removes a district from the list |
| show\_memory | core, Prefab | Returns the screens for one customer and their browser link |
| pincode\_lookup | pack, internet | Gets a pincode’s district online, then checks it against the install-area list |
| customer\_read | pack | Orders, invoices, tickets and contact details from the seeded systems |
| invoice\_send | pack | Sends an invoice; checks linked promises first |
| account\_hold | pack | Puts an account on hold; checks linked plans first |

The two pack actions call the core’s check themselves, so the agent cannot skip it. The pack also checks every promise of free installation against the install-area list. Gap 4 is the one case that depends on the agent checking: memory\_check returns “don’t call between 12 and 3”, and the system prompt tells every agent to check before contacting a customer.

## Rules and errors

The rules run in this order on every write:

1. **Who are you:** an unknown token gets UNAUTHENTICATED.
2. **May you write:** the auditor gets PERMISSION\_DENIED\_READ\_ONLY, and so does any agent other than the installation agent that tries to change the install-area list.
3. **Is it yours:** changing a commitment another team owns gets OWNER\_APPROVAL\_REQUIRED.
4. **Does it cross something:** a pack action that breaks a live promise gets PROMISE\_IN\_FORCE; one that cuts across another team’s plan gets CROSSES\_PLAN; a free-installation promise for a district not on the list gets OUTSIDE\_INSTALL\_AREA.
5. **Is someone on it:** a second handling item on the same subject gets ALREADY\_HANDLED, with who and since when.
6. **Is it complete:** a decision with no reason gets REASON\_REQUIRED.
7. **Is it current:** a stale expected\_version gets VERSION\_CONFLICT.
8. **Is it over the limit:** a promise of ₹15,000 or more, or a credit of ₹10,000 or more, is saved as pending and an approval is opened.

Every refusal has the same shape, and next\_action is what the agent should do next:

```json
{
  "ok": false,
  "error": {
    "error_code": "CROSSES_PLAN",
    "message": "Sales plans an extra week on invoice 881 as part of a new order.",
    "retryable": false,
    "next_action": {
      "instruction": "Don't hold the account. Ask the Sales head.",
      "tool": "approval_request",
      "arguments": {"target_id": "c-881-extra-week", "action": "account_hold", "reason": "invoice 881 is 6 days overdue"}
    },
    "details": {"owner": "sales", "made_by": "sales-agent"}
  }
}
```

| Code | next\_action |
| --- | --- |
| PROMISE\_IN\_FORCE | Resend without the broken line, with the arguments filled in |
| CROSSES\_PLAN, OWNER\_APPROVAL\_REQUIRED | Call approval\_request |
| OUTSIDE\_INSTALL\_AREA | Offer paid installation instead |
| ALREADY\_HANDLED | Leave a note with commitment\_record |
| REASON\_REQUIRED | Record again with a reason |
| VERSION\_CONFLICT | Read with memory\_check, then apply the change again |
| PERMISSION\_DENIED\_READ\_ONLY, UNAUTHENTICATED | Stop; don’t retry |
| UPSTREAM\_TIMEOUT | Retry once; retryable is true |
| UPSTREAM\_ERROR, VALIDATION\_ERROR, NOT\_FOUND | Fix the input the message names |

Creates are idempotent: a second commitment\_record with the same request\_id returns the first result with replayed: true and writes nothing. Each write runs in one Neo4j transaction that also writes its Event.

## Identities and approvals

Each pane’s client sends a bearer token from .env: SALES\_TOKEN, SUPPORT\_TOKEN, ACCOUNT\_TOKEN, BILLING\_TOKEN, COLLECTIONS\_TOKEN, INSTALL\_TOKEN and AUDITOR\_TOKEN. The server maps the token to an Agent and its Team; the prompt has no say. The auditor can call every read tool and nothing else.

Department heads sign in to the Approvals screen with their own approver token, which sets a cookie. An approval works like this:

1. approval\_request creates an Approval linked to its target and to the head of the team that owns it.
2. The head opens the Approvals screen and sees what is at stake, such as the invoice and the order at risk.
3. Approve or decline posts to the approvals route with the cookie, not through MCP.
4. On approve, the server re-checks the target’s version and applies the action. If the target changed, the approval expires and the screen says why.
5. The agent learns the outcome the next time it calls memory\_check.

An agent cannot approve because no MCP tool approves and the route needs a head’s cookie. A Prefab button runs in the agent’s MCP session, which is why approvals do not go through one.

## Screens

show\_memory returns a Prefab app for one customer and the link http://localhost:8765/screens/customer/&#60;id>. The console is not an MCP Apps host, so the page opens in a browser tab; rendering it inside the console is a later item.

Tabs: Overview (counts and the live list), Promises, Being handled, Decisions, Learned, Plans, History (every Event: who, what, when, who agreed) and Approvals (cards with what is at stake, and the approve and decline buttons for a signed-in head).

## Internet tool

pincode\_lookup asks the public India Post pincode API for the district and state, then reads the install-area list to say whether Ovenly installs in that district. It fits the story because the sales agent’s promise of free installation is only safe for an address Ovenly installs at. Timeout 3 seconds, one-day cache, and a fault switch that returns UPSTREAM\_TIMEOUT for the video. The first build step checks the API answers from the Mac; if it doesn’t, another keyless lookup goes behind the same tool.

## Local file

The local file is Ovenly’s install-area list, files/install\_areas.json: one entry per district, with its state and any note, such as “installs from March”. The installation agent changes it with install\_area\_add and install\_area\_remove; every agent and the auditor can read it. pincode\_lookup reads it on every call, so a change takes effect on the next lookup. A write goes to a temporary file first and then replaces the old one, so a half-written list is never read.

## Agent runner

Each run is one loop: send the pane’s message and the tool list to the model, run the tool it picks, add the result, repeat until it answers or hits the cap.

- The system prompt says: check memory\_check before acting on a customer; write after promising, planning or deciding; when a result has next\_action, do it before replying.
- Arguments are checked against each tool’s schema before the call.
- Only errors marked retryable are retried, after 3 and 8 seconds, with the same request\_id. A create whose reply was lost is retried the same way, and comes back replayed.
- Every step goes to logs/run-\<id>.jsonl: the model’s choice, the call, the result and the time.

## Tests

Contract tests call the tools directly on the in-memory store, with no model and no network (the pincode API is faked). `pytest -m neo4j` runs the same tests against Neo4j in Docker.

| Test | Proves |
| --- | --- |
| test\_whoami | A token maps to its agent and team |
| test\_unknown\_token | UNAUTHENTICATED |
| test\_auditor\_read\_only | Every write tool refuses the auditor |
| test\_invoice\_keeps\_promise | invoice\_send gets PROMISE\_IN\_FORCE with next\_action |
| test\_second\_handler | ALREADY\_HANDLED names who and since |
| test\_decision\_needs\_reason | REASON\_REQUIRED |
| test\_other\_team\_needs\_approval | OWNER\_APPROVAL\_REQUIRED |
| test\_hold\_crosses\_plan | account\_hold gets CROSSES\_PLAN and next\_action approval\_request |
| test\_agent\_cannot\_approve | The approvals route refuses an agent token |
| test\_version\_conflict | A stale write is refused |
| test\_create\_is\_idempotent | The same request\_id returns the first result |
| test\_install\_area\_crud | Add, read, update and remove a district; after the remove, a free-installation promise there gets OUTSIDE\_INSTALL\_AREA |
| test\_pincode\_timeout | UPSTREAM\_TIMEOUT, retryable |
| test\_architecture | Nothing in src/commitmentos imports from packs/ |

pytest -q writes tests/output.txt, which is committed.

## Repo layout

One repo, sudiptawipro/commitmentOS. A second pack would be another folder under packs/; splitting into two repos only makes sense once the core is published as a library.

```text
commitmentOS/
  docker-compose.yml        Neo4j Community, pinned tag
  pyproject.toml
  .env.example              tokens, model key
  src/commitmentos/         core: server, rules, errors, graph store, approvals, screens
  packs/accounts/           customer-accounts pack: seed data, pincode_lookup, install-area tools, customer_read, invoice_send, account_hold
  agent/                    runner and console
  tests/                    contract tests, output.txt
  files/                    install_areas.json, the local file
  logs/                     run logs
  README.md                 setup, tool list, demo steps
```

## Features to track

**Must**

- [ ] Neo4j in Docker and the GraphStore interface with both adapters
- [ ] The six commitment kinds, links and the check query
- [ ] The fourteen tools
- [ ] The eight rules and the error envelope on every refusal
- [ ] Idempotent creates and one Event per write
- [ ] Approvals route and screen with approver sign-in
- [ ] Prefab screens for one customer
- [ ] Agent console and runner with seven panes and run logs
- [ ] Seed data for Ovenly and Nimbus Kitchens
- [ ] Fourteen tests and committed output
- [ ] README and demo video

**Should**

- [ ] The five PRD stories as seeded scenarios, one click each in the console
- [ ] A link view of one customer’s memory, drawn with Prefab’s Mermaid component

**Later:** rendering the screens inside the console, a second pack, real sign-in.

## Risks

| Risk | What we do |
| --- | --- |
| The model skips memory\_check | The pack actions check on the server anyway; for gap 4, the system prompt line and one retry of the beat |
| The model ignores next\_action | System prompt line: do next\_action before replying |
| The pincode API is slow or down on camera | Cache, warm it before recording, fault switch for a planned take |
| Neo4j and the recorder compete for 16 GB | Heap capped at 1 GB; tests run on the in-memory store |
| Prefab changes under us | Exact version pins |
