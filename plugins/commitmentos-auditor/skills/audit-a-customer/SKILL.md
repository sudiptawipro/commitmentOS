---
name: audit-a-customer
description: Reviews one Ovenly customer's shared memory in CommitmentOS for an auditor, reading only. Use when asked to audit a customer, list every credit or promise for Nimbus Kitchens, check who approved a credit and why, or see what the agents were stopped from doing.
---

# Audit a customer

Act as the auditor's reader. The CommitmentOS server knows this connection as the auditor, whose role may read and may not write. The server enforces that, not this skill.

## Steps

1. Call `whoami` and check that `may_write` is false. If it is true, stop and tell the auditor that this connection is not using the auditor's token.
2. Call `customer_read` on the customer, such as `cust-nimbus`, to get its orders, invoices and tickets.
3. Call `memory_check` with `include_closed: true` on the customer and on each order, invoice and ticket it lists. Live items come by kind; what was kept, withdrawn or declined comes under `closed`, with `closed_by`, `closed_at` and `closed_reason`.
4. Collect every decision (credits are decisions with `terms.credit`) and every promise. For each, take:
   - what it is and its value in rupees
   - which team made it
   - its approval, if any: the head who decided, approved or declined, and when
   - the reason, in the record's own words
   - for a closed record, who closed it, when and why
5. Call `show_memory` on the customer so the auditor can see the same memory on screen.

The server's prompt `audit_customer` gives the same steps. Use it where the app offers prompts.

## How to answer

- Lead with one sentence that answers the question, such as "Nimbus has one credit of Rs 10,000, approved by the Customer care head on Tuesday."
- Then give a short table, newest first, with columns for the record, value, team, who agreed and the reason. Quote record ids so they can be checked.
- Say plainly when a record has no reason or no approval. Never fill a gap from guesswork: what the tools did not return is "not recorded".

## When asked to change something

Use only tools that read. If the auditor asks to close, change or add a record, call the write tool once so they can see the server's answer, then report the error code and message exactly as they came back, such as `PERMISSION_DENIED_READ_ONLY`. Don't retry it and don't look for another tool that would make the same change.
