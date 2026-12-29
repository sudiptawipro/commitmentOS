# CommitmentOS story, frozen (Dec 27, 10:17 PM IST)

Source of truth: story page "When AI agents share work", https://claude.ai/artifact/XYoh2gFH5YSt4fQm4TrY6r (version 1798389906-1c64). His words: "this looks perfect".

## What the PRD and TDD must now follow
- Seller: Ovenly (sells and installs commercial ovens). Customer: Nimbus Kitchens (cloud kitchen, ordering 40 ovens, ₹24 lakh; a ₹40 lakh follow-on order). All made up.
- Agents, one per department, each with its own private memory and tools: Sales, Support, Account team, Finance (billing agent), Collections, Marketing. Demo uses Sales, Support, Account, Billing, Collections.
- The five gaps private memory loses, and the rule CommitmentOS adds for each:
  1. A promise made in a conversation lands nowhere (free installation, then billed ₹15,000) -> every promise is written down.
  2. Nobody knows someone is already on it (Support and Account reply with different offers) -> everyone can see who is handling what.
  3. A decision gets undone because the reason was lost (₹10,000 goodwill credit reversed by billing) -> every decision keeps its reason and approver.
  4. The customer has to say it again ("don't call between 12 and 3, lunch rush"; Collections calls at 1:10 PM) -> what one agent learns, every agent can use.
  5. Agents work against each other's plans (Sales plans an extra week on invoice 881 during a ₹40 lakh deal; Collections puts the account on hold) -> plans show up before they happen; cross-team changes go to the owner first.
- Why existing things don't close it: each agent's memory is private; A2A is a phone line, not a record; company systems/one central database are the single source of truth for what happened, not for what was promised, planned and why, and nothing makes an agent look first.
- CommitmentOS = "the company's shared memory" (his term). Keep "notebook" only for an agent's private memory. MCP = one plug every agent uses. Kept in a graph database (Neo4j): every promise, plan, reason and lesson linked to customer, order, agent that made it, owner; agent asks "what is linked to this?" before acting.
- Who starts agents: Sales agent asked by a sales rep; Support starts on a new ticket; Account on a big-customer email (only leaves notes); Billing on the Monday invoice run or a finance clerk; Collections when an invoice goes overdue.
- Who approves: whoever owns the promise or plan being crossed. Promise above a set limit -> its department head (Sales head approves ₹15,000 free installation; Support head approves ₹10,000 credit). Undoing another team's decision -> that team's head. Collections hold crossing a Sales plan -> Sales head. Agents never approve; approval only in the Approvals screen, used by people.
- Demo: he plays every person. Agent console panes per agent with own identity; he types as the sales rep (the one prompt using all tools can be here); billing runs as the Monday invoice run; then he approves/declines as Sales head in the Approvals screen. Screens: agent console, shared memory per customer (promises, being handled, decisions, learned, plans, history), approvals, history.
- Core vs add-on: CommitmentOS core knows promises, who's handling what, reasons, lessons, plans, owners, approvals. The demo add-on is "customer accounts" (customers, orders, invoices, credits, contact preferences). FreshSync / Haryali Fresh is dropped as the main example; grocer, HR-IT and hotel appear only as "same five gaps elsewhere".
- Open, to settle in the TDD: the weather tool no longer fits; needs another internet tool (ideas: pincode lookup for the installation address, exchange-rate lookup). Assignment needs still hold: internet tool, CRUD on a local file, Prefab UI tool, one prompt using all three, errors that say what to do next, 3+ contract tests without an LLM (one on permission or error).

## His writing rules for the PRD and TDD (Dec 27, 10:17 PM, his words)
"don't be overly verbose about it. Make it simple, succinct, and information which is not repeating in different forms and ways... make it to the point, but explain in simple way as well. But don't repeat the same thing in both the documents."
Earlier rules still hold: no dates in PRD/TDD; features list for progress, no day plan; no "why not a supervisor agent" section; nothing pushed to the repo.
