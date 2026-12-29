"""What goes into Ovenly's shared memory, as one list the server shows and the tests check.

The test for every line: would another team act differently if they knew it? The core reads
this as data (core.memory_policy) and serves it at /data/policy; it never imports the pack.
"""

from __future__ import annotations

from typing import Any

TEST = "Would another team act differently if they knew it?"

MEMORY_POLICY: dict[str, Any] = {
    "test": TEST,
    "layers": [
        {
            "name": "The server writes it, by fixed rule",
            "who": "Server",
            "why": "Reliable for events we know about, so the model can't forget them.",
            "rules": [
                {"when": "Installation takes a district off the install-area list", "tool": "install_area_remove",
                 "writes": "A decision: Ovenly no longer installs there, with the reason, about every customer"},
                {"when": "Installation puts that district back", "tool": "install_area_add",
                 "writes": "Closes that decision, with who and why"},
                {"when": "A team gives a credit and nobody is handling the issue yet", "tool": "commitment_record",
                 "writes": "That team is handling it, since whoever gives a credit owns the issue"},
                {"when": "A department head approves or declines", "tool": "approvals screen",
                 "writes": "The decision on the item, who decided and when, and a line back in the asking chat"},
            ],
        },
        {
            "name": "The agent writes it, by judgment",
            "who": "Agent",
            "why": "Flexible for what people say in conversation; its instructions carry this same list.",
            "rules": [
                {"when": "Someone promises a customer something", "writes": "A promise, with when it ends"},
                {"when": "Someone takes a problem on", "writes": "Who's handling what"},
                {"when": "Someone decides something another team could undo", "writes": "A decision, with its reason"},
                {"when": "A customer or colleague tells us how to work with them", "writes": "What we've learned, with who said it"},
                {"when": "Someone plans something that affects another team", "writes": "A plan, with when it happens"},
                {"when": "Someone needs to tell the team that owns an item", "writes": "A note on that item"},
            ],
        },
        {
            "name": "The server checks every write and action",
            "who": "Server",
            "why": "Catches what the model got wrong, and says what to do instead.",
            "rules": [
                {"when": "An invoice line breaks a promise in force", "code": "PROMISE_IN_FORCE"},
                {"when": "A second team offers something for an issue already made good, or a second handler steps in",
                 "code": "ALREADY_HANDLED"},
                {"when": "An action crosses another team's plan", "code": "CROSSES_PLAN"},
                {"when": "A change to another team's item", "code": "OWNER_APPROVAL_REQUIRED"},
                {"when": "A decision without a reason", "code": "REASON_REQUIRED"},
                {"when": "Free installation where Ovenly doesn't install", "code": "OUTSIDE_INSTALL_AREA"},
                {"when": "A team writes a kind it doesn't make, such as Finance making a promise", "code": "KIND_NOT_ALLOWED"},
                {"when": "The auditor tries to change anything", "code": "PERMISSION_DENIED_READ_ONLY"},
            ],
        },
    ],
    "own_work": [
        "A price-list reply to a café",
        "An answer to a bakery's cleaning question",
        "The note for marking another customer's invoice paid",
        "A crew note for one job",
        "A pincode lookup that promises nothing",
    ],
}
