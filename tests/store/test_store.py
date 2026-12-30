"""The GraphStore contract. Both adapters must pass it."""

from __future__ import annotations

import pytest

from commitmentos.commitments import check, create_commitment, write_event
from commitmentos_accounts.seed import reset, seed
from tests.conftest import TODAY


def _snapshot(store):
    labels = ["Agent", "Team", "Person", "Customer", "Order", "Invoice", "Ticket", "Commitment", "Event"]
    rels = ["FOR", "ABOUT", "MADE", "OWNED_BY", "AGREED_BY", "MEMBER_OF", "HEADED_BY", "ON"]
    with store.transaction() as tx:
        nodes = {lab: sorted(n["id"] for n in tx.find(lab)) for lab in labels}
        # Event ids are random; compare their count and targets instead.
        nodes["Event"] = sorted(e["target"] for e in tx.find("Event"))
        edges = set()
        for lab in labels:
            if lab == "Event":
                continue
            for n in tx.find(lab):
                for rel in rels:
                    for m in tx.out(n["id"], rel):
                        edges.add((n["id"], rel, m["id"]))
    return nodes, edges


def test_create_get_link_find(store):
    with store.transaction() as tx:
        tx.create("Customer", {"id": "cust-a", "name": "A", "contact": {"phone": "1"}})
        tx.create("Order", {"id": "ord-a", "value": 5})
        tx.link("ord-a", "FOR", "cust-a")
        tx.link("ord-a", "FOR", "cust-a")  # second time does nothing
    with store.transaction() as tx:
        assert tx.get("cust-a")["contact"] == {"phone": "1"}
        assert tx.get("cust-a")["label"] == "Customer"
        assert [n["id"] for n in tx.out("ord-a", "FOR")] == ["cust-a"]
        assert [n["id"] for n in tx.into("cust-a", "FOR")] == ["ord-a"]
        assert [n["id"] for n in tx.find("Order", value=5)] == ["ord-a"]
        assert tx.get("missing") is None
        tx.update("ord-a", {"value": 6})
        assert tx.get("ord-a")["value"] == 6


def test_write_and_event_are_one_transaction(seeded):
    store = seeded
    with store.transaction() as tx:
        before = len(tx.find("Commitment")), len(tx.find("Event"))
    with pytest.raises(RuntimeError):
        with store.transaction() as tx:
            c = create_commitment(
                tx, kind="note", what="half done", made_by="sales-agent", owner="sales",
                about=["cust-nimbus"], fields={"on": "c-seed-plan-881"},
            )
            write_event(tx, actor="sales-agent", action="record_note", target=c["id"], summary="x")
            raise RuntimeError("crash before commit")
    with store.transaction() as tx:
        assert (len(tx.find("Commitment")), len(tx.find("Event"))) == before


def test_check_from_invoice_finds_promise_on_its_order(seeded):
    store = seeded
    with store.transaction() as tx:
        create_commitment(
            tx, kind="promise", what="Free installation on the 40-oven order",
            made_by="sales-agent", owner="sales", about=["ord-nimbus-40"],
            agreed_by="sales-head", fields={"ends_when": "Installation is done", "terms": {"waives": "installation"}},
        )
    with store.transaction() as tx:
        items = check(tx, "inv-881")
    promises = [i for i in items if i["kind"] == "promise"]
    assert len(promises) == 1
    p = promises[0]
    assert p["what"] == "Free installation on the 40-oven order"
    assert (p["made_by"], p["owner"], p["agreed_by"]) == ("sales-agent", "sales", "sales-head")
    assert p["terms"] == {"waives": "installation"}
    # The plan on invoice 881 itself is there too.
    assert "c-seed-plan-881" in {i["id"] for i in items}


def test_check_leaves_out_closed_and_declined(seeded):
    store = seeded
    with store.transaction() as tx:
        tx.update("c-seed-plan-881", {"status": "closed"})
        tx.update("c-seed-credit-311", {"status": "declined"})
    with store.transaction() as tx:
        ids = {i["id"] for i in check(tx, "cust-nimbus")}
    assert "c-seed-plan-881" not in ids
    assert "c-seed-credit-311" not in ids
    assert "c-seed-learned-calls" in ids


def test_seed_twice_gives_same_graph(store, areas):
    seed(store, today=TODAY, areas=areas, examples=True)
    first = _snapshot(store)
    seed(store, today=TODAY, areas=areas, examples=True)
    assert _snapshot(store) == first


def test_reset_puts_demo_back(store, areas):
    seed(store, today=TODAY, areas=areas, examples=True)
    start = _snapshot(store)
    with store.transaction() as tx:
        create_commitment(
            tx, kind="learned", what="extra", made_by="sales-agent", owner="sales",
            about=["cust-nimbus"], fields={"applies_when": "always"},
        )
    areas.remove("Mysore")
    reset(store, today=TODAY, areas=areas, examples=True)
    assert _snapshot(store) == start
    assert areas.find("Mysore") is not None


def test_reset_gives_a_blank_shared_memory_over_the_records(store, areas):
    seed(store, today=TODAY, areas=areas, examples=True)
    reset(store, today=TODAY, areas=areas)
    with store.transaction() as tx:
        for label in ("Commitment", "Event", "Approval", "Refusal"):
            assert tx.find(label) == [], label
        assert {n["id"] for n in tx.find("Invoice")} == {"inv-881", "inv-902"}
        assert len(tx.find("Agent")) == 6 and tx.get("cust-nimbus") is not None
        assert tx.out("inv-902", "FOR")[0]["id"] == "ord-nimbus-40"
    assert areas.find("Mysore") is not None
