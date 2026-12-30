"""What each kind of company's shared memory keeps, as Add a customer shows it.

Ovenly's five are the kinds the core saves today (commitmentos.model.KINDS) and the columns of its
portal's Shared memory; a test keeps the three in step. The other kinds of company are examples: picking
topics that change the memory needs kinds loaded from settings, which is future core work
(docs/design/control-plane.md, "Memory kinds")."""

from __future__ import annotations

from typing import Any

COMPANIES: list[dict[str, Any]] = [
    {
        "id": "equipment", "name": "B2B equipment seller", "company": "Ovenly", "ready": True,
        "topics": [
            {"kind": "promise", "name": "Promises", "example": "Installation is free on the 40-oven order"},
            {"kind": "handling", "name": "Being handled", "example": "Customer care is on the late-oven complaint"},
            {"kind": "decision", "name": "Decisions", "example": "A ₹10,000 credit, with the reason for it"},
            {"kind": "learned", "name": "Learned", "example": "Don't call Nimbus between 12 and 3"},
            {"kind": "plan", "name": "Plans", "example": "An extra week to pay invoice 881"},
        ],
        "also": "Agents can also leave a note on any of these for the team that owns it.",
    },
    {
        "id": "research", "name": "Research group", "company": "a research group", "ready": False,
        "topics": [
            {"name": "Experiments", "example": "The second heat trial runs next week"},
            {"name": "Findings", "example": "The new coating fails above 200 degrees"},
            {"name": "Open questions", "example": "Does humidity change the result?"},
            {"name": "Agreements", "example": "The lab shares its raw data every Friday"},
            {"name": "Risks", "example": "The only test rig is booked until March"},
        ],
    },
    {
        "id": "supply", "name": "Supply chain", "company": "a supply chain team", "ready": False,
        "topics": [
            {"name": "Delivery promises", "example": "300 units reach Pune by the 12th"},
            {"name": "Delays being handled", "example": "Transport is on the truck stuck at the border"},
            {"name": "Supplier decisions", "example": "Moved to a second supplier, because the first was late twice"},
            {"name": "Stock plans", "example": "Build up stock before the festival season"},
            {"name": "Waiting on", "example": "Packing can't start until the cartons arrive"},
        ],
    },
]
