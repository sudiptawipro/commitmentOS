# CommitmentOS control plane

A design, not a build. Nothing here exists in the code yet, and nothing in the core changes for it. The clickable mockup is `docs/design/control-plane-mockup.html`.

## Why

In the demo, one company is wired in by hand: its teams and agents are in the pack's seed, and its tokens are in `.env`. To be a platform, a company has to set itself up without us. The control plane is where that happens: an admin signs the company up, describes its teams and rules, adds its agents, and gets one address that only its agents can use.

The hard part is not hosting. It is letting a company describe its teams, who approves what, and what counts as a promise, without anyone writing code for it. So the control plane is mostly a pack builder.

## The three layers

```mermaid
flowchart LR
  subgraph CP["Control plane (this design)"]
    W[Onboarding and settings<br/>for the company's admin]
    REG[(Company registry<br/>teams, agents, rules, token hashes)]
  end
  subgraph DP["Data plane (built today)"]
    MCP[CommitmentOS MCP server<br/>tools, rules, checks]
    G[(The company's own graph)]
  end
  subgraph Theirs["The company's agents"]
    A[Sales, Customer care,<br/>Finance, Installation]
    L[Lata in Claude Desktop]
  end
  W --> REG
  REG -->|admin API: set up the space,<br/>apply teams, agents and rules| MCP
  A -->|MCP + bearer token| MCP
  L -->|MCP + bearer token| MCP
  MCP --> G
```

Agents never talk to the control plane. They know one address and their own token, exactly as the console's agents and Lata's connector do today. Heads approve on the data plane's approvals page, as they do now.

## Onboarding, step by step

Ovenly is the example: the admin is Priya, who runs operations.

| Step | What the admin does | What CommitmentOS does |
| --- | --- | --- |
| 1. Sign up | Enters the company's name and their own work email | Creates the company and a private space for it: its own graph, its own MCP address |
| 2. Pick a starting pack | Chooses "Customer accounts" (customers, orders, invoices, tickets) | Copies the pack's nouns, memory kinds and rule list into the company, ready to edit |
| 3. Name the teams | Sales, Customer care, Finance, Installation, and Audit; one head per team, with an email | Invites each head to sign in as an approver |
| 4. Add the agents | One row per agent: name, team, what starts it, and a role (writes, or reads only) | Gives each agent a token, shown once |
| 5. Set the rules | Who approves what above which amount (promise ₹15,000 to the Sales head, credit ₹10,000 to the Customer care head); which teams may make which kinds; extra rights such as "Installation keeps the install-area list" | Saves them as the company's pack settings |
| 6. Choose the memory kinds and what goes in them | Keeps, renames or turns off the kinds the template suggests, adds a custom kind with the base type it behaves like, then reads the rule list with its test, "would another team act differently if they knew it?", and switches lines on or off | Saves the kinds and the memory list, and says which rules stop when a kind is turned off |
| 7. Connect | Copies the address and each token into each agent's settings. For Lata, a ready block for the auditor plugin's .mcp.json, or the small relay `ovenly connect` uses today for Claude Desktop | Shows each agent as Waiting until its first call, then Connected |
| 8. Check it works | Runs "Try a promise" against a sample customer, or sends one real message | Shows the calls and any refusal, the same way Under the hood does |

After the last step the admin sees "Your 4 agents and Lata are connected", and the home screen takes over.

## Screens

The screens split into three apps, by who uses them. The mockup switches between them at the top.

| App | Who uses it | Screens |
| --- | --- | --- |
| CommitmentOS console | Our platform team | Companies, with each one's health and usage; pack templates. It never shows what a company's memory holds |
| Company admin (the control plane) | Each company's admin, self-service | Setup in four screens (workspace, template, pack builder, agents), then Pack and Agents and tokens |
| Company workspace | That company's heads, staff and auditor | Home, Shared memory, Approvals, Under the hood, and an optional agent chat |

The admin's four setup screens cover the eight steps above:

| Screen | What it shows |
| --- | --- |
| Workspace | Company, address, region and admin, and what the company gets: its own memory space, its MCP endpoint, an approvals page and an audit trail |
| Template | Starting packs to pick from, each with its teams, nouns and rules |
| Pack builder | Teams and heads; memory kinds, each with the base type it behaves like; rules as plain sentences with on and off; what goes in memory, with the test and the three layers; business nouns |
| Agents | Each agent with its team and role; its token, shown once and then masked; connect snippets for Claude Desktop, Claude Code, Python and curl; a connection check that turns green as each agent calls in |

In the workspace, Approvals is where a head decides, never through MCP. Under the hood holds the audit trail of calls, refusals and heads' decisions, which nobody can edit, and usage per agent and per rule. The agent chat is a playground or a ready-made agent screen; most companies keep their agents in their own tools, such as Slack, a CRM or a help desk.

## Memory kinds

No company is made to use Ovenly's five kinds. The template suggests a set, and the admin keeps, renames or turns off each one, or adds a custom kind. The one guardrail: every kind behaves like one base type the core understands, because the server's rules work on base types, not on names.

| Base type | What the server does with it |
| --- | --- |
| commitment | Stops an action that would break it, such as an invoice line |
| owner | Tells a second team who is on it, and has it leave a note |
| decision | Refuses one without a reason; only the owning team can undo it |
| finding | Brings it back to every agent that checks, with who said it |
| plan | Sends an action that crosses it to the plan owner's head |
| risk | Shows it before an agent acts |
| dependency | Lets the waiting team see when the other team moves |

Turning a kind off also turns off the rules that depend on it, and the pack builder says so plainly, for example "With no owner kind, agents won't be told when someone is already on it."

| Template | Kinds it suggests, with their base types |
| --- | --- |
| B2B equipment seller | Promises (commitment), Who's handling what (owner), Decisions and why (decision), What we've learned (finding), Plans (plan) |
| Research and build team | Experiments (plan), Interfaces agreed (commitment), Findings (finding), Open questions and assumptions (risk), Risks (risk), Plans (plan) |

Items can also end on their own: a kind can carry "ends when", and the server closes the item when that passes, with who and why.

## Data model

| Record | Holds |
| --- | --- |
| Company | name, admin, region, plan, status |
| Space | the company's MCP address and its graph (one database per company) |
| Pack | the starting template's id and version, plus the company's edits: nouns, kinds, rules, memory list |
| Kind | the company's name for it, its base type, on or off, and an optional "ends when" |
| Team | name, head, approval limits, kinds it may write |
| Person | name, email, the team they head, approver sign-in |
| Agent | name, team, what starts it, read-only or not, extra rights, status, last seen |
| Token | who it belongs to (agent or person), a hash and a short prefix, created, last used, revoked |
| Settings change | who changed what, before and after, when |

Team, Agent and the rules are what the pack's `OrgSpec`, `TeamSpec`, `AgentSpec` and `MEMORY_POLICY` hold today. The control plane only lets a company write them through a form instead of a Python file.

## How it talks to the data plane

- **Set up a space:** create the company's graph and start its MCP address.
- **Apply settings:** send teams, agents, rules and the memory list to the space. The data plane writes them the way `apply_org` does today, and reads the memory list the way it reads `core.memory_policy`.
- **Check a token:** the data plane looks up a token's hash to find the agent or head, instead of reading `.env`.
- **Read activity:** calls, refusals and approvals for the Home and Usage screens, read-only.

All of this is an admin API between the two planes, never MCP, so no agent can change its own rights.

## What the core would need later

None of this is done, and this design changes no code. It is the list for when the platform is built:

1. **One company per space:** each company's graph kept apart, with the company named on every call.
2. **A token registry:** tokens looked up by hash from the registry, in place of the `*_TOKEN` names in `.env`.
3. **A pack per company:** the pack's settings loaded from data the control plane sends, not from the seed in code.
4. **Rules from settings:** approval limits, kinds per team and extra rights read from those settings.
5. **An admin API:** set up a space, apply settings, read activity; separate from MCP and from the approvals page.
6. **Isolation tests:** a token for one company can never read or write another company's memory.
7. **Kinds as pack settings:** each company's kinds, with their names and base types, loaded from the pack instead of the fixed list in the core today.
8. **Rules keyed on base types:** each rule names the base type it protects, not a kind's name, and stops when no kind of that type is on.
9. **Items that end on their own:** the server closes an item when its "ends when" passes, and records who and why.

## Security

- A token is shown once, when it is made. Only its hash and a short prefix are kept.
- A token can be rotated or revoked at any time; the old one stops working at once.
- Each token belongs to one agent or one head. An agent's token can never approve, and the approvals page refuses it, as today.
- Read-only stays on the server: an auditor's token has no write rights, whichever app uses it.
- Every settings change is kept in History, which nobody can edit.
- Heads sign in as people, by email link at first and single sign-on later.

## Out of scope

Billing and payment, single sign-on, connectors to a company's real CRM or billing system, a marketplace of packs, and hosting in more than one region.

## Open questions

1. Who signs up: any admin by themselves, or only after we invite them?
2. Should a company bring its own database, or always use ours?
3. Are approval limits per team enough, or does a company need limits per customer or per amount band?
4. How does a company change its pack later without breaking items already in memory?
5. Do heads approve only on our page, or also in Slack or email?
6. Is one token per agent enough, or should a token also carry which customers the agent may touch?
