# CommitmentOS design

Why CommitmentOS exists and how it is built. The beats, setup and assignment checklist are in the [README](../../README.md). Every company, person and number in this project is made up.

## Why

Companies are giving each department its own AI agent. Each agent remembers its own conversations and nothing else. The systems underneath are fine: the sales tool, the help desk and the billing system all save their records. What doesn't travel is what each agent knows: what it promised, what it's working on, why it decided something and what it learned about the customer. Between people, that travels in a word at the next desk. Between agents, nothing carries it.

| Gap | What happens at Ovenly | What CommitmentOS does |
| --- | --- | --- |
| 1. A promise made in a conversation lands nowhere | Sales tells Nimbus installation is free. Finance later bills ₹15,000 for it | The promise is written down where it is made. An invoice that breaks it is refused |
| 2. Nobody knows someone is already on it | Customer care takes the late-oven complaint and gives a credit; Sales answers the founder's email with a second offer | The second agent sees who has it and that a credit covers it, and leaves a note. A second offer is refused |
| 3. A decision gets undone because the reason was lost | At month end Finance sees a ₹10,000 credit with no reason and takes it back | A decision can't be saved without its reason. Only the team that made it can undo it, or its head must agree |
| 4. The customer has to say it again | Nimbus tells Customer care "don't call between 12 and 3"; Finance books a reminder call at 1:30 | What one agent learns comes back to every agent that checks before acting |
| 5. Agents work against each other's plans | Finance puts Nimbus on hold while Sales is closing a 60-oven order | Plans are visible before they happen. An action that crosses another team's plan goes to that team's head first |

Today's tools don't close these gaps:

| Approach | What it gives | What it misses |
| --- | --- | --- |
| Each agent's own memory | An agent that gets better at its own job | Nobody else can read it. A shared folder anyone can edit has no owners and no rules |
| Agents talking to each other (A2A) | A phone line between agents | Nothing is written down, an agent must know whom to ask, and every pair needs its own conversation |
| The company's systems, or one central database | A safe record of what was done | No row for a promise said in a chat, a plan not yet carried out or the reason for a credit, and nothing makes an agent look before it acts |

All three stay. CommitmentOS sits beside them.

## Who uses it

| Who | What they do |
| --- | --- |
| Four team agents: Sales (Ravi), Customer care (Meera), Finance (Anita), Installation (Suresh) | Started by a person typing in plain words. Check before acting, write after promising, planning or deciding |
| Department heads: Sales head, Customer care head, Finance head, Installation lead | Approve or decline a change that crosses something their team owns, or a promise or credit at or over the limit |
| The auditor (Lata) | Reads everything and changes nothing, from the portal or from her own Claude Desktop |

An agent never approves, and neither does the person who asked it. In the demo, one person plays every role.

## Scope

| In | Out |
| --- | --- |
| The five gaps for Ovenly's customer accounts, shown with Nimbus Kitchens | Real CRM, help desk or billing systems; seeded stand-ins play them |
| Four team agents and an auditor, plus a Warranty agent that can join | A2A itself; agents may use it, but it isn't built here |
| Approvals for department heads | Real sign-in; tokens are demo-grade |
| One pack and one company | More than one company |

## Architecture

```mermaid
flowchart LR
  subgraph People
    P[Ravi, Meera, Anita, Suresh<br/>type in the console]
    H[Department heads<br/>approve or decline]
    L[Lata, the auditor<br/>in Claude Desktop]
  end
  subgraph Console["Ovenly's portal :8766"]
    C[Team chats · Shared memory · Under the hood]
    R[Agent runner<br/>one MCP client and token per team<br/>Gemini picks the tools]
  end
  X["ovenly connect --as auditor<br/>stdio to HTTP, token from .env"]
  subgraph Server["CommitmentOS MCP server :8765"]
    T[15 tools · 2 prompts]
    RU[Rules and error envelope]
    A[Approvals route]
    S[Prefab screen and /data routes]
    PK[Customer-accounts pack<br/>tools, seed, rule list]
  end
  G[(Neo4j Community<br/>the shared memory)]
  F[[files/install_areas.json]]
  I((India Post pincode API<br/>Tavily web search))
  P --> C --> R -->|MCP over Streamable HTTP| T
  H -->|sign-in cookie, not MCP| A
  L --> X -->|MCP over Streamable HTTP| T
  C -->|reads| S
  T --> RU --> G
  A --> G
  PK -. plugs into .-> T
  T --> F
  T --> I
```

Agents never touch the graph directly. Every read and write goes through the server, which applies the rules before anything is saved. Approvals arrive on a separate HTTP route that needs a head's sign-in, so no MCP tool can approve anything.

## Components

| Component | Job | Built with |
| --- | --- | --- |
| Ovenly's portal (the console) | Admin: Agents, who connects and what each may do. Workspace: Team chats (one agent at a time, or all four side by side), Shared memory (Columns, Approvals, Map) and Under the hood (each run's MCP messages, played back). Prefab screens open beside the chat. The auditor and How it's built are in the Menu. Every view fits one laptop window | Starlette page served by the runner on localhost:8766 |
| Agent runner | Runs each team's agent loop with its own MCP client and token. Caps a run at 15 steps and 20 tool calls. Logs every step | Python, fastmcp.Client, Gemini behind a model adapter; models and retries set in .env |
| MCP server | Exposes the tools and prompts, maps each token to an agent, turns every refusal into the error envelope | FastMCP 4.2.11 over Streamable HTTP on localhost:8765/mcp, run by Uvicorn |
| Desktop connector | Lets Claude Desktop use the running server as one agent | `ovenly connect`: a FastMCP proxy from stdio to the server, with the agent's token read from .env |
| Rules | The checks below, in one service layer that every tool calls | Python, core package |
| Graph store | Saves and walks the shared memory. A GraphStore interface with a Neo4j adapter and an in-memory adapter for tests | neo4j Python driver; Neo4j 5 Community in Docker, heap capped at 1 GB |
| Approvals route | Takes a head's approve or decline, and re-checks the target's version before applying | Route on the same server, approver cookie |
| Prefab screens | The proof behind a promise, a head's approval card, the auditor's report, and one customer's shared memory | prefab-ui 0.22.0 |
| CommitmentOS's page | Adds Ovenly in one click: writes the demo tokens, resets the memory, starts the server and the portal, checks each agent | `uv run onboard`, controlplane/, on localhost:8760 |
| Customer-accounts pack | Customers, orders, invoices and tickets as seeded stand-ins for the company's systems; the pack's tools; the rule list for what goes into memory | Python package in packs/accounts |
| Auditor plugin | The connection and an audit-a-customer skill for Claude Code | plugins/commitmentos-auditor |

fastmcp, prefab-ui and mcp 2.4.1 are pinned to exact versions, because Prefab is young and changes often.

## Graph model

The question every agent asks is "what is linked to this?". That is a walk from one node to its neighbours, which is what a graph database does in one query.

**Core nodes:** Agent, Team, Person (a department head), Commitment, Approval, Event, Refusal.\
**Pack nodes:** Customer, Order, Invoice, Ticket.

A Commitment has a kind:

| Kind | Example | Must carry |
| --- | --- | --- |
| promise | Free installation on the 40-oven order | what, ends when |
| handling | Customer care is on the late-oven complaint | since |
| decision | ₹10,000 goodwill credit | reason |
| learned | Don't call between 12 and 3 | when it applies, who told us |
| plan | Extra week on invoice 881 | when it happens |
| note | A note for Meera, left on her handling item | the item it is on |

Every Commitment also has id, status (pending, in\_force, kept, closed, declined), version, request\_id and created\_at. A closed one also keeps closed\_by, closed\_at and closed\_reason, so an audit can read why it ended.

**Links:** (Agent)-\[:MADE\]->(Commitment), (Commitment)-\[:ABOUT\]->(Customer, Order, Invoice or Ticket), (Commitment)-\[:OWNED\_BY\]->(Team), (Commitment)-\[:AGREED\_BY\]->(Person), (Order or Invoice or Ticket)-\[:FOR\]->(Customer or Order), (Team)-\[:HEADED\_BY\]->(Person), (Approval)-\[:TARGETS\]->(Commitment), (Approval)-\[:ASSIGNED\_TO\]->(Person).

The check before acting is one query:

```cypher
MATCH (s {id: $subject})-[:FOR*0..2]-(t)<-[:ABOUT]-(c:Commitment)
WHERE c.status IN $statuses
MATCH (c)<-[:MADE]-(a:Agent), (c)-[:OWNED_BY]->(team:Team)
OPTIONAL MATCH (c)-[:AGREED_BY]->(p:Person)
RETURN c, a.id AS made_by, team.id AS owner, p.id AS agreed_by
```

From an invoice it reaches the order and the customer, so Finance finds the installation promise made on the order. The statuses are pending and in\_force, or also kept, closed and declined when an auditor asks for history.

## Tools and prompts

Fifteen tools. Each returns {"ok": true, ...} or the error envelope below.

| Tool | Part | What it does |
| --- | --- | --- |
| whoami | core | The caller's agent id, team and whether it may write |
| memory\_check | core | Everything in force linked to a customer, order, invoice or ticket, with approvals. With include\_closed, also what was kept, withdrawn or declined |
| commitment\_record | core | Writes a promise, handling, decision, learned, plan or note; takes a request\_id |
| commitment\_update | core | Changes one, with expected\_version |
| commitment\_close | core | Closes one as kept or withdrawn |
| approval\_request | core | Asks the owning team's head; returns the approval id, pending |
| show\_memory | core and pack, Prefab | Returns a Prefab app and its browser link: the proof for Sales, a report for the auditor, the customer's memory for the others |
| install\_area\_add | pack, local file | Adds or updates a district; closes the matching "no longer installs" decision |
| install\_area\_read | pack, local file | Reads the list |
| install\_area\_remove | pack, local file | Removes a district, and writes Installation's decision with the reason |
| pincode\_lookup | pack, internet | Gets a pincode's district online, then checks it against the install-area list |
| web\_search | pack, internet | The top few web results with their links, cleaned and marked untrusted; refuses a question holding a record id, email or phone number |
| customer\_read | pack | Orders, invoices and tickets from the seeded records |
| invoice\_send | pack | Sends an invoice; checks linked promises first |
| account\_hold | pack | Puts an account on hold; checks linked plans first |

Two MCP prompts: `promise_free_installation` (pincode lookup, install-area file, the promise, then the screen) and `audit_customer` (read-only tools only, with history).

## What goes into memory

The pack keeps one rule list, `packs/accounts/commitmentos_accounts/policy.py`. The core reads it as data and serves it at /data/policy, and How it's built shows it. Its test for every line is "would another team act differently if they knew it?". It has three layers:

| Layer | Who decides | Rules |
| --- | --- | --- |
| Fixed rule | Server | A district off the list writes a decision about every customer; putting it back closes it. A credit with nobody handling the issue records the crediting team as handling it. A head's answer changes the item and comes back to the asking chat |
| Judgment | Agent | Promises, who's handling what, decisions, what we learned, plans, notes. The agents' instructions carry the same test |
| Write check | Server | The rules below |

## Rules and errors

The rules run in this order on every write:

1. **Who are you:** an unknown token gets UNAUTHENTICATED.
2. **May you write:** the auditor gets PERMISSION\_DENIED\_READ\_ONLY, and so does any agent other than Installation that tries to change the install-area list. A team that tries a kind it doesn't make, such as Finance making a promise, gets KIND\_NOT\_ALLOWED.
3. **Is it yours:** changing a commitment another team owns gets OWNER\_APPROVAL\_REQUIRED.
4. **Does it cross something:** a pack action that breaks a live promise gets PROMISE\_IN\_FORCE; one that crosses another team's plan gets CROSSES\_PLAN; a free-installation promise for a district not on the list gets OUTSIDE\_INSTALL\_AREA.
5. **Is someone on it:** a second handling item on the same subject, or a second offer (a discount, credit or refund) for an issue another team already gave a credit for, gets ALREADY\_HANDLED, with who, the credit and its approval. The second-offer check looks from the customer, so a discount on the next order still finds the credit on the ticket.
6. **Is it complete:** a decision with no reason gets REASON\_REQUIRED.
7. **Is it current:** a stale expected\_version gets VERSION\_CONFLICT.
8. **Is it over the limit:** a promise of ₹15,000 or more, or a credit of ₹10,000 or more, is saved as pending, and an approval is opened for the head.

Every refusal has the same shape, and next\_action is what the agent should do next:

```json
{
  "ok": false,
  "error": {
    "error_code": "CROSSES_PLAN",
    "message": "Sales plans an extra week on invoice 881 while the 60-oven order is signed.",
    "retryable": false,
    "next_action": {
      "instruction": "Don't go ahead. Ask the head of the team whose plan this crosses with approval_request.",
      "tool": "approval_request",
      "arguments": {"target_id": "c-...", "action": "account_hold", "reason": "invoice 881 is 6 days overdue"}
    },
    "details": {"owner": "sales"}
  }
}
```

| Code | next\_action |
| --- | --- |
| PROMISE\_IN\_FORCE | Resend without the broken line, with the arguments filled in |
| CROSSES\_PLAN, OWNER\_APPROVAL\_REQUIRED | Call approval\_request |
| OUTSIDE\_INSTALL\_AREA | Offer paid installation instead |
| ALREADY\_HANDLED | Leave a note on the handler's item with commitment\_record |
| REASON\_REQUIRED | Record again with a reason |
| VERSION\_CONFLICT | Read with memory\_check, then apply the change again |
| KIND\_NOT\_ALLOWED | Don't write it; tell the person what was done |
| PERMISSION\_DENIED\_READ\_ONLY, UNAUTHENTICATED | Stop; don't retry |
| UPSTREAM\_TIMEOUT | Retry once; retryable is true |
| UPSTREAM\_ERROR, VALIDATION\_ERROR, NOT\_FOUND | Fix the input the message names |

Creates are idempotent: a second commitment\_record with the same request\_id returns the first result, marked replayed, and writes nothing. Each write runs in one transaction that also writes its Event. Every refusal is saved as a Refusal node for Insights.

## Identities and approvals

Each team's client sends a bearer token from .env: SALES\_TOKEN, SUPPORT\_TOKEN, BILLING\_TOKEN, INSTALL\_TOKEN and AUDITOR\_TOKEN. The server maps the token to an Agent and its Team; the prompt has no say. The auditor can call every read tool and nothing else, whichever app it uses.

Heads sign in with their own token (SALES\_HEAD\_TOKEN, SUPPORT\_HEAD\_TOKEN, FINANCE\_HEAD\_TOKEN, INSTALL\_LEAD\_TOKEN), which sets a cookie. An approval works like this:

1. approval\_request, or a write over the limit, creates an Approval linked to its target and to the head of the owning team.
2. The head sees it on a Prefab card beside the chat that asked, or on the server's page, with what is at stake.
3. Approve or decline posts to the approvals route with the cookie, not through MCP.
4. On approve, the server re-checks the target's version and applies the action. If the target changed, the approval expires and says why.
5. The answer comes back into the asking team's chat as a note, and every agent sees it in memory\_check.

In the demo these are fixed, simple values (`DEMO_TOKENS` in controlplane/), the same on every try and one per caller, because the server tells callers apart by token. That is acceptable only because the server listens on 127.0.0.1.

ADMIN\_TOKEN lets only the console's Start over reset the demo.

## Prefab screens

Agents answer in words, and send a Prefab screen at three moments: the proof behind a promise (`answer.py`), a head's decision (`decision.py`) and the auditor's report (`report.py`), all in the customer-accounts pack. Each line about the memory links to the saved item behind it. The decision card is not returned by any tool, and it is view-only until the right head signs in.

For the other teams show\_memory returns the customer's memory, with the seller and the customer at the top and three tabs: Columns (what is in force, by kind), Approvals and Map (the records each item is about). Inside an MCP Apps host, its Refresh button calls memory\_check through MCP; in a browser it reloads. The portal opens every Prefab screen in a panel beside the chat.

## Internet tool

pincode\_lookup asks the public India Post pincode API for the district and state, then reads the install-area list to say whether Ovenly installs there. Timeout 3 seconds, a one-day cache, an offline table for when the API can't be reached (PINCODE\_SOURCE=offline), and a fault switch that returns UPSTREAM\_TIMEOUT for a planned take.

## Local file

files/install\_areas.json lists the districts Ovenly installs in, with state, aliases and any note. Installation changes it with install\_area\_add and install\_area\_remove; every agent and the auditor can read it. pincode\_lookup reads it on every call. A write goes to a temporary file first and then replaces the old one, so a half-written list is never read.

## Agent runner

Each run is one loop: send the message and the tool list to the model, run the tools it picks (reads in parallel), add the results, and repeat until it answers or hits the cap.

- The instructions say: check memory\_check before acting on a customer; write what another team would act on; when a result has next\_action, do it before replying.
- Arguments are checked against each tool's schema before the call.
- Busy or slow model calls are retried with the waits in .env, then the backup model is used.
- Every step goes to logs/run-\<id>.jsonl: the model's choice, the call, the result and the time.

Nearly all of a run's time is the model: a tool call takes 5 to 35 ms on Neo4j, a model step takes seconds. So steps are kept few and short. The demo uses gemini-3.5-flash-lite with low thinking (about 1.6 s a step on the Mac), memory\_check names the record it is about so a second read is rarely needed, and a call over MODEL\_TIMEOUT\_SECONDS counts as busy. `uv run timings` prints where the time went in the newest runs.

## Tests

The contract tests call the real MCP server over HTTP inside pytest, on the in-memory store, with no model and no network; the pincode API is faked. `pytest -m neo4j` runs the same tests against Neo4j. The last runs are in tests/output.txt and tests/output-neo4j.txt.

They include the fourteen from the first design (who is calling, read-only auditor, every refusal code, approvals, version conflict, idempotent create, install-area CRUD, pincode timeout, architecture), plus:

| Test | Proves |
| --- | --- |
| test\_every\_write\_tool\_refuses\_the\_auditor\_through\_the\_connector | Through `ovenly connect`, every write tool the server lists refuses the auditor |
| test\_the\_auditor\_sees\_what\_was\_closed\_with\_who\_when\_and\_why | memory\_check with include\_closed returns history |
| test\_a\_second\_offer\_for\_the\_same\_issue\_is\_sent\_back\_with\_a\_hint | A discount after a credit gets ALREADY\_HANDLED, and the credit records who handles it |
| test\_taking\_a\_district\_off\_the\_list\_is\_written\_to\_the\_shared\_memory | install\_area\_remove writes the decision; add closes it |
| test\_the\_memory\_rule\_list\_is\_served\_and\_matches\_the\_server | Every rule in the list names a real tool or error code |
| test\_the\_nine\_beats\_run\_in\_order\_from\_a\_blank\_start | The opening and nine beats, with a scripted model, leave the expected columns, stops and records after each beat |

`scripts/check_frame.mjs` checks in headless Chrome that no portal view scrolls the page at 1100x680, 1440x800 and 1500x850.

## Repo layout

```text
commitmentOS/
  docker-compose.yml        Neo4j Community, pinned tag
  pyproject.toml
  .env.example              tokens, models, pincode source
  src/commitmentos/         core: server, rules, errors, graph store, approvals, screens, insights
  packs/accounts/           customer-accounts pack: seed, tools, pincode lookup, install areas, rule list, connector
  agent/                    runner and Ovenly's portal
  controlplane/             CommitmentOS's own page
  plugins/                  the auditor's plugin
  tests/                    store, contract and runner tests, output files
  files/                    install_areas.json, the local file
  docs/                     the story, the recording script, this design and screenshots
  logs/                     run logs; gemini-week/ is the demo week with real Gemini
```

## Risks

| Risk | What we do |
| --- | --- |
| The model skips memory\_check or a write | The pack actions check on the server anyway; fixed rules write the known events; write checks catch a second offer |
| The model ignores next\_action | Instructions say to do next\_action before replying, and the runner holds it to that |
| The pincode API is slow or down on camera | Cache, the offline table, and the fault switch for a planned take |
| Neo4j and the recorder compete for 16 GB | Heap capped at 1 GB; most tests run on the in-memory store |
| Prefab changes under us | Exact version pins |
