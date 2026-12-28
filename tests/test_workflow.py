"""Run the actual LangGraph and SQLite store, with no live models or inventory."""

import json
import sqlite3
from unittest.mock import Mock

import pytest

from finance.models import Limits
from inference.local import ModelError
from market.sample import sample_inventory
from memory import Store
from workflow import Negotiation, start_demo
from workflow import __main__ as cli


def response(**fields):
    return {
        "choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(fields)}}
        ]
    }


LEASE = response(
    months=1,
    annual_miles=2,
    monthly_with_tax=3,
    due_at_signing=4,
    first_payment_included=4,
    refundable_in_due=5,
    other_required_costs=6,
)
PURCHASE = response(
    selling_price=1, taxes=2, fees=3, addons=4, unapplied_credits=5, quoted_otd=6
)


def agent(*responses):
    model = Mock()
    model.complete.side_effect = list(responses)
    return model


def plan(tactic="match_upfront"):
    return response(tactic=tactic, tone="direct")


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "case.db") as db:
        yield db


@pytest.mark.parametrize(
    "kind,tactic,terms,key,delta",
    [
        ("lease", "match_upfront", LEASE, "scheduled_change", -168000),
        ("purchase", "remove_addons", PURCHASE, "itemized_otd_change", -199500),
    ],
)
def test_round_requires_separate_approval_and_confirmation(
    store, kind, tactic, terms, key, delta
):
    thread = start_demo(store, kind)
    llm = agent(plan(tactic), terms)
    run = Negotiation(store, thread, provider=llm)
    draft = run.start()
    assert draft["step"] == "draft" and draft["simulation"]
    assert not store.timeline(thread)["drafts"]
    edited = run.respond(draft["gate"], "edit")
    assert edited["advice"]["draft"] != draft["advice"]["draft"]
    assert llm.complete.call_count == 1
    with pytest.raises(ValueError, match="active review"):
        run.respond(draft["gate"], "simulate")
    assert not store.timeline(thread)["messages"]
    proposal = run.respond(edited["gate"], "simulate")
    assert proposal["step"] == "terms" and proposal["version"] == 2
    assert proposal["report"]["vs_previous"][key] == delta
    timeline = store.timeline(thread)
    assert len(timeline["messages"]) == 2 and len(timeline["quotes"]) == 2
    assert timeline["drafts"][0]["consumed_at"]
    assert timeline["messages"][0]["body"] == edited["advice"]["draft"]
    assert timeline["messages"][1]["pending"]
    with pytest.raises(ValueError, match="active review"):
        run.respond(edited["gate"], "simulate")
    result = run.respond(proposal["gate"], "confirm")
    assert result["step"] == "done" and result["version"] == 3
    assert result["advice"]["action"] == "review" and result["advice"]["draft"] is None
    assert result["report"]["vs_previous"][key] == delta
    timeline = store.timeline(thread)
    assert len(timeline["messages"]) == 2 and not timeline["messages"][1]["pending"]
    assert timeline["quotes"][-1]["source_message"] == proposal["message"]
    assert llm.complete.call_count == 2
    with pytest.raises(ValueError):
        run.respond(proposal["gate"], "confirm")


def test_market_is_optional_and_sample_never_becomes_evidence(store):
    thread = start_demo(store, "lease")
    llm = agent(response(candidate=1, check="miles"), plan(), LEASE)
    run = Negotiation(store, thread, provider=llm, sample_market=True)
    draft = run.start()
    assert draft["comparison"]["nomination"]["candidate"] == 1
    assert (
        "SYNTHETIC" in draft["comparison"]["source"] and "Quote only" in draft["market"]
    )
    assert not store.timeline(thread)["evidence"]
    proposal = run.respond(draft["gate"], "simulate")
    result = run.respond(proposal["gate"], "confirm")
    assert result["step"] == "done" and llm.complete.call_count == 3
    assert "56,250" not in str(llm.complete.call_args_list[1:])
    assert "max_due" not in str(llm.complete.call_args_list[2])


def test_saved_search_is_scoped_and_survives_resume(store):
    thread = start_demo(store, "purchase")
    report = sample_inventory()
    report["source"] = "CarEdge MCP"  # normalized response stand-in
    key = store.attach_market(thread, 2, store.quote_id(thread, 2), report)
    run = Negotiation(
        store,
        thread,
        provider=agent(response(candidate=1, check="miles"), plan("remove_addons")),
    )
    draft = run.start()
    assert f"Evidence #{key}" in draft["market"]
    run.respond(draft["gate"], "save")
    assert not store.timeline(thread)["messages"]
    assert (
        store.db.execute("SELECT evidence_id FROM decision_evidence").fetchone()[0]
        == key
    )


def test_stop_and_restart_only_reopens_pending_reply(tmp_path):
    path = tmp_path / "restart.db"
    with Store(path) as store:
        thread = start_demo(store, "lease")
        run = Negotiation(store, thread, provider=agent(plan(), LEASE))
        approval = run.start()["gate"]
        terms = run.respond(approval, "simulate")
        run.respond(terms["gate"], "stop")
    with Store(path) as reopened:
        llm = agent(LEASE)
        session = Negotiation(reopened, thread, provider=llm)
        gate = session.start()
        assert gate["step"] == "terms" and gate["message"] == terms["message"]
        with pytest.raises(ValueError):
            session.respond(approval, "simulate")
        edited = session.respond(gate["gate"], "monthly_with_tax=61900")
        assert edited["report"]["cost"]["scheduled"] == 62000 + 35 * 61900
        final = session.respond(edited["gate"], "confirm")
        assert final["version"] == 3
        assert reopened.quote_sources(thread, 3)["monthly_with_tax"] == "Buyer entry"
        assert len(reopened.timeline(thread)["messages"]) == 2
        llm.complete.assert_called_once()


@pytest.mark.parametrize(
    "change",
    ["terms", "policy", "switch", "new_reply", "evidence", "decision", "paused"],
)
def test_changed_state_blocks_simulation(store, change):
    thread = start_demo(store, "lease")
    run = Negotiation(store, thread)
    draft = run.start()
    if change == "terms":
        store.append(thread, store.history(thread), expected_version=2)
    elif change == "policy":
        store.update_limits(1, Limits(max_due=0))
    elif change == "switch":
        store.select_thread(start_demo(store, "purchase"))
    elif change == "new_reply":
        store.receive(thread, "New quote")
    elif change == "evidence":
        store.evidence(store.quote_id(thread, 2), "new", {})
    elif change == "decision":
        store.decide(thread, 2, 1, "wait", "New advice")
    else:
        store.set_status(1, "paused")
    with pytest.raises(ValueError):
        run.respond(draft["gate"], "simulate")
    assert not store.timeline(thread)["drafts"]
    assert not store.db.execute("SELECT 1 FROM approvals").fetchall()


def test_manual_thread_cannot_simulate(store):
    seed = start_demo(store, "lease")
    thread = store.import_dealer("Manual", "B", store.history(seed))
    run = Negotiation(store, thread)
    draft = run.start()
    assert not draft["simulation"]
    assert run.respond(draft["gate"], "simulate")["step"] == "done"
    assert not store.timeline(thread)["messages"]
    with pytest.raises(ValueError, match="simulation"):
        store.simulate_advice(
            store.advice_context(thread), "counter", "why", "draft", "reply"
        )
    assert not store.timeline(thread)["decisions"]


def test_failed_exchange_rolls_back_every_write(store):
    thread = start_demo(store, "lease")
    run = Negotiation(store, thread)
    draft = run.start()
    store.db.execute(
        "CREATE TRIGGER fail BEFORE INSERT ON approvals BEGIN SELECT RAISE(ABORT,'failure'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        run.respond(draft["gate"], "simulate")
    timeline = store.timeline(thread)
    assert (
        not timeline["messages"]
        and not timeline["decisions"]
        and not timeline["drafts"]
    )


def test_numbers_only_skips_models_and_pending_text(store):
    thread = start_demo(store, "lease")
    store.receive(thread, "Unreviewed offer")
    llm = Mock()
    view = Negotiation(store, thread, provider=llm, numbers_only=True).start()
    assert (
        view["step"] == "done"
        and view["report"]["vs_previous"]["scheduled_change"] == 60000
    )
    assert not view["advice"] and store.timeline(thread)["messages"][0]["pending"]
    llm.complete.assert_not_called()


def test_model_failure_requires_manual_terms(store):
    thread = start_demo(store, "purchase")
    run = Negotiation(
        store, thread, provider=agent(ModelError("offline"), ModelError("offline"))
    )
    draft = run.start()
    assert "unavailable" in draft["advice"]["selection"]
    proposal = run.respond(draft["gate"], "simulate")
    assert "unavailable" in proposal["error"]
    for edit in ["confirm", "fees=true", "unknown=5", "selling_price=2750000"]:
        proposal = run.respond(proposal["gate"], edit)
        assert proposal["step"] == "terms"
    assert len(store.history(thread).quotes) == 2
    result = run.respond(proposal["gate"], "confirm")
    assert result["advice"]["action"] == "clarify" and not result["simulation"]
    assert "missing" in result["report"]["cost"]


@pytest.mark.parametrize(
    "kind, reply, action",
    [("lease", "firm", "walk_away"), ("purchase", "fixed-addons", "counter")],
)
def test_scripted_refusal_survives_restart_without_new_quote(
    store, kind, reply, action
):
    thread = start_demo(store, kind)
    run = Negotiation(store, thread, reply=reply)
    refusal = run.respond(run.start()["gate"], "simulate")
    assert refusal["step"] == "refusal"
    run.respond(refusal["gate"], "stop")
    assert store.timeline(thread)["messages"][-1]["pending"]
    llm = Mock()
    fresh = Negotiation(store, thread, provider=llm)
    result = fresh.respond(fresh.start()["gate"], "acknowledge")
    assert result["advice"]["action"] == action
    if reply == "fixed-addons":
        assert "$1,995.00" in result["advice"]["draft"] and not result["simulation"]
    else:
        assert result["advice"]["draft"] is None
    assert Negotiation(store, thread).start()["advice"] == result["advice"]
    timeline = store.timeline(thread)
    assert not timeline["messages"][-1]["pending"]
    assert len(timeline["quotes"]) == len(timeline["messages"]) == 2
    llm.complete.assert_not_called()


@pytest.mark.parametrize("change", ["limits", "inbound", "quote"])
def test_stale_reply_confirmation_does_not_append(store, change):
    thread = start_demo(store, "lease")
    run = Negotiation(store, thread, provider=agent(plan(), LEASE))
    terms = run.respond(run.start()["gate"], "simulate")
    if change == "limits":
        store.update_limits(1, Limits(max_due=0))
    elif change == "inbound":
        store.receive(thread, "New message")
    else:
        store.append(thread, store.history(thread), expected_version=2)
    before = store.timeline(thread)
    with pytest.raises(ValueError, match="changed"):
        run.respond(terms["gate"], "confirm")
    assert store.timeline(thread) == before


def test_cli_stops_without_simulation(tmp_path, monkeypatch, capsys):
    path = tmp_path / "cli.db"
    monkeypatch.setattr(
        "sys.argv", ["workflow", "--db", str(path), "--manual", "demo", "lease"]
    )
    monkeypatch.setattr("builtins.input", lambda _: "")
    cli.main()
    assert "No draft saved or sent" in capsys.readouterr().out
    with Store(path) as db:
        assert not db.timeline(1)["messages"]
