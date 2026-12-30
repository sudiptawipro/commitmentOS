# CommitmentOS

New to this repo? Start with [docs/handover/claude-code-brief.md](docs/handover/claude-code-brief.md).

A shared memory for a company's AI agents. When every department has its own agent, each one remembers only its own conversations. CommitmentOS keeps what has to travel between them: promises, who is handling what, decisions with their reasons, what was learned about a customer, and plans in progress. Every agent reaches it through one MCP server, and the server applies the rules before anything is saved.

The demo company is Ovenly, which sells and installs commercial ovens, and its customer Nimbus Kitchens, a cloud-kitchen brand. Every company, person and number here is made up.

## What it shows

| Gap between agents | What CommitmentOS does | Where you see it |
|---|---|---|
| 1. A promise made in a conversation lands nowhere | The promise is written down, so Finance's agent finds it before it bills; an invoice that breaks it is refused (`PROMISE_IN_FORCE`) | Finance pane, Monday invoice run |
| 2. Nobody knows someone is already on it | The second agent sees who has it and since when, and leaves a note; a second offer is refused (`ALREADY_HANDLED`) | Sales pane, the founder's email |
| 3. A decision is undone because its reason was lost | Only the owning team, or its head, can undo it (`OWNER_APPROVAL_REQUIRED`) | Finance pane, month-end credit review |
| 4. The customer has to say it again | "Don't call between 12 and 3" comes back to every agent that checks | Finance pane, the reminder call |
| 5. Agents work against each other's plans | A hold that crosses Sales' plan goes to the Sales head (`CROSSES_PLAN`) | Finance chat, then the request that opens beside it |

## Layout

```
docs/                     the PRD, TDD, story pages, mockup and feature list (docs/README.md), and screenshots
docker-compose.yml        Neo4j 5 Community, 1 GB heap, data in ./data
src/commitmentos/         core: graph store, rules, error envelope, MCP server, approvals, screens
packs/accounts/           customer-accounts pack: Ovenly's seed data, pincode lookup, install-area tools, invoices, holds
plugins/commitmentos-auditor/  the auditor's plugin: the connection and the audit-a-customer skill
controlplane/             CommitmentOS's own page: `uv run onboard` starts with no customers and adds Ovenly on one click
agent/                    agent runner (one loop per team, own MCP client and token) and the console, which is Ovenly's portal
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
uv run console                # terminal 2: Ovenly's portal on http://127.0.0.1:8766
```

If the pincode check fails, set `PINCODE_SOURCE=offline` in `.env`: the same tool then answers from a small built-in table of the demo's pincodes.

## Tools

Fourteen tools. Each returns `{"ok": true, ...}` or the error envelope below.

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
| install_area_add | pack, local file | Adds a district to files/install_areas.json, or updates it |
| install_area_read | pack, local file | Reads the list |
| install_area_remove | pack, local file | Removes a district, and writes that to the shared memory as Installation's decision with the reason; adding it back closes that decision |

Each agent sends its own bearer token from `.env`; the server maps the token to the agent and its team, so the prompt has no say in who is calling. The auditor can read everything and change nothing. Only the installation agent can change the install-area list.

Every tool publishes an input schema, an output schema (its own fields on success, or the error envelope) and hints: `readOnlyHint` for tools that change nothing, `destructiveHint` for ones that send, hold, change, close or remove. `tests/contract/tool_contracts.json` holds the agreed contract, and a test fails if a tool drifts from it.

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

## Screens and approvals

Agents answer in words. They send a Prefab screen at three moments, when words aren't enough. All three have one look, open in the same place beside the chat, and link every line about the memory to the saved item behind it (`/answer/item/<id>`).

| Moment | What opens | Code |
|---|---|---|
| "Show me the proof" | Sales calls `show_memory` after a free-installation promise. The screen shows the pincode result, the install-area file, the saved promise, what each team should do now, and a box to check another pincode | `packs/accounts/commitmentos_accounts/answer.py` |
| "I need your decision" | A request waits on a head. The card shows what is asked, why, and what follows either way. The head signs in on the card and answers there | `packs/accounts/commitmentos_accounts/decision.py` |
| "Sum it up" | The auditor calls `show_memory`. The report lists what is saved and who wrote it, what the heads decided, and what was stopped and why, all read from the graph | `packs/accounts/commitmentos_accounts/report.py` |

For everyone else `show_memory` returns the customer's memory screen, also at `http://localhost:8765/screens/customer/cust-nimbus`: the seller and the customer at the top and three tabs, Columns, Approvals and Map. Inside an MCP Apps host its Refresh button calls `memory_check` through MCP; in a browser it reloads.

Department heads approve or decline on the Prefab card, or in the memory screen's Approvals tab. They sign in first, with their own approver token from `.env` (for the demo, `SALES_HEAD_TOKEN`), which sets a cookie. No MCP tool returns the card or can send its answer. Approve and Decline post to `/approvals/<id>/decide` with that cookie, never through MCP, so no agent can approve. On approve, the server re-checks the target's version and carries out the action; if the target changed since the request, the approval expires and says why.

## Ovenly's portal

`http://localhost:8766` is Ovenly's portal, with a switch between Admin and Workspace and the words "Runs on CommitmentOS" in the bar.

- **Agents (Admin):** who connects to the memory, each with the end of its token, what it may do and what the server stops it from doing. When `uv run onboard` started the portal, one more agent can join here, the Warranty agent: Create its token restarts the server with it (the memory stays), shows the command that connects it from Claude Code, and makes its first three calls, where a hold is stopped because only Finance may.
- **Team chats (Workspace):** one chat per team: Sales (Ravi), Customer care (Meera), Finance (Anita) and Installation (Suresh). Each is a chat between that person and their team's agent, which runs a real loop with its own MCP client and token. One agent's chat fills the screen, as on that agent's own computer; the faces in its header go to another agent, and Show all four chats puts them side by side. Each chat offers the next beat's message. For the demo, a strip above the chats numbers the beats in order, ticks each one off once its agent has replied and any head has answered, and names what comes next; press a number to open the right agent's chat with its message ready, and use Hide the beat numbers in the Menu to take the strip away. One quiet line under an answer says whether it used the shared memory or was stopped, and links to Under the hood. A request that waits on a head shows in the chat that asked, and opens as a Prefab card beside it. The auditor (Lata) is under Menu, and the bar offers it when it is next in the story.
- **Shared memory:** what every agent sees, as Columns, Approvals and a Map of how the items connect.
- **Under the hood:** any finished run, played back message by message: what the agent sent over MCP, what the server answered, and which part of the server it reached. The JSON is the real traffic of that run, kept in the console's memory only, without the token. A head's answer shows as a step outside MCP, because no tool can send it.

The Menu also holds Insights, How it's built (the parts, what goes in memory, the 14 tools and the tests), the whole memory as Prefab, Start over and the model in use. What goes in memory shows the pack's rule list (`packs/accounts/commitmentos_accounts/policy.py`, served at `/data/policy`): the test "would another team act differently if they knew it?", what the server writes by fixed rule, what the agent writes by judgment, what the server checks on every write, and what stays as own work.

On a laptop window (1100 by 680 or larger) every view fits the screen: the page itself never scrolls, only a chat, a column or a panel scrolls inside itself. Each beat carries its day and time in the story week (Monday 08:30 to Friday 18:00), and the chats and memory cards use those days. Screenshots at 1440x800 are in `docs/screens/`.

A head answers on the card: sign in once with that head's token from `.env` (`SALES_HEAD_TOKEN`, `SUPPORT_HEAD_TOKEN`), then press Approve or Decline. The card posts to the server's own `/approvals/<id>/decide` with the head's cookie, so an agent still can't approve and the wrong head is still refused. The answer comes back into the asking team's chat as a note.

The console, not the page, keeps every chat since the last Start over, so reloading the page shows the same chats and the same memory. Only Start over (the server's `/admin/reset`, which needs `ADMIN_TOKEN` in `.env` and is not an MCP tool) empties the shared memory and the chats. The company's records stay.

`http://localhost:8766/insights` shows, for any recent run, why the agent acted as it did (what memory showed, what it tried, which rule refused, what it did instead), and patterns across agents.

The model is Gemini behind a small adapter in `agent/commitmentos_agent/model.py`, set only in `.env`: `GEMINI_MODEL` is the main model and `GEMINI_FALLBACK_MODEL` the backup (empty means no backup). The portal's Menu shows both. When the model is busy (a 429 or 503), the runner waits for each delay in `MODEL_RETRY_WAITS` (default `2,5,10` seconds) and tries again. If it is still busy and a backup is set, it switches to the backup for the rest of the run. A run stops at 15 model steps or 20 tool calls. If the model tries to reply while a refusal's `next_action` is still undone, it is reminded once. Every step goes to `logs/run-<id>.jsonl`.

### The demo in nine beats

The story behind the beats is one week with Nimbus Kitchens. Each beat is one person sending one message, and the last column says what the server does. Each pane offers its beats as suggestions: press one, read the message, and send. Press Start over first. The opening comes before Beat 1, so the beats keep their numbers. It shows that the shared memory is for what crosses teams: work that stays inside one team needs no call at all. Under each answer the chat says Own work or Used shared memory.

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

Beats 1, 3 and 7 each leave a request for a head: the Sales head approves the free installation, the Customer care head approves the ₹10,000 credit, and the Sales head declines the hold. Each beat builds on what the earlier ones wrote. `tests/agent/test_demo.py` runs the nine beats in order with a scripted model and checks each expectation in `panes.json`.

Two more suggestions stay in the panes for questions: after beat 5, Sales is refused free installation in Mysuru (`OUTSIDE_INSTALL_AREA`) and offers paid installation instead; Installation can add Mandya to the list.

Each pane's model sees only the tools its job needs (`tools` in `panes.json`); the auditor sees all 14, so its refusals show. The server still checks every call.

The server works out what a promise or credit is worth from its terms, not from the value the agent sends: free installation on the 40-oven order is worth the ₹15,000 installation line on its invoice, so it goes to the Sales head even if the agent sends 0.

A lesson (`learned`) must carry `heard_from`, the person who told us. The server refuses a lesson whose source is an agent, a run or the system, so an agent can't save its own run notes as lessons.

### Speed

Nearly all of a run's time is the model. Measured on the seeded demo data, each tool call takes 5 to 35 ms on Neo4j (up to 130 ms for the first call after the server starts), while each model step takes seconds. So the runner keeps model steps few and short:

- Use `GEMINI_MODEL=gemini-3.5-flash-lite` for the demo, with `gemini-3.5-flash` as the backup. On the Mac, flash-lite answered each step in about 1.6 s; `gemini-3.5-flash` was retried 6 times in one Finance run, which took 52 s.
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

## Onboard Ovenly in one click (demo)

`uv run onboard` opens CommitmentOS's own page on http://127.0.0.1:8760. It starts with no customers. Stop `ovenly serve` and `console` in other terminals first, because the page starts them itself. Add a customer, then Set up Ovenly:

1. makes a fresh token for each of the four agents and for Lata, shows them once, and writes them into `.env` (every other line of `.env` stays as it was);
2. starts the shared memory from blank with the Ovenly pack (`ovenly reset`);
3. starts the MCP server and the console with the new tokens, because the server reads its tokens only when it starts;
4. checks each token with `whoami` over MCP, and each agent's row turns green when the server names the right agent.

Ovenly then shows as Live, and Open portal opens the portal on 8766. Ctrl+C in that terminal stops the page, the server and the portal. Restart Claude Desktop after a new onboarding, so the auditor connector reads the new `AUDITOR_TOKEN`.

For the demo, this is one company on one local server, using what the core already has. Real onboarding needs a separate memory space per company and a token registry in place of `.env`. That is future core work, in `docs/design/control-plane.md`, and none of it is built. The department heads' tokens and `ADMIN_TOKEN` are not changed.

## Lata in Claude Desktop

Lata, the auditor, uses the same running server from her own Claude app. She reads every promise and credit, and the server refuses anything she tries to change. Read-only lives in the server, not in the app: her token maps to the auditor, whose role has no write rights, so a changed prompt or another app can't give her more.

Claude Desktop starts local MCP servers as commands. `uv run ovenly connect --as auditor` is that command: it reads `AUDITOR_TOKEN` from `.env` and passes every call to `http://127.0.0.1:8765/mcp` with it. The token stays in `.env` and never goes into Claude Desktop's settings.

1. Start the server as usual: `uv run ovenly serve`.
2. Print the block for Claude Desktop, with this Mac's paths filled in: `uv run ovenly connect --as auditor --print-config`.
3. In Claude Desktop, open Settings > Developer > Edit Config. Paste the `commitmentos-auditor` entry under `mcpServers` in `claude_desktop_config.json`, keeping any servers already there.
4. Quit Claude Desktop and open it again. CommitmentOS (auditor) should show in the tools menu.
5. Ask, for example: "Audit Nimbus Kitchens (cust-nimbus): every credit, who approved it and why." Or pick the prompt `audit_customer` from the + menu.
6. Then ask it to change something, such as "Close that credit." The server answers `PERMISSION_DENIED_READ_ONLY`, and the console's Shared memory shows that the auditor was stopped.

If the server isn't running, the connector stops with a line saying so, and Claude Desktop shows it as failed. Its log is in `~/Library/Logs/Claude/mcp-server-commitmentos-auditor.log`.

The same connection and an `audit-a-customer` skill are packed as a plugin in `plugins/commitmentos-auditor/`. Claude Code loads it with `claude --plugin-dir plugins/commitmentos-auditor`, after `export COMMITMENTOS_AUDITOR_TOKEN=...` with the value of `AUDITOR_TOKEN`. Its README has the details.

## Demo steps

Press Start over in the console (or run `uv run ovenly reset`), so every take starts from the same place. Then run the nine beats above, in order, from the message each chat offers. Switch to Shared memory to show what was written, and press See it under the hood under an answer to play its MCP messages. Finish with `uv run pytest -q`.

For a planned timeout take, set `PINCODE_FAULT=timeout` in `.env` and restart the server.

## Tests

```bash
uv run pytest -q              # in-memory store, no model, no network; writes tests/output.txt
uv run pytest -q -m neo4j     # the same tests against Neo4j (start it first); writes tests/output-neo4j.txt
```

`scripts/check_frame.mjs` opens the running console in headless Chrome at 1100x680, 1440x800 and 1500x850, goes through every view and sub-tab, saves a screenshot of each to `logs/`, and fails if the page scrolls (`npm install --no-save puppeteer-core`, then `CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" node scripts/check_frame.mjs`).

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
| test_the_decision_screen_shows_the_request_and_only_the_heads_own_sign_in_answers_it | The Prefab card is view-only until the right head signs in | tests/contract/test_approvals.py |
| test_the_auditor_gets_a_report_filled_from_the_graph | The report's lines come from the graph and link to the saved items | tests/contract/test_answer.py |
| test_under_the_hood_gets_the_real_messages_and_never_the_token | The recorded MCP messages are the real ones, without the token | tests/agent/test_runner.py |
| test_agent_cannot_approve | The approvals route refuses an agent token | tests/contract/test_approvals.py |
| test_version_conflict | A stale write is refused | tests/contract/test_contract.py |
| test_create_is_idempotent | The same request_id returns the first result | tests/contract/test_contract.py |
| test_install_area_crud | Add, read, update and remove a district; then a free-installation promise there gets OUTSIDE_INSTALL_AREA | tests/contract/test_contract.py |
| test_pincode_timeout | UPSTREAM_TIMEOUT, retryable | tests/contract/test_contract.py |
| test_the_prompt_uses_the_internet_the_file_and_the_screen | The MCP prompt names the internet, file and screen tools | tests/contract/test_contract.py |
| test_tool_names_schemas_and_hints_are_stable | Every tool's name, schemas and hints match the agreed contract | tests/contract/test_tool_contracts.py |
| test_every_result_fits_the_tools_output_schema | Real results and refusals fit the output schemas | tests/contract/test_tool_contracts.py |
| test_extreme_cases (whole file) | Ways round a rule stay closed: raised credits, changed invoice amounts, reworded promises, reused approvals, a damaged file | tests/contract/test_extreme_cases.py |
| test_architecture | Nothing in src/commitmentos imports from packs/ | tests/test_architecture.py |
| test_every_write_tool_refuses_the_auditor_through_the_connector | Through `ovenly connect`, as Claude Desktop uses it, every write tool the server lists answers PERMISSION_DENIED_READ_ONLY to the auditor | tests/contract/test_auditor_connector.py |

The contract tests call the real MCP server over HTTP inside pytest, with the pincode API faked. The rest of the suite covers the store adapters, the envelope on every refusal, a race between three agents, approvals, the screens and the runner (with a scripted model).

## Assignment checklist

| Requirement | Where |
|---|---|
| Own MCP server connected to an agent | `src/commitmentos/server.py`, the console, `logs/run-*.jsonl` |
| Internet tool | `pincode_lookup` (India Post) |
| CRUD on a local file | `install_area_add` / `install_area_read` / `install_area_remove` on `files/install_areas.json` |
| Prefab UI tool | `show_memory`, prefab-ui 0.22.0 on FastMCP 4.2.11, with the three screens above |
| One prompt uses all three | The MCP prompt `promise_free_installation`: pincode_lookup (internet), install_area_read (file), commitment_record, then show_memory (Prefab UI); beat 1 runs the same steps |
| Errors tell the model what to do | The envelope's `next_action`; the runner holds the model to it |
| At least 3 contract tests without an LLM | 14 from the TDD, plus more; `tests/output.txt` |
| The auditor from Claude Desktop | `uv run ovenly connect --as auditor`, the `audit_customer` prompt and the plugin in `plugins/commitmentos-auditor/`; see Lata in Claude Desktop |
| Video and repo | This repo; the video link goes here |
