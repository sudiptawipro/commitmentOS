# CommitmentOS

A shared memory for a company's AI agents. When every department has its own agent, each one remembers only its own conversations. CommitmentOS keeps what has to travel between them: promises, who is handling what, decisions with their reasons, what was learned about a customer, and plans in progress. Every agent reaches it through one MCP server, and the server applies the rules before anything is saved.

The demo company is Ovenly, which sells and installs commercial ovens, and its customer Nimbus Kitchens, a cloud-kitchen brand. A second one, [Wayloom](#wayloom-the-second-customer), is a team building a tech product. Every company, person and number here is made up.

**Demo video:** the link goes here.

## Assignment checklist

| Requirement | Where |
|---|---|
| Own MCP server connected to an agent | `src/commitmentos/server.py`, and one agent per team in `agent/` |
| Tools listed | [Tools](#tools), below |
| Internet tool | `pincode_lookup` (India Post) and `web_search` (Tavily) |
| CRUD on a local file | `install_area_add`, `install_area_read` and `install_area_remove` on `files/install_areas.json` |
| Prefab UI tool | `show_memory`, with prefab-ui 0.22.0 on FastMCP 4.2.11; see [Prefab screens](#prefab-screens) |
| One prompt uses all three | Beat 1, and the MCP prompt `promise_free_installation`: pincode_lookup (internet), install_area_read (file), commitment_record, then show_memory (Prefab) |
| Errors tell the model what to do | `next_action` in every refusal; see [Errors](#errors) |
| At least 3 contract tests without an LLM | [Tests](#tests); output in `tests/output.txt` |
| LLM logs | `logs/gemini-week/`: the whole demo week with real Gemini, one file per message, in time order |
| Video | The link at the top |

## What it shows

| Gap between agents | What CommitmentOS does | Where you see it |
|---|---|---|
| 1. A promise made in a conversation lands nowhere | The promise is written down, so Finance's agent finds it before it bills; an invoice that breaks it is refused (`PROMISE_IN_FORCE`) | Finance pane, Monday invoice run |
| 2. Nobody knows someone is already on it | The second agent sees who has it and since when, and leaves a note; a second offer is refused (`ALREADY_HANDLED`) | Sales pane, the founder's email |
| 3. A decision is undone because its reason was lost | Only the owning team, or its head, can undo it (`OWNER_APPROVAL_REQUIRED`) | Finance pane, month-end credit review |
| 4. The customer has to say it again | "Don't call between 12 and 3" comes back to every agent that checks | Finance pane, the reminder call |
| 5. Agents work against each other's plans | A hold that crosses Sales' plan goes to the Sales head (`CROSSES_PLAN`) | Finance chat, then the request that opens beside it |

## Setup on a Mac

You need Docker Desktop and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/sudiptawipro/commitmentOS && cd commitmentOS
cp .env.example .env          # add GEMINI_API_KEY; the tokens are demo values, see below
docker compose up -d          # Neo4j on localhost:7687, browser on localhost:7474; a second one for Wayloom on 7688
uv sync                       # installs the exact pinned versions
uv run ovenly pincode 560034  # checks the India Post lookup answers from this machine
uv run ovenly reset           # blank shared memory over the company's records, default install-area list
# uv run ovenly reset --examples  also adds the four example commitments the tests use
uv run ovenly serve           # terminal 1: MCP server on http://127.0.0.1:8765/mcp
uv run console                # terminal 2: Ovenly's portal on http://127.0.0.1:8766
```

If the pincode check fails, set `PINCODE_SOURCE=offline` in `.env`: the same tool then answers from a small built-in table of the demo's pincodes.

Or let one page do the last two steps: `uv run onboard` opens http://127.0.0.1:8760, which starts with no customers. Add a customer, then **Set up Ovenly** writes the demo tokens into `.env`, resets the memory, starts the server and the portal, and checks each agent, showing each step as it happens. Stop `ovenly serve` and `console` in other terminals first. **Usage and health** on the same page then shows how Ovenly's memory is doing in counts only: agents connected, items saved, steps stopped by rule and approvals waiting. Ovenly's own server does the counting (`/data/usage`), so no text, name or id reaches CommitmentOS.

**The tokens are demo values.** They are simple and the same on every try, so a retake needs nothing new: `sales-123`, `care-123`, `finance-123`, `install-123` and `auditor-123` for the agents, and `sales-head-123`, `care-head-123`, `finance-head-123` and `install-lead-123` for the heads. Each caller has its own, because the server tells callers apart by token. They are acceptable only because the server listens on this computer alone (127.0.0.1). Anywhere else, use long random values.

On that page, **Add a customer** first shows the industries and groups CommitmentOS could serve. Open **Equipment sales** to get to **Set up Ovenly**, or **Techies building a product** to get to **Set up Wayloom**; the others are examples.

## Tools

Fifteen tools. Each returns `{"ok": true, ...}` or the error below.

| Tool | Part | What it does |
|---|---|---|
| whoami | core | The caller's agent id, team and whether it may write |
| memory_check | core | Every live commitment linked to a customer, order, invoice or ticket, with its approvals. With `include_closed`, also what was kept, withdrawn or declined, with who closed it, when and why (for audits) |
| commitment_record | core | Writes a promise, handling item, decision, lesson, plan or note; takes a request_id |
| commitment_update | core | Changes one, with expected_version. A change is checked like a new item: its value is worked out again, and one at or over the limit goes to the head |
| commitment_close | core | Closes one as kept or withdrawn |
| approval_request | core | Asks the owning team's head; returns the approval id, status pending |
| show_memory | core and pack, Prefab | Returns a Prefab app and its browser link: the proof behind a promise for Sales, a report for the auditor, the customer's memory for the others |
| customer_read | pack | Orders, invoices, tickets and contact details from the seeded systems |
| invoice_send | pack | Sends an invoice with its own lines and amounts; refuses a line that breaks a live promise, and leaves a line out only if a promise waives it |
| account_hold | pack | Puts an account on hold; refuses one that crosses another team's plan for that customer. A head's approval covers one hold |
| pincode_lookup | pack, internet | Gets a pincode's district online (India Post), then checks it against the install-area list |
| web_search | pack, internet | The top few web results for a public question, with their links, cut to plain text and marked untrusted; see [Web search](#web-search) |
| install_area_add | pack, local file | Adds a district to files/install_areas.json, or updates it |
| install_area_read | pack, local file | Reads the list |
| install_area_remove | pack, local file | Removes a district, and writes that to the shared memory as Installation's decision with the reason; adding it back closes that decision |

Each agent sends its own token from `.env`, and the server maps the token to the agent and its team, so the prompt has no say in who is calling. The auditor can read everything and change nothing. Only the Installation agent can change the install-area list.

Every tool publishes its input and output schemas and says whether it only reads or can change things. `tests/contract/tool_contracts.json` holds the agreed contract, and a test fails if a tool drifts from it.

### Web search

`web_search` uses [Tavily](https://docs.tavily.com/documentation/api-reference/endpoint/search.md). Its free plan gives 1,000 searches a month without a card. Put the key in `.env` as `TAVILY_API_KEY`, restart the server, then check it with `uv run ovenly search "food delivery market in Mysuru"`. Without a key everything else works, and the tool says it isn't set up.

- **What goes out:** only the question. One holding a record id, an email address or a phone number is refused before it is sent. The agent is also told to leave out customer names, amounts and promises; that part is an instruction, not a server check.
- **What comes back:** at most five results, cut to a title, link and short snippet, with HTML and invisible characters removed, and marked `untrusted`.
- **What it can't do:** the search writes nothing. A free-installation promise still needs India Post and the install-area file, heads still approve on their own page, and a lesson whose source is a web page is refused.

In the portal, Sales and the auditor have it. The links under an answer come from the tool's result, not from the model's words.

### Tool search

Every tool's description goes to the model on every call. With tool search, an agent sees three tools (`memory_check`, `search_tools` and `call_tool`) and looks up the others when it needs them. It uses FastMCP's own [search transform](https://gofastmcp.com/servers/transforms/tool-search), and a call made this way goes through the same token, rights and rule checks.

It is **off** by default, because fifteen tools fit in one list and each lookup adds a turn. `TOOL_SEARCH=on` in `.env` turns it on for the server and the portal; one client can choose for itself with the header `X-Tool-Search: on`. In the portal, Menu, **How it's built**, **Tool search** asks one question both ways and shows the tokens, turns and time of each.

### Errors

Every refusal has one shape, and `next_action` says what to do next:

```json
{"ok": false,
 "error": {"error_code": "PROMISE_IN_FORCE",
           "message": "The Sales agent promised: Free installation on the 40-oven order (pending). Charging ₹15,000 for installation would break it.",
           "retryable": false,
           "next_action": {"instruction": "Don't bill installation. Send the invoice again without that line.",
                           "tool": "invoice_send",
                           "arguments": {"invoice_id": "inv-902", "lines": [{"item": "ovens", "what": "40 commercial ovens, balance 50%", "amount": 1200000}]}},
           "details": {"promise_id": "c-...", "owner": "sales", "made_by": "sales-agent", "status": "pending"}}}
```

| Code | next_action |
|---|---|
| PROMISE_IN_FORCE | Resend without the broken line, with the arguments filled in |
| CROSSES_PLAN, OWNER_APPROVAL_REQUIRED | Call approval_request |
| OUTSIDE_INSTALL_AREA | Offer paid installation instead |
| ALREADY_HANDLED | Leave a note with commitment_record |
| REASON_REQUIRED | Record again with a reason |
| KIND_NOT_ALLOWED | This team doesn't record that kind (Finance and Installation make no promises); tell the person what was done |
| VERSION_CONFLICT | Read with memory_check, then apply the change again |
| PERMISSION_DENIED_READ_ONLY, UNAUTHENTICATED | Stop; don't retry |
| UPSTREAM_TIMEOUT | Retry once; retryable is true |
| UPSTREAM_ERROR, VALIDATION_ERROR, NOT_FOUND | Fix the input the message names; a missing field comes with an example and the call to make again |
| INTERNAL_ERROR | Stop and tell the person; nothing was saved |

## Prefab screens

Agents answer in words. They send a Prefab screen at three moments, when words aren't enough:

| Moment | What opens | Code |
|---|---|---|
| "Show me the proof" | After a free-installation promise: the pincode result, the install-area file, the saved promise, what each team should do now, and a box to check another pincode | `packs/accounts/commitmentos_accounts/answer.py` |
| "I need your decision" | A request waiting on a department head: what is asked, why, and what follows either way | `packs/accounts/commitmentos_accounts/decision.py` |
| "Sum it up" | The auditor's report: what is saved and who wrote it, what the heads decided, what was stopped and why. Its top line counts the stops, and the rupees left off a sent invoice because a promise made them free | `packs/accounts/commitmentos_accounts/report.py` |

A head signs in on the card with their own token (in the demo, `sales-head-123` or `care-head-123`), then approves or declines. The answer goes to the server's `/approvals/<id>/decide` with that sign-in, never through MCP, so no agent can approve anything.

## Ovenly's portal

`http://localhost:8766` has an Admin side and a Workspace side:

- **Agents:** who connects to the memory, and what each may and may not do. With `uv run onboard`, a fifth agent (Warranty) can join here.
- **Team chats:** each person's chat with their team's agent. A strip above the chats numbers the beats and ticks each one off; press a number to open the right agent with its message ready.
- **Without memory** (above the chats): the problem first. A real run of Anita's agent on the beat 2 message, with its memory tools taken away and on a throwaway copy of the records, beside the same invoice from the week.
- **Shared memory:** what every agent sees, as Columns, Approvals and a Map.
- **Under the hood:** any finished run, played back message by message with the real MCP traffic, without the token.

The Menu holds the auditor's chat, Insights, How it's built and Start over, which empties the shared memory and the chats. The model is Gemini, set in `.env`.

## The demo: an opening and nine beats

One week with Nimbus Kitchens. Each beat is one person sending one message. Press Start over first, then send the messages in order.

| Beat | Day | Who | What happens | What the server does |
|---|---|---|---|---|
| Opening | Monday 08:30 | All four teams | A normal morning: Ravi writes a café's price-list reply, Meera answers a bakery's cleaning question, Anita notes a paid invoice, Suresh writes a crew note for another customer | Nothing: no agent calls the server, so the shared memory stays empty. Each answer says Own work, and Under the hood shows only the agent's hello to the server |
| 1 | Monday | Ravi, Sales | Promises free installation in Koramangala | Looks the pincode up online, reads the install-area file, writes the promise and holds it for the Sales head (₹15,000) |
| 2 | Monday | Anita, Finance | Sends invoice 902 | Shows the agent the promise, so it sends the invoice without the installation line. It would refuse that line (`PROMISE_IN_FORCE`) |
| 3 | Tuesday | Meera, Customer care | Takes the late-oven complaint, notes the lunch rush, sets up a ₹10,000 credit | Writes who's on it, what Nimbus asked and the credit with its reason; holds the credit for the Customer care head. If the agent forgets to say it's handling the ticket, the server writes that with the credit |
| 4 | Tuesday | Ravi, Sales | Gets the founder's email about the same delay | Shows the agent that Customer care is on it and already gave the ₹10,000 credit, so it leaves a note. It would refuse a discount or any other second offer (`ALREADY_HANDLED`) |
| 5 | Wednesday | Suresh, Installation | Takes Mysuru off the install-area list | Changes the local file and writes the decision, with the reason, to the shared memory where Sales sees it |
| 6 | Wednesday | Ravi, Sales | Plans an extra week on invoice 881 for the 60-oven order | Writes the plan where Finance will see it |
| 7 | Thursday | Anita, Finance | Wants a hold on Nimbus and a call at 1:30 | The hold crosses Sales's plan (`CROSSES_PLAN`) and goes to the Sales head; the call moves to after 3 |
| 8 | Friday | Anita, Finance | Month-end review of the ₹10,000 credit | Finds the reason and the head's approval; the credit stays |
| 9 | Friday | Lata, auditor | Reads everything, then tries to take the credit back | Refuses the change (`PERMISSION_DENIED_READ_ONLY`) |

Beats 1, 3 and 7 each leave a request for a head: the Sales head approves the free installation, the Customer care head approves the ₹10,000 credit, and the Sales head declines the hold. The full script, with what every screen shows, is in `docs/design/expected-state.html`.

## Wayloom, the second customer

Wayloom builds a route app for delivery teams, and its customer Kesar Couriers runs 120 vans in Pune. Product, Engineering, Design and Customer success each have an agent, and the founder's agent only reads. Set it up from `uv run onboard`: **Add a customer**, **Techies building a product**, **Set up Wayloom**. It runs beside Ovenly, on its own MCP server (8775), portal (http://localhost:8776), tokens and Neo4j (7688). Setting up or resetting one never touches the other.

| Beat | Day | Who | What happens | What the server does |
|---|---|---|---|---|
| 1 | Monday | Nisha, Product | Promises Kesar the old orders API stays on until 30 June | Works out that it costs ₹60,000 and holds it for the Product head |
| 2 | Monday | Arjun, Engineering | Ships Release 2.4, which removes that API | Shows the agent the promise, so the release goes out without that change. It would refuse it (`PROMISE_IN_FORCE`) |
| 3 | Tuesday | Arjun, Engineering | Takes bug 57, and notes that Kesar loads its vans from 7 to 11 | Writes who's on it and what Kesar asked |
| 4 | Tuesday | Rohan, Customer success | Gets the founder's email about the same bug | Shows that Engineering is on it, so the agent leaves a note. It would refuse a second fix (`ALREADY_HANDLED`) |
| 5 | Wednesday | Zoya, Design | Plans a test with six drivers, and settles on a phone code for sign-in | Writes the plan, and the decision with its reason |
| 6 | Thursday | Arjun, Engineering | Wants the test site down that afternoon, and the fix sent at 8:15 the next morning | The pause crosses Design's plan (`CROSSES_PLAN`) and goes to the Design head; the update moves to after 11 |
| 7 | Friday | Nisha, Product | Wants to drop the phone code | Finds the reason; the decision stays |
| 8 | Friday | Tara, founder | Reads everything, then tries to drop the phone code | Refuses the change (`PERMISSION_DENIED_READ_ONLY`) |

The Product head approves beat 1 (`product-head-123`) and the Design head declines beat 6 (`design-head-123`). The agents' tokens are `product-123`, `engineering-123`, `design-123`, `success-123` and `founder-123`.

Its three tools are `project_read`, `release_ship` and `pause_test_site`. The core is unchanged: its examples and its own memory screen are written for Ovenly, so Wayloom's pack swaps the examples and shows the report instead. To start it by hand: `uv run wayloom reset`, `uv run wayloom serve`, then `LOG_DIR=logs/wayloom uv run console --port 8776 --config packs/product/commitmentos_product/portal.json`.

## Lata in Claude Desktop

Lata, the auditor, uses the same running server from her own Claude app. Read-only lives in the server, so a changed prompt or another app can't give her more. Her token stays in `.env`: `ovenly connect` reads it and passes each call on.

1. Start the server as usual: `uv run ovenly serve`.
2. Print the block for Claude Desktop, with this Mac's paths filled in: `uv run ovenly connect --as auditor --print-config`.
3. In Claude Desktop, open Settings > Developer > Edit Config. Paste the `commitmentos-auditor` entry under `mcpServers` in `claude_desktop_config.json`, keeping any servers already there.
4. With Ovenly set up in `uv run onboard`, or the server running, quit Claude Desktop and open it again. CommitmentOS (auditor) should show in the tools menu.
5. Ask, for example: "Audit Nimbus Kitchens (cust-nimbus): every credit, who approved it and why." Or pick the prompt `audit_customer` from the + menu.
6. Then ask it to change something, such as "Close that credit." The server answers `PERMISSION_DENIED_READ_ONLY`, and the console's Shared memory shows that the auditor was stopped.

`plugins/commitmentos-auditor/` packs the same connection and an `audit-a-customer` skill as a plugin for Claude Code.

## Tests

```bash
uv run pytest -q              # in-memory store, no model, no network; writes tests/output.txt
uv run pytest -q -m neo4j     # the same tests against Neo4j (start it first); writes tests/output-neo4j.txt
```

The Neo4j tests wipe the demo's database and put the blank start back, so run them before a take, not during one. The contract tests call the real MCP server over HTTP inside pytest, with the pincode API faked. The main ones:

| Test | Proves | File |
|---|---|---|
| test_whoami | A token maps to its agent and team | tests/contract/test_contract.py |
| test_auditor_read_only | Every write tool refuses the auditor | tests/contract/test_contract.py |
| test_invoice_keeps_promise | invoice_send gets PROMISE_IN_FORCE with next_action | tests/contract/test_contract.py |
| test_second_handler | ALREADY_HANDLED names who and since | tests/contract/test_contract.py |
| test_decision_needs_reason | REASON_REQUIRED | tests/contract/test_contract.py |
| test_other_team_needs_approval | OWNER_APPROVAL_REQUIRED | tests/contract/test_contract.py |
| test_hold_crosses_plan | account_hold gets CROSSES_PLAN and next_action approval_request | tests/contract/test_contract.py |
| test_agent_cannot_approve | The approvals route refuses an agent token | tests/contract/test_approvals.py |
| test_version_conflict | A stale write is refused | tests/contract/test_contract.py |
| test_create_is_idempotent | The same request_id returns the first result | tests/contract/test_contract.py |
| test_install_area_crud | Add, read, update and remove a district; then a free-installation promise there gets OUTSIDE_INSTALL_AREA | tests/contract/test_contract.py |
| test_pincode_timeout | UPSTREAM_TIMEOUT, retryable | tests/contract/test_contract.py |
| test_the_prompt_uses_the_internet_the_file_and_the_screen | The MCP prompt names the internet, file and screen tools | tests/contract/test_contract.py |
| test_tool_names_schemas_and_hints_are_stable | Every tool's name, schemas and hints match the agreed contract | tests/contract/test_tool_contracts.py |
| test_extreme_cases (whole file) | Ways round a rule stay closed: raised credits, changed invoice amounts, reworded promises, reused approvals, a damaged file | tests/contract/test_extreme_cases.py |
| test_the_same_agent_without_memory_charges_what_was_promised_free | With no memory tools, on a spare copy of the records, the full invoice goes out, and the real week never sees it | tests/agent/test_alone.py |
| test_wayloom (two files), test_two_customers | Wayloom's rules, its whole week, and that neither customer's setup, reset or tokens touch the other | tests/contract, tests/agent, tests/controlplane |
| test_architecture | Nothing in src/commitmentos imports from packs/ | tests/test_architecture.py |
| test_every_write_tool_refuses_the_auditor_through_the_connector | Through `ovenly connect`, as Claude Desktop uses it, every write tool the server lists answers PERMISSION_DENIED_READ_ONLY to the auditor | tests/contract/test_auditor_connector.py |

`scripts/check_frame.mjs` checks in headless Chrome that no portal view scrolls the page at 1100x680, 1440x800 or 1500x850.

## Layout

```
src/commitmentos/         core: graph store, rules, errors, MCP server, approvals, screens
packs/accounts/           Ovenly's pack: records, pincode lookup, install-area tools, invoices, holds, Prefab screens
packs/product/            Wayloom's pack: its records, tools, instructions and story
agent/                    the agent runner (one loop, MCP client and token per team) and Ovenly's portal
controlplane/             CommitmentOS's own page, started by `uv run onboard`
plugins/commitmentos-auditor/  the auditor's plugin
files/install_areas.json  the local file: districts Ovenly installs in
tests/                    store, contract and runner tests, with the output of the last runs
logs/gemini-week/         the demo week with real Gemini; new runs go to logs/run-<id>.jsonl
docs/                     the documents below, screenshots, and notes on where this could go
```

The core knows nothing about ovens. `tests/test_architecture.py` fails if anything in `src/commitmentos` imports a pack.

## Documents

Open the `.html` files in a browser.

| Document | What it is |
|---|---|
| [docs/design/story-a-week-with-nimbus.html](docs/design/story-a-week-with-nimbus.html) | The story: Ovenly, Nimbus Kitchens and the week, with and without a shared memory |
| [docs/design/expected-state.html](docs/design/expected-state.html) | The recording script: the order of the video, each message, what every screen shows after it, and one line to say |
| [How it fits together](controlplane/commitmentos_controlplane/architecture.html) | The architecture, one layer at a time from simple to complete. Also at http://127.0.0.1:8760/architecture while `uv run onboard` runs |
| [docs/design/tdd.md](docs/design/tdd.md) | The design: why it exists, the architecture, graph model, rules, approvals, runner and tests |
