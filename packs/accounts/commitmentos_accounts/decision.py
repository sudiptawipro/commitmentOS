"""The second moment: "I need your decision".

A request too big for an agent waits on a head. This screen shows the head what is asked, by whom, why, and what
follows either way. It only shows: the answer still goes to the core's own /approvals routes, with the cookie from
the head's own sign-in. No MCP tool returns this screen or can send its answer, so an agent can't approve itself."""

from __future__ import annotations

from typing import Any

from prefab_ui.actions import SetState
from prefab_ui.actions.fetch import Fetch
from prefab_ui.app import PrefabApp
from prefab_ui.components import Button, Column, Div, Elif, Else, Grid, If, Input, Row, Text

from commitmentos.commitments import owner_of, public
from commitmentos.errors import Refusal
from commitmentos.org import Approver
from commitmentos.rules import get_or_404
from commitmentos.server import CommitmentServer

from commitmentos_accounts.sheet import KIND, fact, heading, item_link, page, plain, sheet

ASK = {"agree": "Approve this {kind}?", "account_hold": "Put {customer} on hold?",
       "commitment_update": "Change this {kind}?", "commitment_close": "Close this {kind}?"}
THEN = {
    "agree": ("It is in force, and every agent sees it.", "It doesn't happen, and every agent sees that too."),
    "account_hold": ("The account goes on hold, against {team}'s plan.", "No hold. {team}'s plan stays as it is."),
    "commitment_update": ("The change is made.", "It stays as it is."),
    "commitment_close": ("It is closed.", "It stays in force."),
}
# Requests that go against the item they are about, rather than asking for it. Another pack may add its own.
CROSSES = {"account_hold"}
JSON = {"Content-Type": "application/json"}


def decision_facts(core: CommitmentServer, approval_id: str) -> dict[str, Any]:
    with core.store.transaction() as tx:
        a = get_or_404(tx, approval_id, "request")
        targets = tx.out(approval_id, "TARGETS") if a["label"] == "Approval" else []
        if not targets:
            raise Refusal("NOT_FOUND", f"{approval_id} is not a request.")
        target, head = public(targets[0]), tx.out(approval_id, "ASSIGNED_TO")[0]
        asked = tx.get(a.get("requested_by") or "") or {}
        owner = owner_of(tx, target["id"])
        team = tx.get(owner or "") or {}
        about = tx.out(target["id"], "ABOUT")
        customers = [n for n in about if n["label"] == "Customer"] or [c for n in about for c in tx.out(n["id"], "FOR") if c["label"] == "Customer"]
        reach = core.affects(target) if core.affects else None
        teams = [t["name"] for t in tx.find("Team") if t["id"] != "audit" and t["id"] != owner
                 and (reach is None or t["id"] in reach)]
        return {"id": approval_id, "action": a["action"], "status": a["status"], "reason": a.get("reason"),
                "outcome": a.get("head_note") or "", "head_id": head["id"], "head": head["name"],
                "asked_by": asked.get("name") or "An agent", "team": team.get("name") or "the other team",
                "customer": customers[0]["name"] if customers else "the customer", "target": target, "teams": sorted(teams)}


def build_decision_app(f: dict[str, Any], approver: Approver | None) -> PrefabApp:
    target, kind = f["target"], KIND.get(f["target"]["kind"], "item").lower()
    fill = {"kind": kind, "customer": f["customer"], "team": f["team"]}
    yes, no = (words.format(**fill) for words in THEN.get(f["action"], ("It goes ahead.", "Nothing changes.")))
    hold = f["action"] in CROSSES
    why = f["reason"] or target.get("reason") or "No reason given"
    state = {"me": approver.person_id if approver else "", "token": "", "note": "", "problem": "",
             "status": f["status"], "asks": f["head_id"]}

    def answer(decision: str) -> Fetch:
        return Fetch(f"/approvals/{f['id']}/decide", method="POST", headers=JSON,
                     body={"decision": decision, "note": "{{ note }}"},
                     on_success=[SetState("status", "{{ $result.status }}"), SetState("problem", "")],
                     on_error=SetState("problem", "That didn't go through. The request may have changed, or the server started again. Sign in once more."))

    sign_in = Fetch("/approvals/sign-in", method="POST", headers=JSON, body={"token": "{{ token }}"},
                    on_success=[SetState("me", "{{ $result.approver.id }}"), SetState("token", ""), SetState("problem", "")],
                    on_error=[SetState("token", ""), SetState("problem", "That token didn't sign in. Agents can't approve, only heads can.")])

    with sheet("A decision for the head", state=state) as app:
        with Column(gap=5):
            heading(f"{f['asked_by']} asks the {f['head']}", ASK.get(f["action"], "Go ahead?").format(**fill))
            with Grid(columns=2 if hold else 3, gap=3):
                fact("It goes against this plan" if hold else "What is asked", target["what"], href=item_link(target["id"]))
                if not hold:
                    fact("What it is worth", f"₹{target['value']:,}" if target.get("value") else "No amount")
                fact("Why", why, quiet=True)
            with Grid(columns=2, gap=3):
                fact("If you approve", yes, quiet=True)
                fact("If you decline", no, quiet=True)
            if f["teams"] and not hold:
                Text(f"Besides {f['team']}, it affects {' and '.join(f['teams'])}.", css_class="ans-b")
            with If("status == 'approved'"):
                Text(f"Approved by the {f['head']}.", css_class="ans-ok")
            with Elif("status == 'declined'"):
                Text(f"Declined by the {f['head']}.", css_class="ans-no")
            with Elif("status != 'pending'"):
                Text("This request lapsed, because the item changed before it was answered.", css_class="ans-wait")
            with Elif("me == asks"):
                with Div(css_class="ans-ask"):
                    with Column(gap=3):
                        Text(f"Signed in as the {f['head']}", css_class="ans-t ans-h")
                        Input(name="note", placeholder="Add a note (optional)")
                        with Row(gap=3):
                            Button("Approve", on_click=answer("approve"))
                            Button("Decline", variant="outline", on_click=answer("decline"))
            with Else():
                with Div(css_class="ans-ask"):
                    with Column(gap=3):
                        Text(f"Only the {f['head']} can answer", css_class="ans-t ans-h")
                        with If("me != ''"):
                            Text("You're signed in as another head.", css_class="ans-b")
                        with Row(gap=3, align="center"):
                            Input(name="token", input_type="password", placeholder=f"{f['head']}'s token")
                            Button("Sign in", on_click=sign_in)
            with If("problem != ''"):
                Text("{{ problem }}", css_class="ans-no")
            if f["outcome"]:
                Text(plain(f"Their note: {f['outcome']}"), css_class="ans-b")
    return app


def register_decision(core: CommitmentServer) -> None:
    @core.mcp.custom_route("/answer/approval/{approval_id}", methods=["GET"])
    async def decision_screen(request: Any) -> Any:
        approver = core.approvals.approver_for(request)
        return await page(lambda: build_decision_app(decision_facts(core, request.path_params["approval_id"]), approver))
