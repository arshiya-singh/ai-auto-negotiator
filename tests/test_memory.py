import sqlite3
from pathlib import Path

import pytest

from finance.engine import evaluate
from finance.models import Limits, Request
from memory import Store

EXAMPLES = Path(__file__).parents[1] / "examples"
LEASE = Request.model_validate_json((EXAMPLES / "lease.json").read_bytes())
SINGLE = Request(quotes=LEASE.quotes[:1], limits=LEASE.limits)


def seed(store, simulation=True):
    case = store.create_case("SUV", LEASE.limits, simulation=simulation)
    dealer = store.dealer(case, "A")
    thread = store.thread(case, dealer, SINGLE.quotes[0])
    store.append(thread, SINGLE, expected_version=0)
    decision = store.decide(thread, 1, 1, "clarify", "Need exact terms")
    draft = store.draft(decision, "Please itemize.")
    return case, dealer, thread, decision, draft


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.sqlite") as database:
        yield database


def test_resume_across_sessions(tmp_path):
    path = tmp_path / "test.sqlite"
    with Store(path) as first:
        _, _, thread, _, draft = seed(first)
        ticket = first.review(thread, draft)
    with Store(path) as second:
        assert second.history(thread) == SINGLE
        assert second.select_thread(thread)["drafts"][0]["body"] == "Please itemize."
        with pytest.raises(ValueError):
            second.approve_simulation(ticket, "stale")
        assert not second.timeline(thread)["messages"]


def test_separate_dealers_and_shared_limits(store):
    case, _, first, _, _ = seed(store)
    second = store.thread(case, store.dealer(case, "A"), SINGLE.quotes[0])
    store.append(second, LEASE, expected_version=0)
    assert store.history(first) == SINGLE
    assert (
        evaluate(store.history(second))[1]["vs_previous"]["scheduled_change"] == 60000
    )
    assert [t["versions"] for t in store.list_threads()] == [1, 2]
    store.update_limits(case, Limits(max_due=300000))
    assert all(store.history(t).limits.max_due == 300000 for t in (first, second))


def test_kind_and_vehicle_are_thread_boundaries(store):
    case, dealer, thread, _, _ = seed(store)
    assert store.thread(case, dealer, SINGLE.quotes[0]) == thread
    for vehicle, kind in [("SUV-1", "purchase"), ("SUV-2", "lease")]:
        req = Request.model_validate(
            {"quotes": [{"kind": kind, "vehicle": {"vehicle_id": vehicle}}]}
        )
        other = store.thread(case, dealer, req.quotes[0])
        assert other != thread
        store.append(other, req, expected_version=0)
        assert "vs_previous" not in evaluate(store.history(other))[0]
        mixed = Request(quotes=[*SINGLE.quotes, *req.quotes])
        with pytest.raises(ValueError):
            store.append(thread, mixed, expected_version=1)
        assert store.history(thread) == SINGLE


def test_stale_write_and_immutable_quote(store):
    _, _, thread, _, _ = seed(store)
    with pytest.raises(ValueError):
        store.append(thread, SINGLE, expected_version=0)
    with pytest.raises(sqlite3.IntegrityError):
        store.db.execute("UPDATE quotes SET version=2")
    assert store.history(thread) == SINGLE


def test_what_if_does_not_save_or_inherit_unknowns(store):
    _, _, thread, _, _ = seed(store)
    data = store.history(thread).model_dump()
    data["quotes"][0].update(annual_miles=12000, first_payment_included=None)
    revised = Request.model_validate(data)
    assert "missing" in evaluate(revised)[0]["cost"]
    assert store.history(thread) == SINGLE
    store.append(thread, revised, expected_version=1)
    assert evaluate(store.history(thread))[1]["cost"]["missing"] == [
        "first_payment_included"
    ]


@pytest.mark.parametrize(
    "change", ["edit", "switch", "limits", "revision", "pause", "inbound", "evidence"]
)
def test_stale_approval(store, change):
    case, _, thread, decision, draft = seed(store)
    ticket = store.review(thread, draft)
    if change == "edit":
        store.draft(decision, "Changed text")
    elif change == "switch":
        store.select_thread(seed(store)[2])
    elif change == "limits":
        store.update_limits(case, Limits(max_due=50000))
    elif change == "revision":
        store.append(thread, SINGLE, expected_version=1)
    elif change == "pause":
        store.set_status(case, "paused")
    elif change == "inbound":
        store.receive(thread, "New terms")
    else:
        store.evidence(
            store.timeline(thread)["quotes"][0]["id"], "listing", {"price": 100}
        )
    with pytest.raises(ValueError):
        store.approve_simulation(ticket, "stale")
    assert not any(
        m["origin"] == "simulation" for m in store.timeline(thread)["messages"]
    )


def test_manual_mode_no_simulation(store):
    _, _, thread, _, draft = seed(store, simulation=False)
    with pytest.raises(ValueError):
        store.review(thread, draft)


def test_approval_consumed_once_and_reply_linked(tmp_path):
    path = tmp_path / "test.sqlite"
    with Store(path) as a, Store(path) as b:
        _, _, thread, _, draft = seed(a)
        first = a.review(thread, draft)
        second = b.review(thread, draft)
        a.approve_simulation(first, "Revised terms")
        for session, ticket in [(a, first), (b, second)]:
            with pytest.raises(ValueError):
                session.approve_simulation(ticket, "duplicate")
        messages = b.timeline(thread)["messages"]
        assert [m["author"] for m in messages] == ["buyer", "dealer"]
        reply = messages[-1]["id"]
        b.append(
            thread,
            Request(quotes=LEASE.quotes[1:]),
            expected_version=1,
            source_message=reply,
        )
        assert a.history(thread) == LEASE
        assert a.timeline(thread)["quotes"][-1]["source_message"] == reply


def test_import_rolls_back_mixed_threads(store):
    purchase = Request.model_validate_json((EXAMPLES / "purchase.json").read_bytes())
    with pytest.raises(ValueError):
        store.import_dealer(
            "SUV", "A", Request(quotes=[*LEASE.quotes, *purchase.quotes])
        )
    assert store.list_threads() == []


def test_new_message_requires_new_decision(store):
    _, _, thread, _, draft = seed(store)
    msg = store.receive(thread, "Offer rejected")
    store.resolve_message(thread, msg)
    with pytest.raises(ValueError):
        store.review(thread, draft)


def test_atomic_rollback(store):
    _, _, thread, _, draft = seed(store)
    store.db.execute("""CREATE TRIGGER fail BEFORE INSERT ON approvals
                        BEGIN SELECT RAISE(ABORT,'failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        store.approve_simulation(store.review(thread, draft), "reply")
    assert not store.timeline(thread)["messages"]


def test_isolation_and_delete(store):
    case, dealer, thread, _, _ = seed(store)
    other, _, second, _, _ = seed(store)
    with pytest.raises(sqlite3.IntegrityError):
        store.thread(other, dealer, SINGLE.quotes[0])
    msg = store.receive(second, "Dealer B reply")
    with pytest.raises(ValueError):
        store.append(thread, SINGLE, expected_version=1, source_message=msg)
    q = store.timeline(thread)["quotes"][0]["id"]
    ev = store.evidence(q, "synthetic", {"stock": "123"})
    with pytest.raises(ValueError):
        store.decide(second, 1, 1, "wait", "unrelated evidence", (ev,))
    decision = store.decide(thread, 1, 1, "counter", "matched offer", (ev,))
    draft = store.draft(decision, "Match it?")
    store.approve_simulation(store.review(thread, draft), "No")
    store.set_status(case, "closed")
    assert store.history(thread) == SINGLE
    store.delete_case(case)
    with pytest.raises(ValueError):
        store.history(thread)
    assert store.history(second) == SINGLE
    assert not store.db.execute("SELECT * FROM approvals").fetchall()
    assert not store.db.execute("PRAGMA foreign_key_check").fetchall()
