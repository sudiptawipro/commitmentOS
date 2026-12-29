# CommitmentOS PRD

Dec 26, 2026 · @Sudipta

## Why

Companies are giving each department its own AI agent: one for Sales, one for Support, one for Billing. Each agent remembers its own conversations and nothing else. The systems underneath are fine; the sales tool, help desk and billing system all save their records safely. What doesn’t travel is what each agent knows: what it promised, what it is working on, why it decided something, and what it learned about the customer. Between people that travels in a word at the next desk. Between agents, nothing carries it.

The full story, with a step-through of each case, is on the page [When AI agents share work](https://claude.ai/artifact/XYoh2gFH5YSt4fQm4TrY6r). Every company, person and number in it, and in this project, is made up.

## The five gaps

The example throughout is Ovenly, which sells and installs commercial ovens, and its customer Nimbus Kitchens, a cloud-kitchen brand opening new kitchens across the city.

| Gap | What happens at Ovenly | What CommitmentOS does |
| --- | --- | --- |
| 1. A promise made in a conversation lands nowhere | The sales agent tells Nimbus installation is free. The billing agent later bills ₹15,000 for it | The promise is written down where it is made. An invoice that breaks it is refused |
| 2. Nobody knows someone is already on it | The support agent and the account agent both answer the same late-delivery email, with different offers | “I’m on this” is written down. The second agent is told who has it and since when, and leaves a note instead |
| 3. A decision gets undone because the reason was lost | Support gives a ₹10,000 goodwill credit; at month end the billing agent sees no reason and reverses it | A decision can’t be saved without its reason. Only the team that made it can undo it, or its head must agree |
| 4. The customer has to say it again | Nimbus tells Support “don’t call between 12 and 3”; Collections calls at 1:10 | What one agent learns about a customer comes back to every agent that checks before acting |
| 5. Agents work against each other’s plans | Collections puts Nimbus on hold while Sales is closing a ₹40 lakh order that includes an extra week on that invoice | Plans are visible before they happen. An action that cuts across another team’s plan goes to that team’s head first |

## Why today’s tools don’t close the gaps

| Approach | What it gives | What it misses |
| --- | --- | --- |
| Each agent’s own memory | An agent that gets better at its own job | Nobody else can read it. A shared folder anyone can edit has no owners and no rules |
| Agents talking to each other (A2A) | A phone line between agents | Nothing is written down, an agent must know whom to ask, and every pair needs its own conversation |
| The company’s systems, or one central database | A safe record of what was done | No row for a promise said in a chat, a plan not yet carried out or the reason for a credit, and nothing makes an agent look before it acts |

All three stay. CommitmentOS sits beside them, and agents can still talk over A2A.

## What we are building

CommitmentOS is the company’s shared memory of five things: promises, who is handling what, decisions with their reasons, what was learned about a customer, and plans in progress. Each item is linked to what it is about (a customer, an order, an invoice), to the agent that wrote it, to the team that owns it and to the person who agreed.

Agents reach it through MCP, so any agent, whoever built it and whatever model it runs on, plugs in the same way. Before acting on a customer, an agent checks it. After promising, planning or deciding, it writes there. When an agent is told no, the reply says what to do next.

The core knows nothing about ovens. A small add-on, the customer-accounts pack, teaches it Ovenly’s customers, orders, invoices and tickets. Other add-ons, such as a grocer’s stock or new-hire onboarding across HR and IT, are described but not built.

## Who uses it

| Who | What they do |
| --- | --- |
| Department agents: Sales, Support, Account, Billing, Collections, Installation | Started by a person asking in plain words, or by an event such as a new ticket or an overdue invoice. Check before acting, write after promising, planning or deciding |
| Department heads: Sales head, Support head, Finance head, Collections lead | Approve or decline, in the Approvals screen, a change that crosses a promise or plan their team owns, or a promise or credit above a set limit |
| Auditor | Reads everything, changes nothing |

The rule is simple: whoever owns the promise or plan being crossed decides. An agent never approves, and neither does the person who asked it. The limits are seed settings: a promise worth ₹15,000 or more needs the Sales head, and a credit of ₹10,000 or more needs the Support head.

In the demo, one person plays every role: typing as the sales rep, letting the billing and collections agents run, and approving or declining as the Sales head.

## The demo

One prompt, typed into the sales agent’s pane, uses the internet tool, the local file and the Prefab screen. The pincode lookup goes online for the district, then reads Ovenly’s install-area list, a local file the installation agent keeps:

> “Nimbus Kitchens is opening a new kitchen at pincode 560034. Check we install there, confirm their 40-oven order with free installation and show me their shared memory.”

Then four short beats:

1. The billing agent runs the Monday invoices. It is refused the installation line because of the promise, and sends the invoice without it.
2. The collections agent tries to hold Nimbus for invoice 881. The hold crosses Sales’ plan, so a request goes to the Sales head, who declines it in the Approvals screen.
3. The installation agent removes a district from the install-area list. The next free-installation promise for a kitchen there is refused, and Sales offers paid installation instead.
4. The auditor tries to change a record and is refused.

The video runs 4 to 6 minutes: the problem in 30 seconds, the tools, the prompt, the install-area file on disk, the refusals and the approval, and the tests.

## Scope

| In | Out |
| --- | --- |
| The five gaps for Ovenly’s customer accounts, shown with Nimbus Kitchens | Real CRM, help desk or billing systems; seeded stand-ins play them |
| Six department agents and an auditor, in one agent console | A2A itself; agents may use it, but it isn’t built here |
| An Approvals screen for department heads | Real sign-in; tokens are demo-grade |
| One add-on pack, contract tests and a demo video | Other packs, more than one customer on screen, hosting beyond the laptop |

## Done when

Every row is visible to a grader in the video, the logs or the README.

| Assignment requirement | Evidence |
| --- | --- |
| Own MCP server connected to an agent | The console log shows each tool call |
| Internet tool | The pincode lookup’s request and reply in the log |
| CRUD on a local file | files/install\_areas.json: a district added, the list read, a district updated and one removed |
| Prefab UI tool | The shared-memory screen, with the same numbers as the log |
| One prompt uses all three | One run log with the online lookup, the file read and the screen |
| Permission | The auditor refused; a change that crosses another team’s plan sent to approval |
| Errors tell the model what to do | Every refusal carries next\_action, and the agent follows it on video |
| At least 3 contract tests without an LLM | 14 tests pass with no model and no network; output committed |
| Video and repo | A 4 to 6 minute video, and a repo with code, logs, test output and a README listing the tools |

The bar is a clean run from a fresh clone: start Neo4j, install, seed, start the server and console, run the prompt, all tests green.

## Settled choices

- The agent client is a web app, the agent console. There is no browser extension.
- The shared memory is kept in Neo4j Community, in Docker.
- One git repo, sudiptawipro/commitmentOS: the core and the customer-accounts pack are separate packages, and a test keeps the core from importing the pack.
- Recording is on a MacBook Pro with 16 GB of memory.
- All data is invented. Nothing in the repo, video or README should resemble an employer’s systems, names or figures.
