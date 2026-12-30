# Brief for Claude Code: review and continue CommitmentOS

You are joining a project that is already built and working. Read this whole brief, then the repo, before you change anything. The owner is Sudipta, a senior ML/CV engineer. He wants direct, technical answers with no beginner explanations, plain text with no emoji, and tables or numbered lists where they help. He likes to know why a design exists and when it fails.

## 1. What this is, in one paragraph

CommitmentOS is a shared memory for a company's AI agents. When every department has its own agent, each one remembers only its own conversations, so promises, ownership and decisions get lost between them. CommitmentOS keeps the facts that have to travel between teams: promises, who's handling what, decisions with their reasons, what we've learned about a customer, and plans in progress. It's stored in a graph (Neo4j). Every agent reaches it through one MCP server, and the server applies the rules before anything is saved. Agents bring only themselves: one URL and one token.

## 2. Why it exists right now

1. **Assignment:** it's Sudipta's final project for the EAG V4 (agentic AI engineering) course. The LMS deadline is **Jan 8, 2027**. He records the demo video around Jan 5 to 6, so the build has to be stable before then.
2. **Product:** after the course it's likely to become his own product and replace an earlier idea called thinking-app (shared memory toward a common goal). CommitmentOS is the sharper version: it says exactly what gets shared.

Order of priority: anything that puts the assignment or the recording at risk comes first. Product work comes after Jan 8 unless he says otherwise.

## 3. Assignment requirements (what the grader checks)

| Requirement | Where it lives now |
|---|---|
| Own MCP server connected to an agent | `src/commitmentos/server.py`, the console, `logs/run-*.jsonl` |
| Internet tool | `pincode_lookup` (India Post API), `packs/accounts/commitmentos_accounts/pincode.py` |
| CRUD on a local file | `install_area_add / _read / _remove` on `files/install_areas.json` |
| Prefab UI tool (prefab-ui on FastMCP) | `show_memory` (prefab-ui 0.22.0 on FastMCP 4.2.11), `src/commitmentos/screens.py` |
| One prompt that uses all three | MCP prompt `promise_free_installation` (`packs/accounts/commitmentos_accounts/tools.py`) |
| Errors that tell the model what to do next | The error envelope's `next_action`, `src/commitmentos/errors.py`; the runner holds the model to it |
| 3 or more contract tests without an LLM, one on permissions or errors | 14 from the TDD and more; `tests/contract/`, results in `tests/output.txt` |
| Demo video | Still to record (Jan 5 to 6) |

His own rule: keep "a viewer can't write" (the auditor's refusal) and "this needs an owner's approval" as separate rules with separate error codes. They are, and they must stay that way.

## 4. The story the demo tells

Read [docs/design/story-a-week-with-nimbus.html](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/story-a-week-with-nimbus.html) first. Short version:

- **Seller:** Ovenly, a commercial-oven company in Karnataka. **Customer:** Nimbus Kitchens, a cloud-kitchen brand in Bengaluru (8 kitchens, 40 ovens bought, 60 more under discussion). All names and numbers are made up.
- **Four team agents**, one named person each: Sales (Ravi), Customer care (Meera), Finance (Anita), Installation (Suresh). **Auditor** (Lata) is read only, and connects from Claude Desktop.
- **Five gaps that private memory leaves:** (1) a promise lands nowhere (free installation, then billed), (2) nobody knows someone is already on it, (3) a decision is undone because the reason was lost (credit reversed), (4) the customer has to say it again (no calls from 12 to 3), (5) agents work against each other's plans (a hold during a big order).
- **The demo:** an Opening beat (Monday 08:30, each team does its own work and the memory stays empty), then nine beats from Monday to Friday. The full table is in the README, and the recording script is [docs/design/expected-state.html](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/expected-state.html): what to type, what every view shows after each beat, and one line to say.
- **His framing, which must not drift:** "the problem is not with a tool. All the existing tools handle this atomic read or write... what goes missing for a non-shared memory perspective?" The story is told in plain human language, with no jargon on the story page.

## 5. Repo and how to run it

- **Repo:** https://github.com/sudiptawipro/commitmentOS (public). On his Mac it's the `commitmentOS` folder.
- **Main includes PRs 1 to 25.** PR 24 brought the PRD, TDD, feature list and README up to date. PR 25 added the control-plane design and this handover folder.
- **What changed on Dec 29:** read [docs/handover/dec-29-changes.md](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/handover/dec-29-changes.md) right after this brief.
- Layout, from [README.md](https://github.com/sudiptawipro/commitmentOS/blob/main/README.md):

```
src/commitmentos/         core: graph store (memory + Neo4j), rules, error envelope, MCP server, approvals, screens, insights
packs/accounts/           Ovenly pack: seed data, pincode lookup, install-area tools, invoices, holds, policy.py (rule list), connect.py (auditor stdio relay), CLI `ovenly`
agent/commitmentos_agent/ agent runner (one loop per pane, own MCP client and token), Gemini adapter, console (static HTML/JS), panes.json, timings
plugins/commitmentos-auditor/  Claude Code plugin: .mcp.json (http) and the audit-a-customer skill
files/install_areas.json  the local file
tests/                    store, contract, agent (scripted model) and architecture tests
docs/                     PRD, TDD, story pages, mockup, feature list, recording script, screenshots
```

- **Run (Mac):** `cp .env.example .env` (tokens, Neo4j password, GEMINI_API_KEY), `docker compose up -d`, `uv sync`, `uv run ovenly reset`, then `uv run ovenly serve` (MCP at http://127.0.0.1:8765/mcp) and `uv run console`.
- **Tests:** `uv run pytest -q` (in-memory store, no model, no network: 96 pass) and `uv run pytest -q -m neo4j` (78 pass, wipes the demo database and restores it, so never run it during a take). `scripts/check_frame.mjs` checks that every console view fits one laptop frame.
- **Transport:** MCP Streamable HTTP (JSON-RPC 2.0) served by Uvicorn via FastMCP/Starlette. Each agent sends a Bearer token, and the server maps the token to an agent and team, so the prompt can't change who's calling. Claude Desktop reaches it through `uv run ovenly connect --as auditor`, a FastMCP stdio-to-HTTP proxy. Plain HTTP routes next to it: `/health`, `/data/customer/<id>`, `/data/insights`, `/data/policy`, `/approvals/...` (heads' cookie sign-in, never MCP), `/admin/reset` (ADMIN_TOKEN).
- **Model:** Gemini only, set entirely through `.env` (`GEMINI_MODEL=gemini-3.5-flash-lite`, `GEMINI_FALLBACK_MODEL`, `MODEL_RETRY_WAITS`, `MODEL_TIMEOUT_SECONDS`, `GEMINI_THINKING_LEVEL`). No defaults in code. Don't switch to another provider or Ollama.

## 6. Design decisions already made (don't reopen unless asked)

1. Neo4j Community in Docker, all local on his Mac (16 GB MacBook Pro). Hosting comes later.
2. One repo. The core (`src/commitmentos`) never imports a pack, and `tests/test_architecture.py` enforces that.
3. 14 MCP tools: 7 core, 7 pack. The internet tool is pincode lookup. The local file is the install-area list.
4. One error envelope `{ok:false, error:{error_code, message, retryable, next_action, details}}`, and `next_action` carries the exact tool and arguments to try next.
5. Writes are idempotent (`request_id`) and versioned (`expected_version` gives VERSION_CONFLICT).
6. A head approves only through the HTTP route with a head's cookie. No agent can approve.
7. The server works out a promise's value from its terms, not from the number the agent sends.
8. **What goes in shared memory** (PR 22, [packs/accounts/commitmentos_accounts/policy.py](https://github.com/sudiptawipro/commitmentOS/blob/main/packs/accounts/commitmentos_accounts/policy.py), shown in Under the hood > What goes in memory). The test: "would another team act differently if they knew it?" There are three layers: tool side effects (server, fixed rule), agent judgment (model), and write checks (server: duplicates, clashes, missing reasons, a second compensation for the same issue). Drafts, routine invoices and one-job crew notes stay as own work.
9. Not wanted now: hooks, `docs/architecture.md`, real photos (the illustrated faces stay), a supervisor agent section, or play/pause in the console (step buttons only).

## 7. Docs (repo copies are the ones to read)

| File | Status |
|---|---|
| [docs/design/story-a-week-with-nimbus.html](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/story-a-week-with-nimbus.html) | Current. Includes "Beyond Ovenly", "What we'd add next" and, after PR 23, "From demo to platform" |
| [docs/design/expected-state.html](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/expected-state.html) | Current recording script: Opening + 9 beats + Lata |
| [docs/design/console-mockup.html](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/console-mockup.html) | Current: the mockup the console was built from |
| [docs/screens/](https://github.com/sudiptawipro/commitmentOS/tree/main/docs/screens) | Current: screenshots at 1440x800 |
| [docs/design/prd.md](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/prd.md), [docs/design/tdd.md](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/tdd.md) | Current after PR 24: 4 teams, Opening + 9 beats, rule list, real architecture drawing (Mermaid) |
| [docs/design/control-plane.md](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/control-plane.md), [docs/design/control-plane-mockup.html](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/control-plane-mockup.html) | Design only: three apps by who uses them (our console, the company admin, the company workspace), how a company onboards itself (sign up, pick pack, register agents, get endpoint and tokens), screens, data model, future core work. Nothing built |
| [docs/design/feature-list.html](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/feature-list.html) | Build order with why, requirements and definition of done. Current after PR 24 |
| [docs/design/story-frozen.md](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/story-frozen.md), `story-when-ai-agents-share-work-old.html` | Kept for the record only |

Use only these GitHub copies. Docs index: [docs/README.md](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/README.md). The story page on main has the full "From demo to platform" section.

## 8. Future plan (product direction, after Jan 8)

The four-agent console becomes one sample client, not the product. The product is:

| Layer | What it does | Who touches it |
|---|---|---|
| Control plane (new UI) | A company admin signs up and gets its own graph and MCP endpoint. They register each agent with a team and role, set rules and approvers, and see the audit trail and costs | Their admin |
| Data plane (built today) | MCP server, rules, write checks, Neo4j | Their agents, over MCP |
| Their agents | Any framework and any model. They connect with our URL and their own credentials | Their engineers |

A customer brings knowledge, not infrastructure: their agents, their approvers, their rules, their business nouns, what counts as memory, and optionally a read-only link to their CRM, billing or ticketing system. The hard part is onboarding, so the first screen worth building is a **pack builder** with industry templates.

The showcase build, in order: (1) a generic core with rules moved out of code into pack config, (2) one pack config format, (3) a second, very different pack such as software incident response, with **zero core code changes**, (4) a hosted endpoint with real sign-in, one graph per company and one credential per agent, (5) a thin control plane, (6) two bring-your-own-agent examples (Claude Desktop plus one other framework). The test: can a new domain go live by writing a pack, with no core code changes? Billing, scale, many connectors, RAG and polish wait until someone wants to pay. Before thinking-app is retired, check whether its event-sourced, rules-governed core is a better base for history and audit.

## 9. What I want from you

**Phase 1: review only, with no code changes.** Read the code, run both test suites (Neo4j via Docker if it's available), and run the console if you can. Then give me one report:

1. **Recording risks first:** anything that could break or mislead during the nine beats on video. Check each beat against [docs/design/expected-state.html](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/expected-state.html) and [agent/commitmentos_agent/panes.json](https://github.com/sudiptawipro/commitmentOS/blob/main/agent/commitmentos_agent/panes.json).
2. **Assignment fit:** go through each row of section 3. Is it really met, and could a grader misread it?
3. **Correctness and safety:** auth and token mapping, read-only enforcement, approval flow, version and idempotency races, Neo4j transaction use, error envelope consistency, anything sync that blocks the event loop under Uvicorn, secrets handling.
4. **How dependent it is on the model:** where the demo still relies on flash-lite choosing right, and whether a server rule (layer 1 or 3) should take it over, as PR 22 did for beats 3 to 5.
5. **Core vs pack leakage:** the import test passes, but domain words remain in the core. Examples: `OUTSIDE_INSTALL_AREA` in `src/commitmentos/errors.py` and `insights.py`, "customer, order, invoice or ticket" wording and examples in `rules.py` and `model.py`, and a comment about late ovens in `rules.py`. List what has to move into pack config for "a new pack with zero core changes" to be true.
6. **Docs drift:** PR 24 brought the PRD, TDD, feature list and README up to date. Check them against the code anyway, and report anything that still doesn't match.
7. **Control plane design (PR 25):** review it as a design. Is the flow sound? What does the core really need to support it (tenancy, token registry, pack per company, isolation), how much work is that, and what's the riskiest part for the existing nine beats? Answer the design's open questions with a recommendation each, but leave the decisions to Sudipta.
8. **Test gaps:** what's untested that the video or the product depends on.

For each finding, give: severity (blocks recording / should fix before Jan 8 / product later), file and line, what's wrong, and the fix you'd make. End with a short ordered fix list.

**Phase 2: code, only after Sudipta picks from your list.** Work rules:
1. Never push to main. One small branch and PR per fix, each with a clear title. He merges with a merge commit.
2. Keep both test suites green and add a test for each fix. Update `tests/output.txt` the way the repo already does.
3. Don't change the story, beat wording, team names or the recording script without his yes. If a code fix changes what a beat shows, update [docs/design/expected-state.html](https://github.com/sudiptawipro/commitmentOS/blob/main/docs/design/expected-state.html) in the same PR and say so.
4. Don't add new dependencies, providers or services without asking.
5. Never write real secrets. `.env` stays out of git, and `.env.example` holds placeholders only.
6. Steps that need his Mac (Docker, Claude Desktop, recording) are his: list them at the end of each PR description.
7. Keep the console fitting one 1100x680 frame (`scripts/check_frame.mjs`).

Start with Phase 1 now.
