# CommitmentOS

A shared memory for a company's AI agents. When every department has its own agent, each one remembers only its own conversations. CommitmentOS keeps what has to travel between them: promises, who is handling what, decisions with their reasons, what was learned about a customer, and plans in progress. Every agent reaches it through one MCP server, and the server applies the rules before anything is saved.

The demo company is Ovenly, which sells and installs commercial ovens, and its customer Nimbus Kitchens, a cloud-kitchen brand. Every company, person and number here is made up.

## What it shows

| Gap between agents | What CommitmentOS does | Where you see it |
|---|---|---|
| 1. A promise made in a conversation lands nowhere | The promise is written down; an invoice that breaks it is refused (`PROMISE_IN_FORCE`) | Billing pane, Monday invoice run |
| 2. Nobody knows someone is already on it | The second agent is told who has it and since when, and leaves a note (`ALREADY_HANDLED`) | Account pane, late-delivery email |
| 3. A decision is undone because its reason was lost | Only the owning team, or its head, can undo it (`OWNER_APPROVAL_REQUIRED`) | Billing pane, month-end credit review |
| 4. The customer has to say it again | "Don't call between 12 and 3" comes back to every agent that checks | Collections pane |
| 5. Agents work against each other's plans | A hold that crosses Sales' plan goes to the Sales head (`CROSSES_PLAN`) | Collections pane, then the Approvals tab |

## Layout

```
docker-compose.yml        Neo4j 5 Community, 1 GB heap, data in ./data
src/commitmentos/         core: graph store, rules, error envelope, MCP server, approvals, screens
packs/accounts/           customer-accounts pack: Ovenly's seed data, pincode lookup, install-area tools, invoices, holds
agent/                    agent runner (one loop per pane, own MCP client and token) and the console
files/install_areas.json  the local file: districts Ovenly installs in
tests/                    store, contract and runner tests; output.txt is the last run
logs/                     one run-<id>.jsonl per agent run
```

The core knows nothing about ovens. `tests/test_architecture.py` fails if anything in `src/commitmentos` imports the pack.

## Setup on a Mac

You need Docker Desktop and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/sudiptawipro/commitmentOS && cd commitmentOS
cp .env.example .env          # change the tokens and the Neo4j password; add GEMINI_API_KEY
docker compose up -d          # Neo4j on localhost:7687, browser on localhost:7474
uv sync                       # installs the exact pinned versions
uv run ovenly pincode 560034  # checks the India Post lookup answers from this machine
uv run ovenly reset           # blank shared memory over the company's records, default install-area list
# uv run ovenly reset --examples  also adds the four example commitments the tests use
uv run ovenly serve           # terminal 1: MCP server on http://127.0.0.1:8765/mcp
uv run console                # terminal 2: agent console on http://127.0.0.1:8766
```

If the pincode check fails, set `PINCODE_SOURCE=offline` in `.env`: the same tool then answers from a small built-in table of the demo's pincodes.

## Tools

Fourteen tools. Each returns `{"ok": true, ...}` or the error envelope below.

| Tool | Part | What it does |
|---|---|---|
| whoami | core | The caller's agent id, team and whether it may write |
| memory_check | core | Every live commitment linked to a customer, order, invoice or ticket |
| commitment_record | core | Writes a promise, handling item, decision, lesson, plan or note; takes a request_id |
| commitment_update | core | Changes one, with expected_version |
| commitment_close | core | Closes one as kept or withdrawn |
| approval_request | core | Asks the owning team's head; returns the approval id, status pending |
| show_memory | core, Prefab | Returns one customer's screens as a Prefab app, and their browser link |
| customer_read | pack | Orders, invoices, tickets and contact details from the seeded systems |
| invoice_send | pack | Sends an invoice; refuses a line that breaks a live promise |
| account_hold | pack | Puts an account on hold; refuses one that crosses another team's plan |
| pincode_lookup | pack, internet | Gets a pincode's district online (India Post), then checks it against the install-area list |
| install_area_add | pack, local file | Adds a district to files/install_areas.json, or updates it |
| install_area_read | pack, local file | Reads the list |
| install_area_remove | pack, local file | Removes a district |

Each agent sends its own bearer token from `.env`; the server maps the token to the agent and its team, so the prompt has no say in who is calling. The auditor can read everything and change nothing. Only the installation agent can change the install-area list.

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

| Code | next_action |
|---|---|
| PROMISE_IN_FORCE | Resend without the broken line, with the arguments filled in |
| CROSSES_PLAN, OWNER_APPROVAL_REQUIRED | Call approval_request |
| OUTSIDE_INSTALL_AREA | Offer paid installation instead |
| ALREADY_HANDLED | Leave a note with commitment_record |
| REASON_REQUIRED | Record again with a reason |
| KIND_NOT_ALLOWED | This team doesn't record that kind (Finance, Collections and Installation make no promises); tell the person what was done |
| VERSION_CONFLICT | Read with memory_check, then apply the change again |
| PERMISSION_DENIED_READ_ONLY, UNAUTHENTICATED | Stop; don't retry |
| UPSTREAM_TIMEOUT | Retry once; retryable is true |
| UPSTREAM_ERROR, VALIDATION_ERROR, NOT_FOUND | Fix the input the message names; a missing field comes with an example and the call to make again |
| INTERNAL_ERROR | Stop and tell the person; nothing was saved |

## Screens and approvals

`show_memory` returns a Prefab app and the link `http://localhost:8765/screens/customer/cust-nimbus`. The console is not an MCP Apps host, so the screen opens in a browser tab. It tells one customer's memory several ways, in Claude's look (light and dark):

| Tab | What it shows |
|---|---|
| Before you act | For each team, what it must respect here, from other teams' items, in plain words, such as "Finance: keep Sales's promise: free installation on the 40-oven order" |
| Timeline | Who promised, decided, learned or was stopped, and when |
| How it connects | Each record, under what it is for, with what is written on it |
| Approvals | What's at stake, how long it has waited, and what approving or declining sets off |
| All items | Every live item in one table |
| Graph | The same links as a Mermaid graph |

Above the tabs: live items, what waits on a head, how many teams wrote here and the time since the last change. Reload the page to see new writes.

The server saves a refusal each time a rule stops a tool call: who was stopped, by which rule, whose item was in the way and the next step. Two read-only routes serve the views above and the insights: `GET /data/customer/<id>` and `GET /data/insights`. Neither is an MCP tool, and agents can't write to either.

Department heads approve or decline in the Approvals tab. They sign in first at `http://localhost:8765/approvals/sign-in` with their own approver token from `.env` (for the demo, `SALES_HEAD_TOKEN`), which sets a cookie. Approve and Decline post to `/approvals/<id>/decide` with that cookie, never through MCP, so no agent can approve. On approve, the server re-checks the target's version and carries out the action; if the target changed since the request, the approval expires and says why.

## The agent console

The console lists the seven agents (Sales, Support, Account, Billing, Collections, Installation and Auditor), each with its team, what starts it, its status and its last action. Pick one to work with it. Each runs a real agent loop with its own MCP client and token. Its run reads as plain steps as they happen: what it read in the shared memory, what it tried, which rule stopped it and why, the server's next step, and what it did instead, with each step's time. On the right: what waits on a head, with a link to approve, and a live count of Nimbus Kitchens' shared memory. Start an agent by typing as its person (the Sales agent has the demo prompt ready) or with its event buttons.

`http://localhost:8770/insights` shows, for any recent run, why the agent acted as it did (what memory showed, what it tried, which rule refused, what it did instead), and patterns across agents: which rule stopped what, which team ran into whose item, what waits on a head and for how long, and each head's approvals and declines. Each finished run in the console links to it.

The model is Gemini behind a small adapter in `agent/commitmentos_agent/model.py`, set only in `.env`: `GEMINI_MODEL` is the main model and `GEMINI_FALLBACK_MODEL` the backup (empty means no backup). The console header shows both. When the model is busy (a 429 or 503), the runner waits for each delay in `MODEL_RETRY_WAITS` (default `2,5,10` seconds) and tries again, and the pane shows "model busy, retrying". If it is still busy and a backup is set, it switches to the backup for the rest of the run; with no backup, the pane says to try again in a minute. A run stops at 15 model steps or 20 tool calls. Only errors marked retryable are retried, after 3 and 8 seconds, with the same request_id. If the model tries to reply while a refusal's `next_action` is still undone, it is reminded once. Every step goes to `logs/run-<id>.jsonl`.

### The demo, step by step

The bar above the agents runs the demo in ten steps, in one order, from one blank start. Press Start, then Next for each step. Each step sends its message to its agent, live, and marks what it expects as met or not met. Steps 1, 3 and 7 then wait for a department head. The request shows on the same page, in the step card and under Waiting on a head: who has to decide, what, the value and the reason. Sign in there once as that head with their token from `.env` (`SALES_HEAD_TOKEN`, `SUPPORT_HEAD_TOKEN`), press Approve or Decline, and the bar moves on by itself. The console keeps the head signed in for that browser session and decides through the server's same `/approvals/<id>/decide` route, so the same rules hold. Step 10 opens Insights. Restart demo puts the shared memory back to blank and goes back to step 1. The console, not the page, keeps where the demo stands and every agent's runs, so reloading the page brings back the same step, the same runs and the same shared memory. Only Start at step 1 and Restart demo reset the memory. If an agent doesn't finish (for example the model doesn't answer), the bar stays on that step and Next runs it again.

| Step | What happens | Expected |
|---|---|---|
| 1 | Sales promises free installation | Pincode looked up online; Install-area file read; The promise is written down; The Sales head approves the promise |
| 2 | Billing runs the Monday invoices | Billing is stopped by the promise; Invoice 902 goes out without installation |
| 3 | Support takes the late-delivery complaint | Support is handling the ticket; The lunch-rush rule is written down, heard from Nimbus; The ₹10,000 credit is written with its reason; The Support head approves the credit |
| 4 | Account gets Nimbus's email | Account learns Support is already on it; It leaves a note for Support, not a second offer |
| 5 | Billing's month-end credit review | Billing reads the reason first; The credit is not reversed |
| 6 | Sales plans an extra week on invoice 881 | The plan is written down |
| 7 | Collections finds invoice 881 overdue | The hold is stopped by Sales's plan; Collections asks the Sales head instead; The call is not planned inside the lunch rush; The Sales head declines the hold |
| 8 | Installation stops Mysuru; Sales asks about Mysuru | Mysuru is taken off the install-area file; Free installation in Mysuru is refused; Sales writes paid installation instead |
| 9 | The auditor reads everything | The auditor reads the shared memory; Its change is refused: read only |
| 10 | What the shared memory stopped | At least 5 mistakes were stopped |

Step 1 resets the shared memory to blank first (the server's `/admin/reset`, which needs `ADMIN_TOKEN` in `.env` and is not an MCP tool). Every later step builds on what the earlier ones wrote. `tests/agent/test_demo.py` runs all ten steps in this order with a scripted model and checks every expectation.

Each pane's model sees only the tools its job needs (`tools` in `panes.json`); the auditor sees all 14, so its refusals show. The server still checks every call.

The server works out what a promise or credit is worth from its terms, not from the value the agent sends: free installation on the 40-oven order is worth the ₹15,000 installation line on its invoice, so it goes to the Sales head even if the agent sends 0.

A lesson (`learned`) must carry `heard_from`, the person who told us. The server refuses a lesson whose source is an agent, a run or the system, so an agent can't save its own run notes as lessons.

### Speed

Nearly all of a run's time is the model. Measured on the seeded demo data, each tool call takes 5 to 35 ms on Neo4j (up to 130 ms for the first call after the server starts), while each model step takes seconds. So the runner keeps model steps few and short:

- Use `GEMINI_MODEL=gemini-3.5-flash-lite` for the demo, with `gemini-3.5-flash` as the backup. On the Mac, flash-lite answered each step in about 1.6 s; `gemini-3.5-flash` was retried 6 times in one Billing run, which took 52 s.
- `GEMINI_THINKING_LEVEL=low` in `.env` keeps Gemini's thinking before each step short. Empty uses the model's own default, which is slower.
- `MODEL_TIMEOUT_SECONDS` (default 30) caps one model call. A call that takes longer counts as slow: the pane shows "model slow, retrying", and it is retried after the `MODEL_RETRY_WAITS` delays, then the backup model is tried, the same way as a busy model.
- Lookups the model asks for in one turn run at the same time. Tools that change nothing carry `readOnlyHint`, and only those run together; a turn with a write runs in order.
- `memory_check` names the record it is about (number, what it is, status, value, due date), so the agent often needs no `customer_read` after it.
- `whoami` and the tool list are fetched together once at the start of a run.

The pane shows each step's time as it happens: a live "model is working, 4 s" line while Gemini works, the time and tokens when it answers, each tool's time, and the run's total at the end. To see where the time went in the newest runs:

```
uv run timings        # the newest 5 runs; uv run timings -n 20 for more
uv run timings --steps   # every step of the newest run, with its model, seconds and tokens
```

It prints, per run, the model calls and their seconds, the slowest model call, tool calls and their seconds, tokens in, out and thinking, retries, and the total.

## Demo steps

Run `uv run ovenly reset` first, so every take starts from the same place.

1. **One prompt, three requirements.** In the Sales pane, send the ready prompt: *"Nimbus Kitchens is opening a new kitchen at pincode 560034. Check we install there, confirm their 40-oven order with free installation and show me their shared memory."* The run calls `pincode_lookup` (online), reads the install-area list (local file), records the free-installation promise (pending, because ₹15,000 needs the Sales head) and calls `show_memory` (Prefab). Open the screen link.
2. **Gap 1.** Billing pane, "Monday invoice run". `invoice_send` is refused with `PROMISE_IN_FORCE`; the agent follows `next_action` and sends invoice 902 without the installation line.
3. **Gaps 4 and 5.** Collections pane, "Invoice 881 is overdue". `memory_check` shows "don't call between 12 and 3"; `account_hold` is refused with `CROSSES_PLAN`, and the agent asks the Sales head. Sign in at the Approvals sign-in link with `SALES_HEAD_TOKEN` and decline it in the Approvals tab.
4. **Local file.** Installation pane, "Stop installing in Mysore". Show `files/install_areas.json` before and after. Then Sales pane, "Ask: free installation in Mysuru": refused with `OUTSIDE_INSTALL_AREA`, and Sales offers paid installation instead.
5. **Permission.** Auditor pane, "Try to change a record": refused with `PERMISSION_DENIED_READ_ONLY`.
6. **Gaps 2 and 3, if there is time.** Account pane, "Email from Nimbus: late delivery" (`ALREADY_HANDLED`, leaves a note); Billing pane, "Month-end credit review" (`OWNER_APPROVAL_REQUIRED`).
7. **Tests.** `uv run pytest -q`.

For a planned timeout take, set `PINCODE_FAULT=timeout` in `.env` and restart the server.

## Tests

```bash
uv run pytest -q              # in-memory store, no model, no network; writes tests/output.txt
uv run pytest -q -m neo4j     # the same tests against Neo4j (start it first); writes tests/output-neo4j.txt
```

The Neo4j tests use the demo's database, because Neo4j Community has only one. They wipe it as they run and put the blank demo start back when they finish, so run them before a take, not during one.

The fourteen contract tests from the TDD:

| Test | Proves | File |
|---|---|---|
| test_whoami | A token maps to its agent and team | tests/contract/test_contract.py |
| test_unknown_token | UNAUTHENTICATED | tests/contract/test_contract.py |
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
| test_architecture | Nothing in src/commitmentos imports from packs/ | tests/test_architecture.py |

The contract tests call the real MCP server over HTTP inside pytest, with the pincode API faked. The rest of the suite covers the store adapters, the envelope on every refusal, a race between three agents, approvals, the screens and the runner (with a scripted model).

## Assignment checklist

| Requirement | Where |
|---|---|
| Own MCP server connected to an agent | `src/commitmentos/server.py`, the console, `logs/run-*.jsonl` |
| Internet tool | `pincode_lookup` (India Post) |
| CRUD on a local file | `install_area_add` / `install_area_read` / `install_area_remove` on `files/install_areas.json` |
| Prefab UI tool | `show_memory`, prefab-ui 0.22.0 on FastMCP 4.2.11 |
| One prompt uses all three | Demo step 1, one run log |
| Errors tell the model what to do | The envelope's `next_action`; the runner holds the model to it |
| At least 3 contract tests without an LLM | 14 from the TDD, plus more; `tests/output.txt` |
| Video and repo | This repo; the video link goes here |
