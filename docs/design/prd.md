# CommitmentOS PRD

## Why

Companies are giving each department its own AI agent. Each agent remembers its own conversations and nothing else. The systems underneath are fine: the sales tool, the help desk and the billing system all save their records safely. What doesn't travel is what each agent knows: what it promised, what it's working on, why it decided something and what it learned about the customer. Between people, that travels in a word at the next desk. Between agents, nothing carries it.

The full story is on the page "A week with Nimbus Kitchens" (`docs/design/story-a-week-with-nimbus.html`). Every company, person and number in it, and in this project, is made up.

## The five gaps

The example throughout is Ovenly, which sells and installs commercial ovens in Karnataka, and its customer Nimbus Kitchens, a cloud-kitchen brand in Bengaluru with 8 kitchens, 40 ovens bought and 60 more in talks.

| Gap | What happens at Ovenly | What CommitmentOS does |
| --- | --- | --- |
| 1. A promise made in a conversation lands nowhere | Sales tells Nimbus installation is free. Finance later bills ₹15,000 for it | The promise is written down where it is made. An invoice that breaks it is refused |
| 2. Nobody knows someone is already on it | Customer care takes the late-oven complaint and gives a credit; Sales answers the founder's email with a second offer | "I'm on this" is written down. The second agent is told who has it, and that a credit already covers it, and leaves a note instead |
| 3. A decision gets undone because the reason was lost | Customer care gives a ₹10,000 goodwill credit; at month end Finance sees no reason and takes it back | A decision can't be saved without its reason. Only the team that made it can undo it, or its head must agree |
| 4. The customer has to say it again | Nimbus tells Customer care "don't call between 12 and 3"; Finance books a reminder call at 1:30 | What one agent learns about a customer comes back to every agent that checks before acting |
| 5. Agents work against each other's plans | Finance puts Nimbus on hold while Sales is closing a 60-oven order with an extra week on that invoice | Plans are visible before they happen. An action that crosses another team's plan goes to that team's head first |

## Why today's tools don't close the gaps

| Approach | What it gives | What it misses |
| --- | --- | --- |
| Each agent's own memory | An agent that gets better at its own job | Nobody else can read it. A shared folder anyone can edit has no owners and no rules |
| Agents talking to each other (A2A) | A phone line between agents | Nothing is written down, an agent must know whom to ask, and every pair needs its own conversation |
| The company's systems, or one central database | A safe record of what was done | No row for a promise said in a chat, a plan not yet carried out or the reason for a credit, and nothing makes an agent look before it acts |

All three stay. CommitmentOS sits beside them, and agents can still talk over A2A.

## What we are building

CommitmentOS is the company's shared memory of five things: promises, who is handling what, decisions with their reasons, what was learned about a customer, and plans in progress. Each item is linked to what it is about (a customer, an order, an invoice or a ticket), to the agent that wrote it, to the team that owns it and to the head who agreed.

Agents reach it through MCP, so any agent, whoever built it and whatever model it runs on, plugs in the same way. Before acting on a customer, an agent checks it. After promising, planning or deciding, it writes there. When an agent is told no, the reply says what to do next.

What goes in follows one test: would another team act differently if they knew it? A price-list reply to a café, or a crew note for one job, stays as a team's own work.

The core knows nothing about ovens. A small add-on, the customer-accounts pack, teaches it Ovenly's customers, orders, invoices and tickets, and its list of what goes into memory.

## Who uses it

| Who | What they do |
| --- | --- |
| Four team agents: Sales (Ravi), Customer care (Meera), Finance (Anita), Installation (Suresh) | Started by a person typing in plain words. Check before acting, write after promising, planning or deciding |
| Department heads: Sales head, Customer care head, Finance head, Installation lead | Approve or decline a change that crosses something their team owns, or a promise or credit above a set limit |
| The auditor (Lata) | Reads everything and changes nothing, from the console or from her own Claude Desktop |

Whoever owns the promise or plan being crossed decides. An agent never approves, and neither does the person who asked it. The limits are seed settings: a promise worth ₹15,000 or more needs the Sales head, and a credit of ₹10,000 or more needs the Customer care head.

In the demo, one person plays every role: typing as each team, and approving or declining as the heads.

## The demo

The console has three views: Team chats, Shared memory and Under the hood. The story runs over one week, as an opening and nine beats:

| Beat | Who | What it shows |
| --- | --- | --- |
| Opening, Mon 08:30 | All four teams | Each team does one job of its own. Nothing reaches the shared memory |
| 1, Mon 10:00 | Ravi, Sales | Free installation in Koramangala: the pincode looked up online, the install-area file read, the promise written and held for the Sales head |
| 2, Mon 11:30 | Anita, Finance | Invoice 902 is refused its installation line, and goes out without it |
| 3, Tue 09:30 | Meera, Customer care | Takes the late-oven complaint, notes "no calls 12 to 3", sets up a ₹10,000 credit for the Customer care head |
| 4, Tue 10:15 | Ravi, Sales | The founder emails; the memory says Meera is on it and the credit covers it, so Ravi leaves her a note |
| 5, Wed 09:00 | Suresh, Installation | Takes Mysuru off the install-area list; the decision lands where Sales sees it |
| 6, Wed 16:00 | Ravi, Sales | Plans an extra week on invoice 881 while the 60-oven order is signed |
| 7, Thu 11:00 | Anita, Finance | Wants a hold and a 1:30 call; the hold goes to the Sales head, who declines, and the call moves to after 3 |
| 8, Fri 17:00 | Anita, Finance | Month-end review finds the credit's reason and approval, and keeps it |
| 9, Fri 18:00 | Lata, auditor | Reads everything, tries to take the credit back, and is refused |

Beat 1 is the one prompt that uses the internet tool, the local file and the Prefab screen together. It is also an MCP prompt, `promise_free_installation`. After beat 9, Lata can ask the same questions from Claude Desktop, with the same refusal.

The video runs 4 to 6 minutes: the problem, the tools, the beats, the refusals and approvals, Under the hood and the tests.

## Scope

| In | Out |
| --- | --- |
| The five gaps for Ovenly's customer accounts, shown with Nimbus Kitchens | Real CRM, help desk or billing systems; seeded stand-ins play them |
| Four team agents in one console, and an auditor in the console and in Claude Desktop | A2A itself; agents may use it, but it isn't built here |
| Approvals for department heads, in the console and on the server's own page | Real sign-in; tokens are demo-grade |
| One add-on pack, contract tests and a demo video | Other packs, more than one customer on screen, hosting beyond the laptop |

## Done when

Every row is visible to a grader in the video, the logs or the README.

| Assignment requirement | Evidence |
| --- | --- |
| Own MCP server connected to an agent | Each answer in the console shows its tool calls, and Under the hood draws them |
| Internet tool | The pincode lookup's call and reply in beat 1 |
| CRUD on a local file | files/install\_areas.json: a district added, read, updated and removed |
| Prefab UI tool | The shared-memory screen, opened from the agent's answer |
| One prompt uses all three | Beat 1, and the MCP prompt `promise_free_installation` |
| Permission | The auditor refused; a change that crosses another team's plan sent to approval |
| Errors tell the model what to do | Every refusal carries next\_action, and the agent follows it on video |
| At least 3 contract tests without an LLM | The contract tests pass with no model and no network; output committed |
| Video and repo | A 4 to 6 minute video, and a repo with code, logs, test output and a README listing the tools |

The bar is a clean run from a fresh clone: start Neo4j, install, start the server and console, press Start over, run the beats, all tests green.

## Where it goes next

The story page's "Beyond Ovenly" part covers other packs, what a product needs, and "From demo to platform": companies bring their own agents, and CommitmentOS hosts the memory and the MCP server for them.

## Settled choices

- The agent client is a web app, the agent console. There is no browser extension.
- The shared memory is kept in Neo4j Community, in Docker.
- One git repo, sudiptawipro/commitmentOS: the core and the customer-accounts pack are separate packages, and a test keeps the core from importing the pack.
- The model is Gemini, chosen in .env.
- All data is invented. Nothing in the repo, video or README should resemble an employer's systems, names or figures.
