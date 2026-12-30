# What changed on Dec 29

Read [claude-code-brief.md](claude-code-brief.md) first, then this. It covers what changed after the brief was first written.

## 1. Merged to main

| PR | What it did |
| --- | --- |
| 20 | Copied every design doc into docs/ |
| 21 | The auditor can read closed items; invoice 881 shows its sent lines |
| 22 | Fixes from the Mac run. The server refuses a second compensation for the same issue (beat 4), records Meera as handling the ticket when a credit is given (beat 3), and writes Installation's decision when Mysuru is removed (beat 5). Tool lines name what they really touched. Adds the pack's rule list (`packs/accounts/commitmentos_accounts/policy.py`) and the Under the hood tab "What goes in memory" |
| 23 | "From demo to platform" on the story page |
| 24 | PRD, TDD, feature list and README brought up to the four-team build; the console port is 8766 |
| 25 | Design only: `docs/design/control-plane.md`, `docs/design/control-plane-mockup.html` and this handover folder. Nothing built |

Tests: 96 on the in-memory store, 78 on Neo4j.

## 2. Product direction

- CommitmentOS is the platform. Ovenly is the first company onboarding and bringing its own agents, and the video will be framed this way.
- Agents barely change: each one already needs only `COMMITMENTOS_URL` and a Bearer token. The real work is on the server: a token registry instead of `.env`, a company-scoped graph, a pack per company, and isolation between companies.
- The UI splits into three apps by who uses them:
  1. **CommitmentOS console** (the platform team): companies, health and usage, pack templates. It never shows a company's memory.
  2. **Company admin** (the self-service control plane): onboarding, the pack builder (teams, heads, rules, what goes in memory, nouns), agents and tokens, the connection check.
  3. **Company workspace** (the company's people): shared memory, approvals (heads only, never through MCP), under the hood (audit, calls, refusals), and an optional agent chat as a playground, since most companies keep their agents in their own tools.
- Memory kinds are chosen at onboarding, not forced on every company: the template suggests a set, the admin can rename, turn off or add kinds, and each kind maps to a base type (commitment, owner, decision, finding, plan, risk, dependency) that the server's rules work on. The demo keeps Ovenly's five. See "Memory kinds" in `docs/design/control-plane.md`.

## 3. Hard limits for now

- Don't change anything in `src/commitmentos` (the core).
- Nothing gets built for the product layer until Sudipta says so.

## 4. What to do, in this order

1. Phase 1 review as the brief says: a report only.
2. Then review the control-plane design against section 2:
   - Is the three-app split sound?
   - What exactly would the core need (tenancy, token registry, pack per company, isolation tests), and how much work is it?
   - What's the smallest version that could be shown in the video before Jan 8 without risking the nine beats?
   - Give a recommendation on each open question in the design, and leave the decisions to Sudipta.
