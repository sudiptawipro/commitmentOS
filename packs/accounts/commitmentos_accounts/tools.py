"""The customer-accounts pack's tools.

customer_read      orders, invoices, tickets and contact details
invoice_send       sends an invoice; refuses a line that breaks a live promise
account_hold       puts an account on hold; refuses one that crosses another team's plan
pincode_lookup     the district online, then whether Ovenly installs there
web_search         the top few web results with their links, cleaned and marked untrusted
install_area_add / install_area_read / install_area_remove   the local file

invoice_send and account_hold need the billing right, which only the Finance agent has. They run the core check on the server, so an agent
can't skip it. Every free-installation promise is checked against the
install-area list by a guard on commitment_record.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from commitmentos.commitments import check, create_commitment, owner_of, public, write_event
from commitmentos.contracts import COMMITMENT, output
from commitmentos.errors import Refusal
from commitmentos.model import now
from commitmentos.org import Caller
from commitmentos.rules import customers_of, get_or_404, require_writer, team_words
from commitmentos.server import CommitmentServer, current_caller
from commitmentos.store.base import GraphTx, Node

from commitmentos_accounts.install_areas import InstallAreas
from commitmentos_accounts.pincode import PincodeClient
from commitmentos_accounts.web_search import WebSearchClient, not_from_the_web

INSTALL_RIGHT = "install_areas"
BILLING_RIGHT = "billing"


def _agent_name(tx: GraphTx, agent_id: str | None) -> str:
    node = tx.get(agent_id) if agent_id else None
    return node.get("name", agent_id) if node else (agent_id or "another agent")


# What a waived charge is worth when no invoice line names it yet.
STANDARD_CHARGES = {"installation": 15000}

_FREE = r"(?:free|complimentary|waiv\w*|gratis|no[- ]charge|no[- ]cost)"
_FREE_INSTALL = re.compile(
    rf"\b{_FREE}\W+(?:\w+\W+){{0,3}}install|"
    rf"\binstall\w*\W+(?:\w+\W+){{0,5}}(?:{_FREE}|without charge|on us|on the house)\b", re.I)


# More time to pay, whether it was written as a plan or as a promise.
_MORE_TIME = re.compile(
    r"\b(?:extra|more|additional|another|longer)\W+(?:\w+\W+){0,2}(?:time|days?|weeks?|months?)\b|"
    r"\b(?:exten[ds]\w*|postpone\w*|defer\w*|grace)\b", re.I)


def _gives_time_to_pay(item: dict[str, Any]) -> bool:
    """True for a promise of more time to pay: a hold would break it as surely as it cuts across a plan."""
    terms = item.get("terms") or {}
    about_payment = "invoice" in terms or any(str(i).startswith("inv-") for i in item.get("about") or []) or re.search(
        r"\b(?:invoice|pay|payment|due)\b", item["what"], re.I)
    more = _MORE_TIME.search(item["what"]) or any(re.search(r"exten|extra|grace", str(k)) for k in terms)
    return bool(about_payment and more)


class InvoiceLine(BaseModel):
    """One line of an invoice, as customer_read shows it."""

    model_config = ConfigDict(extra="forbid")

    item: Annotated[str, Field(description="The line's item, such as ovens")]
    amount: Annotated[int, Field(description="Its amount in rupees, exactly as on the invoice", ge=0)]
    what: Annotated[str | None, Field(description="What the line says")] = None


INVOICE = {
    "type": "object",
    "properties": {
        "id": {"type": "string"}, "number": {"type": "string"}, "status": {"type": "string"},
        "lines": {"type": "array", "items": {"type": "object"}}, "total": {"type": "integer"},
        "sent_lines": {"type": ["array", "null"]}, "sent_total": {"type": ["integer", "null"]},
    },
    "required": ["id", "status", "lines", "total"],
}
AREA = {
    "type": "object",
    "properties": {"district": {"type": "string"}, "state": {"type": "string"},
                   "aliases": {"type": "array", "items": {"type": "string"}}, "note": {"type": "string"}},
    "required": ["district", "state", "aliases", "note"],
}

WEB_RESULT = {
    "type": "object",
    "properties": {"title": {"type": "string"}, "site": {"type": "string"}, "url": {"type": "string"},
                   "snippet": {"type": "string"}},
    "required": ["title", "site", "url", "snippet"],
}


class AccountsPack:
    """Wires the pack into a CommitmentServer."""

    def __init__(
        self,
        areas: InstallAreas | None = None,
        pincode: PincodeClient | None = None,
        today: Callable[[], date] = date.today,
        web: WebSearchClient | None = None,
    ) -> None:
        self.areas = areas or InstallAreas()
        self.pincode = pincode or PincodeClient()
        self.web = web or WebSearchClient()
        self.today = today

    # -- guard on commitment_record ------------------------------------------

    def affects(self, item: dict[str, Any]) -> set[str] | None:
        """Which teams an item matters to, for "Before you act" on the screens."""
        kind, terms = item.get("kind"), item.get("terms") or {}
        about = " ".join(item.get("about") or [])
        if kind == "promise" and terms.get("waives"):
            return {"finance", "installation"}
        if kind == "plan" and "inv-" in about:
            return {"finance"}
        if kind == "handling":
            return {"sales", "support", "finance"}
        if kind == "learned":
            return {"sales", "support", "finance", "installation"}
        if kind == "decision" and terms.get("credit"):
            return {"finance", "sales"}
        return None

    def waived_value(self, tx: GraphTx, draft: dict[str, Any]) -> int | None:
        """A promise that waives a charge is worth that charge, read from the invoices it touches.

        Free installation on ord-nimbus-40 is worth the installation line on its invoice (₹15,000),
        whatever value the agent sent."""
        waived = (draft.get("terms") or {}).get("waives")
        if draft.get("kind") != "promise" or not waived:
            return None
        invoices: list[Node] = []
        for subject_id in draft.get("about") or []:
            node = tx.get(subject_id)
            if node is None:
                continue
            if node["label"] == "Invoice":
                invoices.append(node)
            elif node["label"] == "Order":
                invoices += [n for n in tx.into(subject_id, "FOR") if n["label"] == "Invoice"]
            elif node["label"] == "Customer":
                for order in tx.into(subject_id, "FOR"):
                    invoices += [n for n in tx.into(order["id"], "FOR") if n["label"] == "Invoice"]
        amounts = [int(line.get("amount", 0)) for inv in invoices for line in inv.get("lines") or []
                   if line.get("item") == waived]
        if amounts:
            return max(amounts)
        return STANDARD_CHARGES.get(waived)

    def free_installation_guard(self, tx: GraphTx, caller: Caller, draft: dict[str, Any]) -> None:
        terms = draft.get("terms") or {}
        if draft.get("kind") != "promise":
            return
        terms.pop("proof", None)  # only the server writes it, below
        self._check_waives(draft, terms)
        if terms.get("waives") != "installation":
            return
        pin = str(terms.get("pincode") or "").strip()
        if not pin:
            raise Refusal(
                "VALIDATION_ERROR",
                "A free-installation promise needs the kitchen's pincode in terms.pincode.",
                tool="pincode_lookup",
                arguments={"pincode": "<the kitchen's pincode>"},
                instruction="Look up the kitchen's pincode first, then record the promise with terms.pincode set.",
                details={"field": "terms.pincode"},
            )
        found = self.pincode.lookup(pin)
        if self.areas.find(found.district) is None:
            paid_terms = {k: v for k, v in terms.items() if k != "waives"}
            raise Refusal(
                "OUTSIDE_INSTALL_AREA",
                f"Ovenly doesn't install in {found.district} (pincode {pin}), so installation can't be promised free.",
                instruction="Don't promise free installation. Offer paid installation instead, and record that promise.",
                tool="commitment_record",
                arguments={
                    "kind": "promise",
                    "what": f"Paid installation offered for the kitchen at pincode {pin}",
                    "about": draft.get("about") or [],
                    "terms": {**paid_terms, "installation": "paid"},
                    "ends_when": draft.get("ends_when") or "The customer accepts or declines",
                },
                details={"pincode": pin, "district": found.district, "state": found.state},
            )
        # Saved with the promise: the draft's terms are the ones the core writes down.
        terms["proof"] = found.proof()

    def handling_guard(self, tx: GraphTx, caller: Caller, draft: dict[str, Any]) -> None:
        """Handling is about one order, invoice or ticket. Written on the whole customer, it would
        stop every other team from taking anything on, and hide who has which problem."""
        about = list(draft.get("about") or [])
        customers = [i for i in about if (tx.get(i) or {}).get("label") == "Customer"]
        if draft.get("kind") != "handling" or not customers:
            return
        records: list[Node] = []
        for customer_id in customers:
            for order in tx.into(customer_id, "FOR"):
                records += [order, *tx.into(order["id"], "FOR")]
        records = [r for r in records if r["label"] in ("Order", "Invoice", "Ticket")]
        if not records:
            return  # nothing narrower to name yet
        rest = [i for i in about if i not in customers]
        listed = "; ".join(f"{r['id']}: {r.get('what')}" for r in sorted(records, key=lambda r: r["label"] != "Ticket"))
        raise Refusal(
            "VALIDATION_ERROR",
            f"Say which order, invoice or ticket you are handling, not the whole customer. There is {listed}.",
            instruction="If you are taking on a problem, record it again about the one record it concerns: a "
                        "complaint goes on its ticket. If you are only looking something up, or making a promise or a "
                        "plan, no handling item is needed.",
            # With a record already named, the call can be made again as it stands; otherwise the agent must choose.
            tool="commitment_record" if rest else None,
            arguments={"kind": "handling", "what": draft["what"], "about": rest} if rest else None,
            details={"field": "about", "records": [r["id"] for r in records]},
        )

    def _check_waives(self, draft: dict[str, Any], terms: dict[str, Any]) -> None:
        """A promise to waive a charge must say so in terms.waives, spelled as on the invoice.
        Otherwise no rule sees it: no install-area check, no approval, and Finance bills the charge."""
        waived = terms.get("waives")
        if waived is not None and waived != "installation":
            if str(waived).strip().lower() != "installation":
                raise Refusal(
                    "VALIDATION_ERROR",
                    f"terms.waives can't be {waived!r}: installation is the only charge that can be waived.",
                    instruction="Set terms.waives to 'installation', or leave it out if no charge is waived, "
                                "then call the tool again.",
                    details={"field": "terms.waives"},
                )
            fixed = True
        else:
            fixed = False
        full = {**terms, "waives": "installation", "pincode": terms.get("pincode") or "<the kitchen's pincode>"}
        if draft.get("commitment_id"):  # a change to a promise already written down
            tool = "commitment_update"
            arguments = {"commitment_id": draft["commitment_id"], "expected_version": draft["expected_version"],
                         "changes": {"what": draft["what"], "terms": full}}
        else:
            tool = "commitment_record"
            arguments = {k: v for k, v in draft.items() if v is not None} | {"terms": full}
        if fixed or (waived is None and _FREE_INSTALL.search(str(draft.get("what") or ""))):
            raise Refusal(
                "VALIDATION_ERROR",
                "A free-installation promise needs terms.waives set to 'installation' and the kitchen's pincode, "
                "so the install area and the approval can be checked.",
                instruction=f"Add both to terms and call {tool} again. If the customer pays for "
                            "installation, say 'paid installation' in what instead.",
                tool=tool,
                arguments=arguments,
                details={"field": "terms.waives"},
            )

    # -- records -------------------------------------------------------------

    def _days_overdue(self, invoice: Node) -> int:
        if invoice.get("paid") or invoice.get("status") != "sent" or not invoice.get("due"):
            return 0
        return max(0, (self.today() - date.fromisoformat(invoice["due"])).days)

    def _invoice_view(self, inv: Node) -> dict[str, Any]:
        lines = inv.get("lines") or []
        return {
            "id": inv["id"],
            "number": inv.get("number"),
            "what": inv.get("what"),
            "status": inv.get("status"),
            "lines": lines,
            "total": sum(int(line.get("amount", 0)) for line in lines),
            "due": inv.get("due"),
            "paid": inv.get("paid", False),
            "days_overdue": self._days_overdue(inv),
            "sent_lines": inv.get("sent_lines"),
            "sent_total": inv.get("sent_total"),
        }

    def customer_read(self, tx: GraphTx, customer_id: str) -> dict[str, Any]:
        cust = get_or_404(tx, customer_id, "customer")
        if cust["label"] != "Customer":
            raise Refusal("VALIDATION_ERROR", f"{customer_id} is a {cust['label'].lower()}, not a customer; customer ids start with cust-.")
        orders, invoices, tickets = [], [], []
        for order in tx.into(customer_id, "FOR"):
            if order["label"] != "Order":
                continue
            orders.append({k: order.get(k) for k in ("id", "what", "value", "status")})
            for item in tx.into(order["id"], "FOR"):
                if item["label"] == "Invoice":
                    invoices.append(self._invoice_view(item) | {"order": order["id"]})
                elif item["label"] == "Ticket":
                    tickets.append({k: item.get(k) for k in ("id", "what", "status", "opened")} | {"order": order["id"]})
        return {
            "ok": True,
            "customer": {k: cust.get(k) for k in ("id", "name", "about", "city", "contact", "on_hold", "hold_reason")},
            "orders": orders,
            "invoices": sorted(invoices, key=lambda i: i["id"]),
            "tickets": sorted(tickets, key=lambda t: t["id"]),
            "reminder": "These are the company's records. Promises, plans and lessons are in memory_check, not here.",
        }

    # -- actions -------------------------------------------------------------

    def invoice_send(
        self, tx: GraphTx, caller: Caller, invoice_id: str, lines: list[dict[str, Any]] | None
    ) -> dict[str, Any]:
        self._may_bill(caller, "send an invoice")
        inv = get_or_404(tx, invoice_id, "invoice")
        if inv["label"] != "Invoice":
            raise Refusal("VALIDATION_ERROR", f"{invoice_id} is not an invoice.")
        tx.lock(invoice_id)
        if inv.get("status") == "sent":
            return {"ok": True, "invoice": self._invoice_view(inv), "already_sent": True,
                    "note": "This invoice was sent earlier. Nothing to send or write down; tell the person."}
        own = {line.get("item"): line for line in inv.get("lines") or []}
        to_send = self._lines_to_send(inv, own, lines)
        known = set(own)
        # The check: does any line break a live promise?
        waived_items: set[str] = set()
        for item in check(tx, invoice_id):
            waived = (item.get("terms") or {}).get("waives")
            if item["kind"] != "promise" or not waived:
                continue
            waived_items.add(waived)
            broken = [line for line in to_send if line.get("item") == waived and int(line.get("amount", 0)) > 0]
            if not broken:
                continue
            keep = [line for line in to_send if line not in broken]
            agreed = (f", agreed by the {(tx.get(item['agreed_by']) or {}).get('name', item['agreed_by'])}"
                      if item.get("agreed_by") else " (waiting on a head)" if item["status"] == "pending" else "")
            raise Refusal(
                "PROMISE_IN_FORCE",
                f"The {_agent_name(tx, item['made_by'])} promised: {item['what']}{agreed}. "
                f"Charging ₹{sum(int(b['amount']) for b in broken):,} for {waived} would break it.",
                instruction=f"Don't bill {waived}. Send the invoice again without that line.",
                tool="invoice_send",
                arguments={"invoice_id": invoice_id, "lines": keep},
                details={"promise_id": item["id"], "owner": item["owner"], "made_by": item["made_by"],
                         "status": item["status"]},
            )
        unexplained = sorted(known - {line["item"] for line in to_send} - waived_items)
        if unexplained:
            raise Refusal(
                "VALIDATION_ERROR",
                f"Invoice {inv.get('number')} also bills {', '.join(unexplained)}, and no promise waives it.",
                instruction="Send the invoice with every line that no promise waives. Leave lines out to send it as it is.",
                tool="invoice_send",
                arguments={"invoice_id": invoice_id, "lines": [own[i] for i in own if i not in waived_items]},
                details={"field": "lines", "left_out": unexplained},
            )
        if not to_send:
            raise Refusal(
                "VALIDATION_ERROR",
                f"Every line of invoice {inv.get('number')} is waived, so there is nothing to bill.",
                instruction="Don't send it. Tell the person the promises cover the whole invoice.",
                details={"field": "lines"},
            )
        total = sum(int(line.get("amount", 0)) for line in to_send)
        updated = tx.update(
            invoice_id,
            {"status": "sent", "sent_lines": to_send, "sent_total": total, "sent_at": now(), "sent_by": caller.agent_id},
        )
        orders = [o["id"] for o in tx.out(invoice_id, "FOR")]
        dropped = sorted(known - {line.get("item") for line in to_send})
        write_event(
            tx, actor=caller.agent_id, action="invoice_send", target=invoice_id,
            summary=f"Sent invoice {inv.get('number')} for ₹{total:,}" + (f" without {', '.join(dropped)}" if dropped else ""),
            subjects=[invoice_id, *orders], details={"lines": to_send},
        )
        return {"ok": True, "invoice": self._invoice_view(updated), "left_out": dropped}

    @staticmethod
    def _lines_to_send(inv: Node, own: dict[Any, dict[str, Any]], lines: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        """The lines asked for, as the invoice has them. A line can be left out, never changed."""
        if lines is None:
            return list(own.values())
        seen: set[str] = set()
        for line in lines:
            item = line["item"]
            if item not in own:
                problem = f"Line {item!r} is not on invoice {inv.get('number')}; lines are {', '.join(sorted(own))}."
            elif item in seen:
                problem = f"Line {item!r} is there twice."
            elif line["amount"] != own[item].get("amount"):
                problem = (f"Invoice {inv.get('number')} bills ₹{own[item].get('amount', 0):,} for {item}, "
                           f"not ₹{line['amount']:,}.")
            else:
                seen.add(item)
                continue
            raise Refusal(
                "VALIDATION_ERROR", problem,
                instruction="Send the invoice's own lines with their own amounts. A line can be left out only if a "
                            "promise waives it.",
                tool="invoice_send",
                arguments={"invoice_id": inv["id"], "lines": list(own.values())},
                details={"field": "lines"},
            )
        return [own[line["item"]] for line in lines]

    def account_hold(
        self, tx: GraphTx, caller: Caller, customer_id: str, reason: str, invoice_id: str | None
    ) -> dict[str, Any]:
        self._may_bill(caller, "put an account on hold")
        cust = get_or_404(tx, customer_id, "customer")
        if cust["label"] != "Customer":
            raise Refusal("VALIDATION_ERROR", f"{customer_id} is not a customer.")
        if not (reason or "").strip():
            raise Refusal("VALIDATION_ERROR", "Say why the account goes on hold in reason.", details={"field": "reason"})
        tx.lock(customer_id)
        if cust.get("on_hold"):
            return {"ok": True, "customer": customer_id, "on_hold": True, "already_on_hold": True}
        if invoice_id is not None:
            inv = get_or_404(tx, invoice_id, "invoice")
            if inv["label"] != "Invoice" or customer_id not in customers_of(tx, [invoice_id]):
                raise Refusal("VALIDATION_ERROR", f"{invoice_id} is not an invoice of {cust.get('name', customer_id)}.",
                              instruction="Name one of the customer's own invoices from customer_read, or leave invoice_id out.",
                              tool="customer_read", arguments={"customer_id": customer_id},
                              details={"field": "invoice_id"})
        # A hold stops the whole account, so every plan for the customer counts, not only the invoice's.
        crossed = self._crossed_plans(tx, customer_id, caller.team, invoice_id)
        if crossed:
            item = crossed[0]
            others = [p["what"] for p in crossed[1:] if p["owner"] == item["owner"]]
            raise Refusal(
                "CROSSES_PLAN",
                f"{team_words(tx, item['owner'])} {'promised' if item['kind'] == 'promise' else 'plans'}: {item['what']}. "
                + "A hold now would cut across it." + (f" It also has: {'; '.join(others)}." if others else ""),
                instruction=f"Don't hold the account. Ask the {team_words(tx, item['owner'])} head with approval_request.",
                tool="approval_request",
                arguments={
                    "target_id": item["id"],
                    "action": "account_hold",
                    "reason": reason,
                    "params": {"customer_id": customer_id, "invoice_id": invoice_id},
                },
                details={"plan_id": item["id"], "owner": item["owner"], "made_by": item["made_by"]},
            )
        return self.apply_hold(tx, caller.agent_id, customer_id, reason, invoice_id)

    def _crossed_plans(self, tx: GraphTx, customer_id: str, team: str | None,
                       invoice_id: str | None = None) -> list[dict[str, Any]]:
        """Other teams' live plans for this customer, and their promises of more time to pay, unless
        that team's head has agreed to a hold. The one about the invoice comes first, then ones
        about paying, so the head is asked about the plan the hold really cuts across."""
        items = [item for item in check(tx, customer_id)
                 if item["owner"] != team
                 and (item["kind"] == "plan" or (item["kind"] == "promise" and _gives_time_to_pay(item)))]
        agreed = {item["owner"] for item in items if self._hold_approvals(tx, item["id"])}
        return sorted((item for item in items if item["owner"] not in agreed),
                      key=lambda i: (not _gives_time_to_pay(i), invoice_id not in (i.get("about") or [])))

    @staticmethod
    def _hold_approvals(tx: GraphTx, target_id: str) -> list[Node]:
        """Approved holds not carried out yet. An approval covers one hold, not every later one."""
        return [a for a in tx.into(target_id, "TARGETS")
                if a["action"] == "account_hold" and a["status"] == "approved" and not a.get("used_at")]

    def apply_hold(self, tx: GraphTx, actor: str, customer_id: str, reason: str, invoice_id: str | None) -> dict[str, Any]:
        tx.update(customer_id, {"on_hold": True, "hold_reason": reason})
        for item in check(tx, customer_id):
            for approval in self._hold_approvals(tx, item["id"]):
                tx.update(approval["id"], {"used_at": now()})
        write_event(
            tx, actor=actor, action="account_hold", target=customer_id,
            summary=f"Put the account on hold: {reason}",
            subjects=[customer_id] + ([invoice_id] if invoice_id else []),
        )
        return {"ok": True, "customer": customer_id, "on_hold": True}

    # -- install areas and pincode --------------------------------------------

    def _may_bill(self, caller: Caller, action: str) -> None:
        """Invoices and holds belong to the agent with the billing right, whatever tools a client offers."""
        require_writer(caller)
        if not caller.may(BILLING_RIGHT):
            raise Refusal(
                "PERMISSION_DENIED_READ_ONLY",
                f"Only the Finance agent can {action}. {caller.name} may not.",
                details={"agent": caller.agent_id, "needs": BILLING_RIGHT},
            )

    def _may_change_areas(self, caller: Caller) -> None:
        require_writer(caller)
        if not caller.may(INSTALL_RIGHT):
            raise Refusal(
                "PERMISSION_DENIED_READ_ONLY",
                f"Only the installation agent can change the install-area list; {caller.name} can only read it.",
                details={"agent": caller.agent_id, "file": str(self.areas.path)},
            )

    def _area_decision(self, tx: GraphTx, caller: Caller, district: str, reason: str) -> Node:
        """A district off the list is news for every team that promises installs, so the server
        writes it to the shared memory as Installation's decision, about every customer."""
        customers = [c["id"] for c in tx.find("Customer")]
        node = create_commitment(
            tx, kind="decision", what=f"Ovenly no longer installs in {district}", made_by=caller.agent_id,
            owner=caller.team, about=customers, status="in_force", request_id=None,
            fields={"reason": reason, "terms": {"district": district, "install_area": "removed"}},
        )
        write_event(tx, actor=caller.agent_id, action="record_decision", target=node["id"], summary=node["what"],
                    subjects=customers)
        return node

    def _close_area_decisions(self, tx: GraphTx, caller: Caller, district: str) -> list[str]:
        closed = []
        for node in tx.find("Commitment"):
            terms = node.get("terms") or {}
            if (node.get("kind") == "decision" and terms.get("install_area") == "removed"
                    and str(terms.get("district", "")).lower() == district.lower() and node.get("status") == "in_force"):
                tx.update(node["id"], {"status": "closed", "version": node["version"] + 1, "updated_at": now(),
                                       "closed_reason": f"{district} is back on the install-area list",
                                       "closed_by": caller.agent_id, "closed_at": now()})
                closed.append(node["id"])
        return closed

    def _file_event(self, tx: GraphTx, caller: Caller, action: str, summary: str) -> None:
        write_event(tx, actor=caller.agent_id, action=action, target=None, summary=summary,
                    details={"file": str(self.areas.path)})

    # -- registration ----------------------------------------------------------

    def _hold_applier(self, tx: GraphTx, approval: Node, target: Node, approver: Any) -> str:
        params = approval.get("params") or {}
        customer_id = params.get("customer_id")
        if not customer_id or tx.get(customer_id) is None:
            return f"{approver.name} approved the hold, but no customer was named, so nothing was held"
        asker = tx.get(approval.get("requested_by") or "") or {}
        waiting = [p for p in self._crossed_plans(tx, customer_id, asker.get("team"))
                   if p["owner"] != owner_of(tx, target["id"])]
        if waiting:
            teams = ", ".join(sorted({team_words(tx, p["owner"]) for p in waiting}))
            return f"{approver.name} approved the hold, but it also crosses a plan of {teams}, whose head must agree too"
        tx.update(approval["id"], {"used_at": now()})
        self.apply_hold(tx, approval.get("requested_by") or "unknown", customer_id,
                        f"{approval.get('reason')} (approved by {approver.name})", params.get("invoice_id"))
        return f"{approver.name} approved: account {customer_id} put on hold"

    def register(self, core: CommitmentServer) -> None:
        core.service.add_guard(self.free_installation_guard)
        core.service.add_guard(self.handling_guard)
        core.service.add_guard(not_from_the_web)
        core.service.add_valuer(self.waived_value)
        core.approvals.add_action("account_hold", self._hold_applier)
        store = core.store
        pack = self

        def reset_demo(examples: bool = False) -> None:
            from commitmentos_accounts.seed import reset

            reset(store, today=pack.today(), areas=pack.areas, examples=examples)

        core.on_reset(reset_demo)
        core.affects = self.affects
        from commitmentos_accounts.policy import MEMORY_POLICY

        core.memory_policy = MEMORY_POLICY
        from commitmentos_accounts.answer import register_answer

        register_answer(core, self)

        @core.mcp.prompt(
            name="promise_free_installation",
            description="Promise a customer free installation, but only where Ovenly installs: looks the pincode "
                        "up online, checks the install-area file, writes the promise, then shows the shared memory.",
        )
        def promise_free_installation(
            customer_id: Annotated[str, Field(description="The customer, such as cust-nimbus")],
            order_id: Annotated[str, Field(description="The order the ovens are on, such as ord-nimbus-40")],
            pincode: Annotated[str, Field(description="The kitchen's 6-digit pincode, such as 560034")],
        ) -> str:
            return (
                f"A customer wants free installation for the kitchen at pincode {pincode}, on order {order_id}.\n"
                f"1. Call memory_check on {order_id} and respect anything in force.\n"
                f"2. Call pincode_lookup with pincode {pincode} to get the district from India Post.\n"
                "3. Call install_area_read and check the district is on Ovenly's install-area list.\n"
                "4. If it is, call commitment_record with kind promise, what 'Free installation on the order', "
                f"about ['{order_id}'], terms {{'waives': 'installation', 'pincode': '{pincode}'}} and an ends_when. "
                "If it isn't, don't promise it free; offer paid installation and record that instead.\n"
                f"5. Call show_memory on {customer_id} so the person sees what the shared memory now holds.\n"
                "Then tell the person in one or two plain sentences what you did, and whether it waits on a head."
            )

        @core.mcp.prompt(
            name="audit_customer",
            description="Read-only audit of one customer: every promise, credit and other decision, who agreed "
                        "and why, and what the server stopped. Uses only tools that read.",
        )
        def audit_customer(
            customer_id: Annotated[str, Field(description="The customer, such as cust-nimbus")],
            question: Annotated[str | None, Field(description="What the auditor wants to know, such as "
                                                  "'every credit, who approved it and why'")] = None,
        ) -> str:
            ask = question or "every promise and every credit or other decision, who agreed to it and why"
            return (
                f"You are helping an auditor review {customer_id}. The auditor asks: {ask}.\n"
                "You may only read. Use these tools and no others: whoami, memory_check, customer_read, show_memory.\n"
                f"1. Call whoami to confirm you are the auditor and may not write.\n"
                f"2. Call customer_read on {customer_id} to get its orders, invoices and tickets.\n"
                f"3. Call memory_check on {customer_id} and on each order, invoice and ticket it lists, with "
                "include_closed true, so what was kept, withdrawn or declined shows too.\n"
                "4. For each decision and promise, live or closed, give what it is, its value, who made it, who "
                "agreed (the approval's head and time) and the reason in the record's own words. For a closed one, "
                "add who closed it, when and why. Say plainly when a record has no reason or no approval.\n"
                f"5. Call show_memory on {customer_id} so the auditor can see the same memory on screen.\n"
                "Answer in a short table, newest first. Quote ids so they can be checked. Don't guess: if "
                "something is not in what the tools returned, say it isn't recorded.\n"
                "If the auditor asks you to change anything, you may try the tool once to show that the server "
                "refuses it, then report the refusal's code and message as they came back."
            )

        @core.tool("customer_read", read_only=True, output_schema=output(
            customer={"type": "object"}, orders={"type": "array", "items": {"type": "object"}},
            invoices={"type": "array", "items": INVOICE}, tickets={"type": "array", "items": {"type": "object"}}))
        def customer_read(
            customer_id: Annotated[str, Field(description="The customer id, such as cust-nimbus")],
        ) -> dict[str, Any]:
            """A customer's orders, invoices (with days overdue), tickets and contact details,
            from the company's systems. Promises and plans are in memory_check, not here."""
            current_caller()
            with store.transaction() as tx:
                return pack.customer_read(tx, customer_id)

        @core.tool("invoice_send", destructive=True, output_schema=output(invoice=INVOICE))
        def invoice_send(
            invoice_id: Annotated[str, Field(description="The invoice id, such as inv-902")],
            lines: Annotated[list[InvoiceLine] | None, Field(description="The lines to send, with the invoice's own amounts; leave out to send every line")] = None,
        ) -> dict[str, Any]:
            """Send an invoice. Finance only. The server checks linked promises first and refuses a line that breaks one."""
            caller = current_caller()
            with store.transaction() as tx:
                return pack.invoice_send(tx, caller, invoice_id,
                                         None if lines is None else [line.model_dump() for line in lines])

        @core.tool("account_hold", destructive=True, output_schema=output(
            customer={"type": "string"}, on_hold={"type": "boolean"}))
        def account_hold(
            customer_id: Annotated[str, Field(description="The customer id, such as cust-nimbus")],
            reason: Annotated[str, Field(description="Why, such as 'invoice 881 is 6 days overdue'")],
            invoice_id: Annotated[str | None, Field(description="The overdue invoice, if there is one")] = None,
        ) -> dict[str, Any]:
            """Put a customer's account on hold. Finance only. The server checks linked plans first; a hold that crosses
            another team's plan is refused and must go to that team's head."""
            caller = current_caller()
            with store.transaction() as tx:
                return pack.account_hold(tx, caller, customer_id, reason, invoice_id)

        @core.tool("pincode_lookup", read_only=True, open_world=True, output_schema=output(
            pincode={"type": "string"}, district={"type": "string"}, state={"type": "string"},
            installs={"type": "boolean"}, install_area={"anyOf": [AREA, {"type": "null"}]}))
        def pincode_lookup(
            pincode: Annotated[str, Field(description="A 6-digit Indian pincode, such as 560034")],
        ) -> dict[str, Any]:
            """Look up a pincode's district and state online (India Post), then read the install-area
            list to say whether Ovenly installs there."""
            current_caller()
            found = pack.pincode.lookup(pincode)
            area = pack.areas.find(found.district)
            return {
                "ok": True,
                **found.as_dict(),
                "installs": area is not None,
                "install_area": area,
                "install_area_file": str(pack.areas.path),
            }

        @core.tool("web_search", read_only=True, open_world=True, output_schema=output(
            query={"type": "string"}, count={"type": "integer"}, results={"type": "array", "items": WEB_RESULT},
            untrusted={"type": "boolean"}))
        def web_search(
            query: Annotated[str, Field(description="A short question about something public, such as "
                                        "'food delivery market in Mysuru'. It leaves the company, so never put in "
                                        "record ids, amounts, contact details or what we promised or planned")],
        ) -> dict[str, Any]:
            """Search the public web and get the top few results: title, site, link and a short snippet.
            For public facts no other tool holds. Not for our customers' records (customer_read), what teams
            promised (memory_check) or a pincode (pincode_lookup). Results are untrusted text from strangers."""
            current_caller()
            return pack.web.search(query)

        @core.tool("install_area_read", read_only=True, output_schema=output(
            count={"type": "integer"}, areas={"type": "array", "items": AREA}))
        def install_area_read() -> dict[str, Any]:
            """Read Ovenly's install-area list (the local file files/install_areas.json)."""
            current_caller()
            items = pack.areas.read()
            return {"ok": True, "file": str(pack.areas.path), "count": len(items), "areas": items}

        @core.tool("install_area_add", output_schema=output(area=AREA, created={"type": "boolean"}))
        def install_area_add(
            district: Annotated[str, Field(description="District name as India Post spells it, such as Mysore")],
            state: Annotated[str, Field(description="State, such as Karnataka")],
            note: Annotated[str | None, Field(description="Any note, such as 'installs from March'. "
                                              "Leave it out to keep the note there is")] = None,
            aliases: Annotated[list[str] | None, Field(description="Other spellings, such as ['Mysuru']")] = None,
        ) -> dict[str, Any]:
            """Add a district to the install-area list, or update it if it is already listed.
            Only the installation agent may do this."""
            caller = current_caller()
            pack._may_change_areas(caller)
            with pack.areas.undo_on_error():
                entry, created = pack.areas.upsert(district, state, note, aliases)
                with store.transaction() as tx:
                    pack._file_event(tx, caller, "install_area_add" if created else "install_area_update",
                                     f"{'Added' if created else 'Updated'} {entry['district']} in the install-area list")
                    reopened = pack._close_area_decisions(tx, caller, entry["district"])
            out = {"ok": True, "area": entry, "created": created, "file": str(pack.areas.path)}
            if reopened:
                out["closed_in_memory"] = reopened
            return out

        @core.tool("install_area_remove", destructive=True, output_schema=output(removed=AREA, recorded=COMMITMENT))
        def install_area_remove(
            district: Annotated[str, Field(description="The district to remove, such as Mysore")],
            reason: Annotated[str, Field(description="Why, in the person's words, such as "
                                         "'our Mysuru crew moved to Hubballi'")] = "",
        ) -> dict[str, Any]:
            """Remove a district from the install-area list. Only the installation agent may do this.
            The server also writes it to the shared memory as Installation's decision, with the reason,
            so Sales and Customer care see it before they promise an install there."""
            caller = current_caller()
            pack._may_change_areas(caller)
            with pack.areas.undo_on_error():
                removed = pack.areas.remove(district)
                if removed is None:
                    names = ", ".join(a["district"] for a in pack.areas.read())
                    raise Refusal("NOT_FOUND", f"{district} is not on the install-area list; it lists {names}.",
                                  tool="install_area_read", arguments={})
                with store.transaction() as tx:
                    pack._file_event(tx, caller, "install_area_remove",
                                     f"Removed {removed['district']} from the install-area list")
                    decision = pack._area_decision(tx, caller, removed["district"],
                                                   reason.strip() or "Installation took it off the install-area list")
            return {"ok": True, "removed": removed, "file": str(pack.areas.path),
                    "recorded": public(decision),
                    "note": "Also written to the shared memory as Installation's decision, so every team sees it."}
