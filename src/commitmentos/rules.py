"""The rules, in one service layer that every tool calls.

On every write they run in this order:
 1. Who are you          unknown token -> UNAUTHENTICATED (checked by the server)
 2. May you write        the auditor -> PERMISSION_DENIED_READ_ONLY
 3. Is it yours          another team's commitment -> OWNER_APPROVAL_REQUIRED
 4. Does it cross        pack guards: PROMISE_IN_FORCE, CROSSES_PLAN, OUTSIDE_INSTALL_AREA
 5. Is someone on it     a second handling item -> ALREADY_HANDLED
 6. Is it complete       a decision with no reason -> REASON_REQUIRED
 7. Is it current        a stale expected_version -> VERSION_CONFLICT
 8. Is it over the limit saved as pending, and an approval is opened

Every write runs in one transaction that also writes its Event.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from commitmentos.commitments import (
    check,
    create_commitment,
    group_by_kind,
    maker_of,
    owner_of,
    public,
    write_event,
)
from commitmentos.errors import Refusal
from commitmentos.model import CLOSE_OUTCOMES, CLOSED_STATUSES, FIELD_EXAMPLES, KINDS, LIVE_STATUSES_SET, MUST_CARRY, new_id, now
from commitmentos.org import Caller
from commitmentos.store.base import GraphStore, GraphTx, Node

# A guard sees every commitment about to be written and may raise a Refusal.
# draft holds kind, what, about, value, terms and the other fields. For a change to an item
# already written, it also holds commitment_id and expected_version.
Guard = Callable[[GraphTx, Caller, dict[str, Any]], None]

UPDATABLE = ("what", "value", "terms", "reason", "ends_when", "applies_when", "happens_when")

GROUP_NAMES = {
    "promise": "promises",
    "handling": "being_handled",
    "decision": "decisions",
    "learned": "learned",
    "plan": "plans",
    "note": "notes",
}


_COMPENSATION_WORDS = ("discount", "credit", "goodwill", "compensat", "refund", "rebate", "% off", "percent off",
                       "make it right", "make up for")


def customers_of(tx: GraphTx, ids: list[str]) -> list[str]:
    found: list[str] = []
    for start in ids:
        frontier = [start]
        for _ in range(3):
            nxt = []
            for node_id in frontier:
                node = tx.get(node_id) or {}
                if node.get("label") == "Customer":
                    if node_id not in found:
                        found.append(node_id)
                    continue
                nxt.extend(n["id"] for n in tx.out(node_id, "FOR"))
            frontier = nxt
    return found


def _is_compensation(what: str, fields: dict[str, Any]) -> bool:
    terms = fields.get("terms") or {}
    if any(k in terms for k in ("credit", "discount", "refund")):
        return True
    text = (what or "").lower()
    return any(w in text for w in _COMPENSATION_WORDS)


def _when_words(iso: str | None) -> str:
    """A time as a person reads it, such as 28 Dec, 18:50, from an ISO timestamp."""
    from datetime import datetime

    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).strftime("%-d %b, %H:%M")
    except (TypeError, ValueError):
        return str(iso or "earlier")


def team_words(tx: GraphTx, team_id: str) -> str:
    """A team's own name, such as Customer care for support."""
    node = tx.get(team_id)
    return (node or {}).get("name") or team_id


def require_writer(caller: Caller) -> None:
    if caller.read_only:
        raise Refusal(
            "PERMISSION_DENIED_READ_ONLY",
            f"{caller.name} is read-only: it can read everything and change nothing.",
            details={"agent": caller.agent_id},
        )


def get_or_404(tx: GraphTx, node_id: str, what: str = "record") -> Node:
    node = tx.get(node_id)
    if node is None:
        raise Refusal(
            "NOT_FOUND",
            f"There is no {what} with id {node_id!r}.",
            details={"id": node_id},
        )
    return node


def head_of(tx: GraphTx, team_id: str) -> Node | None:
    heads = tx.out(team_id, "HEADED_BY")
    return heads[0] if heads else None


def subject_label(node: Node) -> str:
    return node["label"]


def subject_brief(node: Node) -> dict[str, Any]:
    """The record memory_check is about, in a few fields, so the agent often needs no second read."""
    out: dict[str, Any] = {"id": node["id"], "type": subject_label(node)}
    for key in ("name", "number", "what", "status", "value", "due"):
        if node.get(key) not in (None, ""):
            out[key] = node[key]
    return out


def _credit_value(tx: GraphTx, draft: dict[str, Any]) -> int | None:
    """A credit is worth its amount in terms.credit."""
    return (draft.get("terms") or {}).get("credit")


def _rupees(amount: Any) -> int | None:
    """A whole number of rupees above zero, or None. 10000, 10000.0 and "10000" are the same amount."""
    if isinstance(amount, bool):
        return None
    if isinstance(amount, str) and re.fullmatch(r"[0-9]{1,12}", amount.strip()):
        amount = int(amount)
    if isinstance(amount, float) and amount.is_integer():
        amount = int(amount)
    return amount if isinstance(amount, int) and 0 < amount < 10**12 else None


def _check_types(fields: dict[str, Any]) -> None:
    """Each field a commitment can carry, with the type it must have. None means not set."""
    for name, value in fields.items():
        if value is None:
            continue
        if name == "value":
            ok, want = isinstance(value, int) and not isinstance(value, bool) and value >= 0, "a whole number of rupees, 0 or more"
        elif name == "terms":
            ok, want = isinstance(value, dict), "an object, such as {\"credit\": 10000}"
        else:
            ok, want = isinstance(value, str), "text"
        if not ok:
            raise Refusal("VALIDATION_ERROR", f"{name} must be {want}, not {value!r}.",
                          instruction=f"Send {name} as {want}, then call the tool again.", details={"field": name})


class MemoryService:
    """The shared memory's operations, with the rules applied."""

    def __init__(self, store: GraphStore) -> None:
        self.store = store
        self.guards: list[Guard] = []
        # Work out what a commitment is worth from its terms, so an agent can't
        # slip under a limit by sending a low value.
        self.valuers: list[Callable[[GraphTx, dict[str, Any]], int | None]] = [_credit_value]

    def add_guard(self, guard: Guard) -> None:
        self.guards.append(guard)

    def add_valuer(self, valuer: Callable[[GraphTx, dict[str, Any]], int | None]) -> None:
        self.valuers.append(valuer)

    # -- reads ---------------------------------------------------------------

    def whoami(self, caller: Caller) -> dict[str, Any]:
        with self.store.transaction() as tx:
            agent = tx.get(caller.agent_id) or {}
        return {
            "ok": True,
            "agent": caller.agent_id,
            "name": caller.name,
            "team": caller.team,
            "may_write": not caller.read_only,
            "rights": list(caller.rights),
            "started_by": agent.get("started_by"),
        }

    def memory_check(self, caller: Caller, subject_id: str, include_closed: bool = False) -> dict[str, Any]:
        with self.store.transaction() as tx:
            subject = get_or_404(tx, subject_id, "customer, order, invoice or ticket")
            items = check(tx, subject_id)
            closed = check(tx, subject_id, CLOSED_STATUSES) if include_closed else []
            approvals = []
            for item in items + closed:
                for appr in tx.into(item["id"], "TARGETS"):
                    approvals.append(self._public_approval(tx, appr, item["id"]))
        groups = group_by_kind(items)
        out = {
            "ok": True,
            "subject": subject_brief(subject),
            "count": len(items),
            **{GROUP_NAMES[k]: groups[k] for k in KINDS},
            "approvals": sorted(approvals, key=lambda a: a["created_at"]),
            "reminder": "Respect every item here before you act. Write down what you promise, plan or decide.",
        }
        if include_closed:
            # History for an audit: what was kept, withdrawn or declined, with who closed it, when and why.
            out["closed"] = closed
            out["closed_count"] = len(closed)
        return out

    def _check_kind_allowed(self, tx: GraphTx, caller: Caller, kind: str) -> None:
        team = tx.get(caller.team) or {}
        allowed = team.get("kinds")
        if allowed is None or kind in allowed:
            return
        name = team.get("name", caller.team)
        if kind == "promise":
            instruction = (f"{name} doesn't make promises to customers, and what you did yourself is not a promise. "
                           "Don't write it; tell the person what you did.")
        else:
            instruction = f"{name} may record {', '.join(allowed)}. Don't write this; tell the person what you did."
        raise Refusal(
            "KIND_NOT_ALLOWED",
            f"{name} agents may not record a {kind}.",
            instruction=instruction,
            details={"kind": kind, "team": caller.team, "allowed": list(allowed)},
        )

    def _check_credit(self, kind: str, what: str, fields: dict[str, Any], args: dict[str, Any],
                      about: list[str]) -> None:
        """A credit is a decision with its amount in terms.credit, so its value is known and
        a large one goes to the head. Written any other way, it would skip the approval."""
        terms = fields.get("terms") or {}
        mentions = "credit" in what.lower()
        if kind != "decision" and (terms.get("credit") is not None or (kind == "promise" and mentions)):
            amount = terms.get("credit", "<amount in rupees>")
            raise Refusal(
                "VALIDATION_ERROR",
                f"A credit is a decision, not a {kind}.",
                instruction="Record it as a decision with the amount in terms.credit and the reason for it, "
                            "and call commitment_record again.",
                tool="commitment_record",
                arguments={**args, "kind": "decision", "about": about, "terms": {**terms, "credit": amount},
                           "reason": fields.get("reason") or "<why the customer gets it>"},
                details={"field": "kind"},
            )
        if kind == "decision" and mentions and terms.get("credit") is None:
            raise Refusal(
                "VALIDATION_ERROR",
                "A credit must carry its amount in terms.credit, so the server can tell whether it needs the head.",
                instruction="Add terms.credit with the amount in rupees, such as 10000, and call commitment_record again.",
                tool="commitment_record",
                arguments={**args, "about": about, "terms": {**terms, "credit": "<amount in rupees>"}},
                details={"field": "terms.credit"},
            )
        if kind == "decision" and terms.get("credit") is not None:
            amount = _rupees(terms["credit"])
            if amount is None:
                raise Refusal(
                    "VALIDATION_ERROR",
                    f"terms.credit must be a whole number of rupees above 0, not {terms['credit']!r}.",
                    instruction="Set terms.credit to the amount in digits, such as 10000, and call the tool again.",
                    details={"field": "terms.credit"},
                )
            terms["credit"] = amount

    def _check_heard_from(self, tx: GraphTx, heard_from: str) -> None:
        """A lesson is what a person told us. An agent's own run notes are not lessons."""
        said_by = heard_from.lower()
        words = set(re.findall(r"[a-z]+", said_by))
        machine = {"agent", "agents", "run", "runs", "system", "bot", "tool", "memory", "script", "automated",
                   "automatic", "commitmentos"}
        names = {str(a.get(k, "")).lower() for a in tx.find("Agent") for k in ("id", "name") if a.get(k)}
        if words & machine or any(n and n in said_by for n in names):
            raise Refusal(
                "VALIDATION_ERROR",
                f"A lesson is something a customer or colleague told us; {heard_from!r} is not a person.",
                instruction="Don't write this lesson. Write learned only when a person told you something; "
                            "otherwise just reply to the person.",
                details={"field": "heard_from"},
            )

    def _public_approval(self, tx: GraphTx, appr: Node, target_id: str | None = None) -> dict[str, Any]:
        if target_id is None:
            targets = tx.out(appr["id"], "TARGETS")
            target_id = targets[0]["id"] if targets else None
        assigned = tx.out(appr["id"], "ASSIGNED_TO")
        decided = tx.out(appr["id"], "DECIDED_BY")
        out = {
            "id": appr["id"],
            "status": appr["status"],
            "action": appr["action"],
            "reason": appr.get("reason"),
            "target_id": target_id,
            "requested_by": appr.get("requested_by"),
            "approver": assigned[0]["id"] if assigned else None,
            "approver_name": assigned[0].get("name") if assigned else None,
            "created_at": appr["created_at"],
        }
        if decided:
            out["decided_by"] = decided[0]["id"]
            out["decided_at"] = appr.get("decided_at")
            out["outcome_note"] = appr.get("outcome_note")
        return out

    # -- writes --------------------------------------------------------------

    def _replay(self, tx: GraphTx, caller: Caller, request_id: str | None) -> dict[str, Any] | None:
        if not request_id:
            return None
        for label in ("Commitment", "Approval"):
            for node in tx.find(label, request_id=request_id):
                if node.get("requested_by", caller.agent_id) != caller.agent_id:
                    continue
                if label == "Commitment" and maker_of(tx, node["id"]) != caller.agent_id:
                    continue
                result = dict(node.get("result") or {})
                if result:
                    result["replayed"] = True
                    return result
        return None

    def _open_approval(
        self,
        tx: GraphTx,
        *,
        target: Node,
        owner_team: str,
        action: str,
        reason: str,
        requested_by: str,
        params: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        head = head_of(tx, owner_team)
        if head is None:
            raise Refusal("NOT_FOUND", f"Team {owner_team!r} has no head to ask.")
        appr = tx.create(
            "Approval",
            {
                "id": new_id("appr"),
                "status": "pending",
                "action": action,
                "params": params or {},
                "reason": reason,
                "requested_by": requested_by,
                "target_version": target.get("version", 1),
                "request_id": request_id,
                "created_at": now(),
                "subject_ids": list(target.get("about_ids", [])),
            },
        )
        tx.link(appr["id"], "TARGETS", target["id"])
        tx.link(appr["id"], "ASSIGNED_TO", head["id"])
        write_event(
            tx,
            actor=requested_by,
            action="approval_request",
            target=target["id"],
            summary=f"Asked {head.get('name', head['id'])} to agree to {action}: {reason}",
            subjects=list(target.get("about_ids", [])),
            details={"approval_id": appr["id"], "action": action},
        )
        return {
            "approval_id": appr["id"],
            "status": "pending",
            "approver": head["id"],
            "approver_name": head.get("name"),
        }

    def record(
        self,
        caller: Caller,
        *,
        kind: str,
        what: str,
        about: list[str] | None = None,
        request_id: str | None = None,
        value: int | None = None,
        terms: dict[str, Any] | None = None,
        reason: str | None = None,
        ends_when: str | None = None,
        applies_when: str | None = None,
        happens_when: str | None = None,
        on: str | None = None,
        heard_from: str | None = None,
    ) -> dict[str, Any]:
        require_writer(caller)  # rule 2
        if kind not in KINDS:
            raise Refusal("VALIDATION_ERROR", f"kind must be one of {', '.join(KINDS)}.",
                          instruction=f"Pick one of {', '.join(KINDS)} for kind, then call commitment_record again.",
                          details={"field": "kind"})
        if not (what or "").strip():
            raise Refusal("VALIDATION_ERROR", "what is empty: say in plain words what this is.",
                          instruction="Add what, in plain words, such as 'Free installation on the 40-oven order', "
                                      "then call commitment_record again.",
                          details={"field": "what"})
        fields: dict[str, Any] = {
            "value": value,
            "terms": terms or None,
            "reason": (reason or "").strip() or None,
            "ends_when": ends_when,
            "applies_when": applies_when,
            "heard_from": (heard_from or "").strip() or None,
            "happens_when": happens_when,
            "on": on,
        }
        _check_types(fields)
        if fields["terms"]:
            fields["terms"] = dict(fields["terms"])
        args = {"kind": kind, "what": what, "about": about, **{k: v for k, v in fields.items() if v is not None}}
        with self.store.transaction() as tx:
            replay = self._replay(tx, caller, request_id)
            if replay:
                return replay

            if kind == "note":
                if not on:
                    raise Refusal("VALIDATION_ERROR", "A note needs on: the id of the item it is left on.", details={"field": "on"})
                item = get_or_404(tx, on, "commitment")
                if item["label"] != "Commitment":
                    raise Refusal("VALIDATION_ERROR", f"{on} is not a commitment.", details={"field": "on"})
                about = about or list(item.get("about_ids", []))
            if not about:
                raise Refusal(
                    "VALIDATION_ERROR",
                    "about is empty: name the customer, order, invoice or ticket this is about.",
                    instruction="Add about with the ids it is about, such as ['ord-nimbus-40'] or ['cust-nimbus'], "
                                "and call commitment_record again.",
                    details={"field": "about"},
                )
            for subject_id in about:
                get_or_404(tx, subject_id, "customer, order, invoice or ticket")
            self._check_kind_allowed(tx, caller, kind)
            if kind in ("promise", "decision") and _is_compensation(what, fields):  # rule 5, for a second offer
                self._check_second_compensation(tx, caller, list(about))
            self._check_credit(kind, what, fields, args, list(about))
            for field in MUST_CARRY[kind]:
                if field == "reason":
                    continue  # rule 6 below
                if not fields.get(field):
                    example = FIELD_EXAMPLES.get(field, f"<{field}>")
                    raise Refusal(
                        "VALIDATION_ERROR",
                        f"A {kind} must carry {field}.",
                        instruction=f"Add {field}, such as '{example}', and call commitment_record again.",
                        tool="commitment_record",
                        arguments={**args, "about": list(about), field: example},
                        details={"field": field},
                    )

            if kind == "learned":
                self._check_heard_from(tx, fields["heard_from"])

            draft = {"kind": kind, "what": what, "about": list(about), **fields}
            for guard in self.guards:  # rule 4
                guard(tx, caller, draft)

            # The server, not the agent, decides what it is worth.
            worked_out = [v for v in (valuer(tx, draft) for valuer in self.valuers) if v is not None]
            value_note = None
            if worked_out:
                server_value = max(worked_out)
                if value != server_value:
                    sent = "no value" if value is None else f"₹{value:,}"
                    value_note = f"Its value is ₹{server_value:,}, worked out from its terms; the {sent} sent was not used."
                value = server_value
                fields["value"] = server_value

            if kind == "handling":  # rule 5
                for subject_id in about:
                    tx.lock(subject_id)
                for subject_id in about:
                    for c in tx.into(subject_id, "ABOUT"):
                        if c["label"] != "Commitment" or c.get("kind") != "handling":
                            continue
                        if c.get("status") not in LIVE_STATUSES_SET:
                            continue
                        holder = maker_of(tx, c["id"])
                        if holder == caller.agent_id:
                            continue
                        raise Refusal(
                            "ALREADY_HANDLED",
                            f"The {(tx.get(holder) or {}).get('name', holder)} has been handling this since "
                            f"{_when_words(c.get('since', c['created_at']))}: {c['what']}.",
                            tool="commitment_record",
                            arguments={
                                "kind": "note",
                                "on": c["id"],
                                "what": f"Note for the {(tx.get(holder) or {}).get('name', holder)}: <what you wanted to tell them>",
                            },
                            details={"handled_by": holder, "since": c.get("since", c["created_at"]), "item_id": c["id"]},
                        )

            if kind == "decision" and not fields["reason"]:  # rule 6
                raise Refusal(
                    "REASON_REQUIRED",
                    "A decision can't be saved without its reason, or another team may undo it.",
                    tool="commitment_record",
                    arguments={**args, "reason": "<why this was decided>"},
                )

            team = tx.get(caller.team) or {}
            limit = (team.get("limits") or {}).get(kind)
            over_limit = limit is not None and value is not None and value >= limit  # rule 8
            if kind == "handling":
                fields["since"] = now()
            node = create_commitment(
                tx,
                kind=kind,
                what=what.strip(),
                made_by=caller.agent_id,
                owner=caller.team,
                about=list(about),
                status="pending" if over_limit else "in_force",
                request_id=request_id,
                fields=fields,
            )
            write_event(
                tx,
                actor=caller.agent_id,
                action=f"record_{kind}",
                target=node["id"],
                summary=node["what"],
                subjects=list(about),
            )
            result: dict[str, Any] = {"ok": True, "commitment": public(node), "replayed": False}
            if value_note:
                result["value_note"] = value_note
            if over_limit:
                approval = self._open_approval(
                    tx,
                    target=node,
                    owner_team=caller.team,
                    action="agree",
                    reason=f"It's a {kind} worth ₹{value:,}, and anything from ₹{limit:,} up needs the head's OK",
                    requested_by=caller.agent_id,
                )
                result["approval"] = approval
                result["note"] = (
                    f"Saved as pending until the {approval['approver_name']} agrees. "
                    "Tell the person it is written down and waiting on that approval."
                )
            if kind == "decision" and (fields.get("terms") or {}).get("credit") is not None:
                handling = self._handling_for_credit(tx, caller, node, list(about))
                if handling:
                    result["also_recorded"] = public(handling)
                    result["also_recorded_note"] = (
                        "Nobody was handling this yet, so the server also wrote down that your team is: "
                        "whoever gives a credit owns the issue behind it.")
            tx.update(node["id"], {"result": result})
            return result

    def _live_linked(self, tx: GraphTx, about: list[str]) -> list[dict[str, Any]]:
        seen: dict[str, dict[str, Any]] = {}
        for subject_id in about:
            for item in check(tx, subject_id):
                seen.setdefault(item["id"], item)
        return list(seen.values())

    def _check_second_compensation(self, tx: GraphTx, caller: Caller, about: list[str]) -> None:
        """A second team offering something for an issue another team already made good on.
        Without this, Sales offers a discount for the same late ovens Customer care gave a credit for."""
        # Look from the customer, so a discount on the next order still finds the credit on the ticket.
        linked = self._live_linked(tx, about + customers_of(tx, about))
        credits = [c for c in linked if c.get("kind") == "decision" and (c.get("terms") or {}).get("credit") is not None
                   and c.get("owner") != caller.team]
        if not credits:
            return
        credit = credits[0]
        team = (tx.get(credit["owner"]) or {}).get("name", credit["owner"])
        if credit.get("status") == "pending":
            state = f"waiting on the {team} head's OK"
        elif credit.get("agreed_by"):
            state = f"in force, approved by the {(tx.get(credit['agreed_by']) or {}).get('name', credit['agreed_by'])}"
        else:
            state = "in force"
        handling = next((c for c in linked if c.get("kind") == "handling" and c.get("owner") == credit["owner"]), None)
        target = handling or credit
        holder = target.get("made_by") or ""
        holder_name = (tx.get(holder) or {}).get("name", holder)
        amount = (credit.get("terms") or {}).get("credit")
        raise Refusal(
            "ALREADY_HANDLED",
            f"{team} already made this good: a ₹{amount:,} credit, {state} ({credit['what']}). "
            "Don't offer a second thing for the same issue; tell the person about the credit, "
            f"and leave the {holder_name} a note.",
            tool="commitment_record",
            arguments={"kind": "note", "on": target["id"],
                       "what": f"Note for the {holder_name}: <what you wanted to tell them>"},
            details={"handled_by": holder, "credit_id": credit["id"], "credit": amount, "credit_status": credit.get("status"),
                     "item_id": target["id"]},
        )

    def _handling_for_credit(self, tx: GraphTx, caller: Caller, credit: Node, about: list[str]) -> Node | None:
        """A credit means the team that gives it owns the issue. If nobody is handling it yet, say so."""
        if any(c.get("kind") == "handling" for c in self._live_linked(tx, about) if c["id"] != credit["id"]):
            return None
        team = (tx.get(caller.team) or {}).get("name", caller.team)
        node = create_commitment(
            tx, kind="handling", what=f"{team} is handling the issue behind the {credit['what']}",
            made_by=caller.agent_id, owner=caller.team, about=about, status="in_force", request_id=None,
            fields={"since": now()},
        )
        write_event(tx, actor=caller.agent_id, action="record_handling", target=node["id"], summary=node["what"],
                    subjects=about)
        return node

    def _load_owned(self, tx: GraphTx, caller: Caller, commitment_id: str) -> tuple[Node, str]:
        node = get_or_404(tx, commitment_id, "commitment")
        if node["label"] != "Commitment":
            raise Refusal("VALIDATION_ERROR", f"{commitment_id} is not a commitment.")
        owner = owner_of(tx, commitment_id) or ""
        return node, owner

    @staticmethod
    def _check_changes(changes: Any) -> None:
        bad = sorted(set(changes) - set(UPDATABLE)) if isinstance(changes, dict) else []
        if bad or not changes or not isinstance(changes, dict):
            raise Refusal(
                "VALIDATION_ERROR",
                f"changes may hold only {', '.join(UPDATABLE)}" + (f"; not {', '.join(bad)}" if bad else "") + ".",
                instruction=f"Send changes with one or more of {', '.join(UPDATABLE)}, then call the tool again.",
                details={"field": "changes"},
            )
        _check_types(changes)

    def prepare_update(self, tx: GraphTx, node: Node, changes: Any) -> dict[str, Any]:
        """Check a change to a commitment and work out its new value. Returns what to save.
        A direct update and one a head approved both go through here."""
        self._check_changes(changes)
        changes = dict(changes)
        if changes.get("terms"):
            changes["terms"] = dict(changes["terms"])
        merged = {**node, **changes}
        kind = node["kind"]
        if not (merged.get("what") or "").strip():
            raise Refusal("VALIDATION_ERROR", "what can't be empty: say in plain words what this is.",
                          instruction="Send what in plain words, or leave it out to keep it, then call the tool again.",
                          details={"field": "what"})
        for field in MUST_CARRY[kind]:
            if field in changes and field != "reason" and not (changes[field] or "").strip():
                raise Refusal("VALIDATION_ERROR", f"A {kind} must carry {field}, so it can't be emptied.",
                              instruction=f"Send {field}, such as '{FIELD_EXAMPLES.get(field, field)}', or leave it out "
                                          "to keep it, then call the tool again.",
                              details={"field": field})
        about = list(node.get("about_ids") or [])
        fields = {k: merged.get(k) for k in UPDATABLE if k != "what"}
        if "what" in changes or "terms" in changes:
            self._check_credit(kind, merged["what"], fields, {"kind": kind, "what": merged["what"]}, about)
        draft = {"kind": kind, "what": merged["what"], "about": about, **fields}
        worked_out = [v for v in (valuer(tx, draft) for valuer in self.valuers) if v is not None]
        if worked_out:  # the server, not the agent, decides what it is worth
            changes["value"] = max(worked_out)
        return changes

    def _retire_approvals(self, tx: GraphTx, commitment_id: str) -> None:
        """Close the head's open request about an item that has since changed."""
        for appr in tx.into(commitment_id, "TARGETS"):
            if appr["status"] == "pending" and appr["action"] == "agree":
                tx.update(appr["id"], {"status": "expired", "decided_at": now(),
                                       "outcome_note": "The item changed after the request"})

    def update(
        self,
        caller: Caller,
        *,
        commitment_id: str,
        expected_version: int,
        changes: dict[str, Any],
        reason: str | None = None,
    ) -> dict[str, Any]:
        require_writer(caller)
        self._check_changes(changes)
        with self.store.transaction() as tx:
            tx.lock(commitment_id) if tx.get(commitment_id) else None
            node, owner = self._load_owned(tx, caller, commitment_id)
            if owner != caller.team:  # rule 3
                raise Refusal(
                    "OWNER_APPROVAL_REQUIRED",
                    f"This {node['kind']} belongs to {team_words(tx, owner)}. Only {team_words(tx, owner)} can change it, or its head must agree.",
                    tool="approval_request",
                    arguments={
                        "target_id": commitment_id,
                        "action": "commitment_update",
                        "reason": reason or "<why it should change>",
                        "params": {"changes": changes, "expected_version": expected_version},
                    },
                    details={"owner": owner, "made_by": maker_of(tx, commitment_id)},
                )
            if node.get("status") not in LIVE_STATUSES_SET:
                raise Refusal("VALIDATION_ERROR", f"This {node['kind']} is {node['status']} and can't be changed.")
            merged = {**node, **changes}
            draft = {"kind": node["kind"], "what": merged["what"], "about": node.get("about_ids", []),
                     "commitment_id": commitment_id, "expected_version": expected_version,
                     **{k: merged.get(k) for k in UPDATABLE if k != "what"}}
            for guard in self.guards:  # rule 4
                guard(tx, caller, draft)
            if node["kind"] == "decision" and not (merged.get("reason") or "").strip():  # rule 6
                raise Refusal(
                    "REASON_REQUIRED",
                    "A decision can't lose its reason.",
                    tool="commitment_update",
                    arguments={"commitment_id": commitment_id, "expected_version": expected_version,
                               "changes": {**changes, "reason": "<why this was decided>"}},
                )
            if node["version"] != expected_version:  # rule 7
                about = node.get("about_ids") or []
                raise Refusal(
                    "VERSION_CONFLICT",
                    f"This {node['kind']} is at version {node['version']}, not {expected_version}; someone changed it since you read it.",
                    tool="memory_check",
                    arguments={"subject_id": about[0]} if about else {},
                    details={"current_version": node["version"]},
                )
            sent = changes
            changes = self.prepare_update(tx, node, changes)
            team = tx.get(caller.team) or {}
            limit = (team.get("limits") or {}).get(node["kind"])
            value = changes["value"] if "value" in changes else node.get("value")
            over_limit = limit is not None and value is not None and value >= limit  # rule 8
            waiting = node["status"] == "pending"
            # The head agrees to a new amount, or again to one still waiting that has changed.
            raised = over_limit and (waiting or (node.get("value") or 0) < value)
            if waiting:
                self._retire_approvals(tx, commitment_id)
            props = {k: v for k, v in changes.items()}
            props["version"] = node["version"] + 1
            props["updated_at"] = now()
            if raised:
                props["status"] = "pending"
            elif waiting:
                props["status"] = "in_force"
            updated = tx.update(commitment_id, props)
            write_event(
                tx,
                actor=caller.agent_id,
                action="commitment_update",
                target=commitment_id,
                summary=f"Changed {', '.join(sorted(sent))}" + (f": {reason}" if reason else ""),
                subjects=list(node.get("about_ids", [])),
                details={"changes": changes, "from_version": node["version"]},
            )
            result: dict[str, Any] = {"ok": True, "commitment": public(updated)}
            if raised:
                result["approval"] = self._open_approval(
                    tx, target=updated, owner_team=caller.team, action="agree",
                    reason=f"It changed and is worth ₹{value:,}, and anything from ₹{limit:,} up needs the head's OK",
                    requested_by=caller.agent_id,
                )
            return result

    def close(
        self,
        caller: Caller,
        *,
        commitment_id: str,
        outcome: str,
        reason: str,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        require_writer(caller)
        if outcome not in CLOSE_OUTCOMES:
            raise Refusal("VALIDATION_ERROR", "outcome must be kept or withdrawn.", details={"field": "outcome"})
        if not (reason or "").strip():
            raise Refusal("VALIDATION_ERROR", "Say why it is being closed in reason.", details={"field": "reason"})
        with self.store.transaction() as tx:
            tx.lock(commitment_id) if tx.get(commitment_id) else None
            node, owner = self._load_owned(tx, caller, commitment_id)
            if owner != caller.team:  # rule 3
                agreed = tx.out(commitment_id, "AGREED_BY")
                raise Refusal(
                    "OWNER_APPROVAL_REQUIRED",
                    f"This {node['kind']} belongs to {team_words(tx, owner)}"
                    + (f" and {agreed[0].get('name', agreed[0]['id'])} agreed to it" if agreed else "")
                    + (f". Its reason: {node['reason']}" if node.get("reason") else "")
                    + f". Only {team_words(tx, owner)} can close it, or its head must agree.",
                    tool="approval_request",
                    arguments={
                        "target_id": commitment_id,
                        "action": "commitment_close",
                        "reason": reason,
                        "params": {"outcome": outcome},
                    },
                    details={"owner": owner, "made_by": maker_of(tx, commitment_id),
                             "reason_on_record": node.get("reason")},
                )
            if node.get("status") not in LIVE_STATUSES_SET:
                raise Refusal("VALIDATION_ERROR", f"This {node['kind']} is already {node['status']}.")
            if expected_version is not None and node["version"] != expected_version:  # rule 7
                about = node.get("about_ids") or []
                raise Refusal(
                    "VERSION_CONFLICT",
                    f"This {node['kind']} is at version {node['version']}, not {expected_version}.",
                    tool="memory_check",
                    arguments={"subject_id": about[0]} if about else {},
                    details={"current_version": node["version"]},
                )
            updated = tx.update(
                commitment_id,
                {"status": CLOSE_OUTCOMES[outcome], "version": node["version"] + 1,
                 "updated_at": now(), "closed_reason": reason, "closed_by": caller.agent_id, "closed_at": now()},
            )
            write_event(
                tx, actor=caller.agent_id, action=f"commitment_close_{outcome}", target=commitment_id,
                summary=f"Closed as {outcome}: {reason}", subjects=list(node.get("about_ids", [])),
            )
            return {"ok": True, "commitment": public(updated)}

    def approval_request(
        self,
        caller: Caller,
        *,
        target_id: str,
        action: str,
        reason: str,
        params: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        require_writer(caller)
        if not (reason or "").strip() or reason.strip().startswith("<"):
            raise Refusal("VALIDATION_ERROR", "Say in reason why this should happen; the head reads it.", details={"field": "reason"})
        if not (action or "").strip():
            raise Refusal("VALIDATION_ERROR", "Name the action you want agreed, such as account_hold.", details={"field": "action"})
        with self.store.transaction() as tx:
            replay = self._replay(tx, caller, request_id)
            if replay:
                return replay
            target = get_or_404(tx, target_id, "commitment")
            if target["label"] != "Commitment":
                raise Refusal("VALIDATION_ERROR", f"{target_id} is not a commitment; ask about the promise or plan itself.")
            if action == "commitment_update":  # refuse now what the head could not approve
                self.prepare_update(tx, target, (params or {}).get("changes"))
            owner = owner_of(tx, target_id) or ""
            for existing in tx.into(target_id, "TARGETS"):
                if (
                    existing["status"] == "pending"
                    and existing["action"] == action
                    and existing.get("requested_by") == caller.agent_id
                ):
                    out = {"ok": True, **self._public_approval(tx, existing, target_id), "replayed": True}
                    out["approval_id"] = existing["id"]
                    return out
            opened = self._open_approval(
                tx, target=target, owner_team=owner, action=action, reason=reason.strip(),
                requested_by=caller.agent_id, params=params, request_id=request_id,
            )
            result = {
                "ok": True,
                **opened,
                "target_id": target_id,
                "replayed": False,
                "instruction": (
                    f"Wait for the {opened['approver_name']}. Don't do {action} yourself; "
                    "if it is approved, the server carries it out. Tell the person it is waiting on that decision."
                ),
            }
            tx.update(opened["approval_id"], {"result": result})
            return result


def live(node: Node) -> bool:
    return node.get("status") in LIVE_STATUSES_SET


__all__ = ["Guard", "MemoryService", "get_or_404", "head_of", "live", "require_writer"]
