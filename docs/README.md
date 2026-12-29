# Project documents

Every design document for CommitmentOS, copied here from the Claude pages and Docs where they were written on Dec 29, 2026. Open the `.html` files in a browser; they need no server. Every company, person and number in them is made up.

## Read these for the current build

These match what the code does now: four team agents plus a read-only auditor, an opening beat and nine beats.

| Document | What it is |
|---|---|
| [design/story-a-week-with-nimbus.html](design/story-a-week-with-nimbus.html) | The story the demo opens with: Ovenly, Nimbus Kitchens, a normal day per team, the opening beat and the nine beats from Monday to Friday, and "Beyond Ovenly" on where CommitmentOS goes next, including "From demo to platform" |
| [design/expected-state.html](design/expected-state.html) | The recording script: for the opening and each of the nine beats, what the person types, what every view shows after it, and one line to say. Ends with Lata in Claude Desktop |
| [design/console-mockup.html](design/console-mockup.html) | The mockup the console was built from: team chats, Shared memory (columns, approvals, map) and Under the hood (the parts, one message step by step, the 14 tools, the tests) |
| [screens/](screens/) | Screenshots of the built console at 1440x800, taken in headless Chrome |
| [../README.md](../README.md) | Setup, tools, the beats, the auditor in Claude Desktop, tests and the assignment checklist |

## Earlier versions, kept for the record

These were written before Dec 28, when the demo had seven teams (Sales, Support, Account, Billing, Collections, Installation and the auditor) and five beats. They still explain the problem and the design, but their team names, beat list and counts are out of date. The PRD and TDD will be updated to four teams after the Mac run.

| Document | What it is | What's out of date |
|---|---|---|
| [design/prd.md](design/prd.md) | Product requirements: the five gaps private memory leaves, who it's for, what's in and out of scope | Seven teams; no opening beat or auditor connector |
| [design/tdd.md](design/tdd.md) | Technical design: architecture, the graph model, the 14 tools, the checks each write goes through, the error envelope, the contract tests | Seven teams and their tokens. The architecture diagram was an embedded drawing and is a one-line placeholder here; the console's Under the hood > The parts shows the same picture |
| [design/feature-list.html](design/feature-list.html) | The features in build order, each with why, what's required and the definition of done | Built in that order, then reshaped to four teams by PRs 15 to 19 |
| [design/story-when-ai-agents-share-work-old.html](design/story-when-ai-agents-share-work-old.html) | The first story page, before Ovenly and Nimbus took their current shape | Replaced by the week with Nimbus Kitchens |
| [design/story-frozen.md](design/story-frozen.md) | The story as it was agreed on Dec 27, in plain text | Seven teams |

The PRD and TDD were exported from Claude Docs to Markdown; the date and author line came through as plain text. Links inside them that point to claude.ai pages open only for the owner; the copies here are the ones to read.
