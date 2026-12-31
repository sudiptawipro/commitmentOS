"""What CommitmentOS offers, and who it could be for, as Add a customer shows it.

An entry whose id is also in topics.COMPANIES takes its topics from there, and can be set up when that
company is marked ready. Every other entry is an example we wrote: not a customer, and nothing to set up."""

from __future__ import annotations

from typing import Any

from commitmentos_controlplane.topics import COMPANIES

OFFERS: list[dict[str, str]] = [
    {"name": "Shared memory", "text": "Every agent sees what was promised, decided and learned, whichever team did it."},
    {"name": "Rules on the server", "text": "A step that would break a promise is stopped before it happens. A prompt can't talk its way past."},
    {"name": "Approval by a person", "text": "Bigger steps wait until the head of that team says yes."},
    {"name": "A record of it all", "text": "Who did what, and why. An auditor can read it and can't change it."},
]


def _topics(**rows: str) -> list[dict[str, str]]:
    return [{"name": name.replace("_", " "), "example": example} for name, example in rows.items()]


INDUSTRIES: list[dict[str, Any]] = [
    {
        "id": "equipment", "name": "Equipment sales", "line": "Sales, customer care, finance and installation serve the same buyer.",
        "who": ["Sales", "Customer care", "Finance", "Installation", "An auditor"],
        "without": "Sales promises free installation. Finance never hears of it and bills ₹15,000 for it.",
        "with": "The Finance agent finds the promise first and leaves the charge off.",
    },
    {
        "id": "supply", "name": "Supply chain", "line": "Buyers, warehouse and transport keep to one delivery date.",
        "who": ["Purchasing", "Warehouse", "Transport", "Supplier contacts"],
        "without": "Sales promises Friday. The warehouse moves the same stock to another order.",
        "with": "The warehouse agent sees Friday's promise before it moves the stock.",
    },
    {
        "id": "retail", "name": "Retail and online shops", "line": "Store, website and returns desk give the shopper one answer.",
        "who": ["Store staff", "Online orders", "Returns", "Payments"],
        "without": "The store agrees to a late return. The returns desk refuses it a week later.",
        "with": "The returns agent finds the store's promise and accepts the parcel.",
        "topics": _topics(Promises="The late return on order 512 is accepted", Open_issues="Returns is tracing a lost parcel",
                          Offers_agreed="Free delivery on the replacement", Shopper_notes="Prefers pickup from the store",
                          Stock_plans="Hold two pairs until Saturday"),
    },
    {
        "id": "agency", "name": "Agencies and client projects", "line": "What the client was told, what changed, and who agreed to it.",
        "who": ["Account manager", "Designers", "Project lead", "Finance"],
        "without": "The account manager agrees to one free revision. Finance bills for it.",
        "with": "The invoice leaves the revision out, with the reason beside it.",
        "topics": _topics(Client_promises="One free revision of the homepage", Scope_changes="Two extra pages, agreed on Monday",
                          Approvals="The client signed off the logo", Client_preferences="Send drafts as one link, not five",
                          Deadlines="First cut is due before the board meeting"),
    },
    {
        "id": "insurance", "name": "Insurance and lending", "line": "One claim or loan passes through many hands.",
        "who": ["Claims officers", "Underwriting", "Customer care", "Audit"],
        "without": "One officer waives a document. The next one asks for it again.",
        "with": "The next officer's agent sees the waiver, who gave it and why.",
        "topics": _topics(Promises="A callback by Thursday at noon", Claims_in_progress="A surveyor is booked for the water damage",
                          Waivers="Original bill not needed, copy accepted", Customer_facts="Reach the family through the daughter",
                          Payment_plans="Two instalments moved to March"),
    },
    {
        "id": "property", "name": "Property and facilities", "line": "Tenants, repairs and vendor visits stay in step.",
        "who": ["Property manager", "Maintenance", "Front desk", "Accounts"],
        "without": "The manager waives a late fee during a repair. Accounts charges it anyway.",
        "with": "The accounts agent sees the waiver and sends the right bill.",
        "topics": _topics(Tenant_promises="No late fee while the lift is out", Repairs_in_progress="A plumber is on the leak in 4B",
                          Decisions="Changed the lift vendor after two missed visits", Access_notes="Flat 2A needs a day's notice",
                          Planned_work="Water is off on Sunday morning"),
    },
    {
        "id": "construction", "name": "Construction and fit-out", "line": "Site, design and purchase follow the same latest decision.",
        "who": ["Site lead", "Architect", "Purchasing", "Subcontractors"],
        "without": "The client changes the tiles on site. Purchasing orders the old ones.",
        "with": "The purchasing agent sees the change before it places the order.",
        "topics": _topics(Client_decisions="Grey tiles in place of white", Site_issues="The electrician is on the wiring fault",
                          Handover_promises="The kitchen is ready by the 20th", Site_facts="No deliveries after 6 pm",
                          Work_order="Plaster dries for three days before paint"),
    },
    {
        "id": "travel", "name": "Travel and events", "line": "Bookings, venue and vendors all honour what the guest was told.",
        "who": ["Planner", "Bookings", "Venue team", "Vendors"],
        "without": "The planner promises a late checkout. Bookings gives the room away at noon.",
        "with": "The bookings agent sees the promise and holds the room.",
        "topics": _topics(Guest_promises="Late checkout for the bride's family", Being_arranged="The venue team is finding a second projector",
                          Vendor_agreements="The florist delivers at 7 am", Guest_needs="Two guests need step-free access",
                          Backup_plans="Move to the hall if it rains"),
    },
    {
        "id": "clinics", "name": "Clinics and hospitals", "line": "Front desk, billing and care teams keep one word to the patient.",
        "who": ["Front desk", "Care coordinators", "Billing", "Pharmacy desk"],
        "without": "The front desk says the follow-up visit is free. Billing charges for it.",
        "with": "The billing agent sees what the patient was told.",
        "topics": _topics(Patient_promises="The follow-up visit is free", Requests_in_progress="The desk is finding an earlier slot",
                          Billing_decisions="Room charge reduced, with the reason", Contact_preferences="Call after 5 pm, not before",
                          Visit_plans="The next visit is in two weeks"),
    },
]

GROUPS: list[dict[str, Any]] = [
    {
        "id": "product", "name": "Techies building a product", "line": "Product, design, engineering and support ship one thing together.",
        "who": ["Product", "Design", "Engineering", "Support"],
        "without": "Support promises a customer a fix this week. Engineering moves it to next month.",
        "with": "The engineering agent sees the promise before it changes the plan.",
        "topics": _topics(Promises="The export fix ships this week", Being_worked_on="Engineering is on the login bug",
                          Decisions="Keep the old API until June, and why", Learned="Large files fail on slow networks",
                          Plans="Beta opens to ten users first"),
    },
    {
        "id": "student-product", "name": "Students building a product", "line": "A project team that meets between classes and forgets less.",
        "who": ["Team members", "The team's coding agents", "A mentor who only reads"],
        "without": "Two people build the same login screen over the weekend.",
        "with": "The second one's agent sees that the screen is taken and picks the next task.",
        "topics": _topics(Taken_tasks="Someone is on the login screen", Decisions="A web app first, not a phone app",
                          Mentor_feedback="Show one user story, not five", Learned="The free database sleeps when idle",
                          Deadlines="The demo video is due on Friday"),
    },
    {
        "id": "student-research", "name": "Students doing research", "line": "A thesis or class study with shared reading and shared data.",
        "who": ["Students", "Their research agents", "A guide who only reads"],
        "without": "One student drops a data source as unreliable. Another builds a chart on it.",
        "with": "The second student's agent finds the note, and the reason, before using it.",
        "topics": _topics(Sources_read="Twelve papers read, four worth quoting", Findings="Survey answers differ by city",
                          Ruled_out="The 2019 data set has gaps", Guide_advice="Narrow the question to one age group",
                          Next_steps="Ten more interviews by month end"),
    },
    {
        "id": "startup-platform", "name": "Startups building a platform", "line": "A small team, many agents, and choices that change every week.",
        "who": ["Founders", "Engineering", "Growth", "Customer success"],
        "without": "A founder promises a partner early access. The launch plan leaves them out.",
        "with": "The launch agent sees the promise and adds the partner to the first group.",
        "topics": _topics(Partner_promises="Early access for the first partner", Being_built="Engineering is on the sign-in flow",
                          Decisions="One region until launch, to keep costs low", Customer_learnings="Admins ask for roles first",
                          Launch_plan="Open to the waiting list in three groups"),
    },
    {
        "id": "startup-service", "name": "Startups running a service", "line": "Founders, operations and partners serve their first customers.",
        "who": ["Founders", "Operations", "Field partners", "Finance"],
        "without": "A founder gives an early customer a lower price. The next bill has the full one.",
        "with": "The finance agent sees the price that was agreed, and until when.",
        "topics": _topics(Customer_promises="The starting price holds for six months", Being_handled="Operations is on the missed visit",
                          Decisions="Serve two cities before adding a third", Learned="Morning slots cancel the least",
                          Hiring_and_plans="A second field partner from March"),
    },
    {
        "id": "research", "name": "Research groups and labs", "line": "What was tried, what failed, and who has the test rig.",
        "who": ["Researchers", "Lab staff", "Data analysts", "Partner labs"],
        "without": "One team finds that a method fails. Another spends a month on it.",
        "with": "The second team's agent finds the result, and why, before it starts.",
    },
]


def catalogue() -> dict[str, Any]:
    """Everything the page shows. Whether an entry can be set up comes only from COMPANIES."""
    known = {c["id"]: c for c in COMPANIES}

    def filled(entry: dict[str, Any]) -> dict[str, Any]:
        company = known.get(entry["id"], {})
        return entry | {"ready": bool(company.get("ready")), "company": company.get("company", ""),
                        "admin": company.get("admin", ""), "also": company.get("also", ""),
                        "topics": company.get("topics") or entry["topics"]}

    return {"offers": OFFERS, "industries": [filled(e) for e in INDUSTRIES], "groups": [filled(e) for e in GROUPS]}
