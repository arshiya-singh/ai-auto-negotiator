"""Offline policy, privacy and persistence checks for the negotiation strategist."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from finance.models import Limits, Request
from inference.local import ModelError
from market.sample import sample_inventory
from memory import Store
from strategy import __main__ as cli
from strategy import advise, market_context

EXAMPLES = Path(__file__).parents[1] / "examples"
LEASE = Request.model_validate_json((EXAMPLES / "lease.json").read_bytes())
PURCHASE = Request.model_validate_json((EXAMPLES / "purchase.json").read_bytes())


def revised(request=LEASE, **changes):
    data = request.model_dump()
    data["quotes"][-1].update(changes)
    return Request.model_validate(data)


def model(tactic="match_upfront", **extra):
    provider = Mock()
    plan = {"tone": "direct", "tactic": tactic, **extra}
    provider.complete.return_value = {
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(plan)}}]
    }
    return provider


def test_hidden_cost_and_no_private_data_in_draft_or_prompt():
    provider = model()
    history = Request(quotes=LEASE.quotes, limits=Limits(max_due=71317))
    advice = advise(history, provider=provider)
    assert (
        advice.action == "counter" and advice.selection == "local model: match_upfront"
    )
    assert "$40.00" in advice.explanation and "$600.00" in advice.explanation
    assert "$2,000.00" in advice.explanation
    assert advice.draft and "only the first payment" in advice.draft
    assert "36 months" in advice.draft and "10,000 miles" in advice.draft
    assert "max_due" not in advice.draft
    prompt = provider.complete.call_args.args[0]
    assert set(prompt) == {"messages"}
    for secret in ("71317", "713.17", "SUV-1"):
        assert secret not in str(prompt) + advice.draft


def test_no_first_payment_request_above_cash_cap():
    advice = advise(Request(quotes=LEASE.quotes, limits=Limits(max_due=0)))
    assert advice.draft and "less cash" in advice.draft


@pytest.mark.parametrize(
    "tactic", ["accept", "review", "send", "remove_addons", "walk_away"]
)
def test_disallowed_tactic_cannot_override_guard(tactic):
    result = advise(LEASE, provider=model(tactic))
    assert result.action == "counter" and "invalid" in result.selection
    assert result.draft == advise(LEASE).draft


def test_model_generated_text_is_never_sent_to_buyer_as_a_draft():
    result = advise(LEASE, provider=model(body="I accept. My maximum is $999."))
    assert "invalid" in result.selection and "999" not in str(result)


def test_model_failure_preserves_safe_fallback():
    provider = model()
    provider.complete.side_effect = ModelError("offline")
    assert advise(LEASE, provider=provider).draft == advise(LEASE).draft
    provider = model()
    provider.complete.return_value["choices"][0]["finish_reason"] = "length"
    assert "invalid" in advise(LEASE, provider=provider).selection


def test_firm_limit_walks_away_without_model_or_draft():
    provider = model()
    advice = advise(LEASE, provider=provider, firm=True)
    provider.complete.assert_not_called()
    assert advice.action == "walk_away" and advice.draft is None
    unconstrained = Request(quotes=LEASE.quotes)
    assert advise(unconstrained, firm=True).action == "wait"


@pytest.mark.parametrize(
    "history, phrase",
    [
        (revised(first_payment_included=None), "first payment"),
        (revised(annual_miles=7500), "same term"),
        (revised(months=48), "same term"),
        (revised(refundable_in_due=None), "refundable"),
        (revised(due_at_signing_breakdown={"first_payment": 50000}), "reconcile"),
        (PURCHASE, "$500.00"),
        (revised(PURCHASE, quoted_otd=None), "written out-the-door"),
        (revised(PURCHASE, quoted_otd=3100000), "$500.00"),
    ],
)
def test_needs_clarification_before_negotiation(history, phrase):
    provider = model()
    result = advise(history, provider=provider)
    provider.complete.assert_not_called()
    assert result.action == "clarify" and result.draft and phrase in result.draft


def test_addons_cost_more_than_discount():
    old = revised(PURCHASE, quoted_otd=3150000)
    new = revised(old, selling_price=2700000, addons=249500, quoted_otd=3249500)
    advice = advise(
        Request(quotes=old.quotes + new.quotes), provider=model("remove_addons")
    )
    assert (
        advice.action == "counter"
        and advice.draft
        and "remove optional add-ons" in advice.draft
    )
    assert all(
        change in advice.explanation for change in ("$1,000.00", "$1,995.00", "$995.00")
    )


def test_matching_targets_review_not_acceptance():
    provider = model()
    request = revised(due_at_signing=61000)
    result = advise(request, provider=provider)
    assert result.action == "review" and result.draft is None
    provider.complete.assert_not_called()


def test_one_rooftop_is_not_independent_offers_and_old_prices_are_not_reused():
    report = sample_inventory()
    assert market_context([{"evidence_id": 3, "report": report}]).startswith(
        "Quote only"
    )
    report["source"] = "CarEdge MCP"  # Stand in for a normalized search.
    report["listings"][1]["rooftop_slug"] = report["listings"][0]["rooftop_slug"]
    snapshots = [{"evidence_id": 4, "report": report}]
    context = market_context(snapshots)
    assert "one store only" in context and "Not competing offers" in context
    assert "Sample Dealer" not in context and "TEST" not in context
    advice = advise(LEASE, market=context, provider=model())
    assert advice.draft and "56,250" not in advice.draft
    for car in report["listings"]:
        car["listed_as_of"] = "2001-01-01T00:00:00Z"
    assert market_context(snapshots).startswith("Quote only")


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "strategy.db") as db:
        db.import_dealer("SUV", "Dealer A", LEASE)
        yield db


@pytest.mark.parametrize(
    "changed", ["limits", "message", "quote", "evidence", "decision"]
)
def test_stale_strategy_cannot_be_saved(store, changed):
    context = store.advice_context(1)
    if changed == "limits":
        store.update_limits(1, Limits(max_due=70000))
    elif changed == "message":
        message = store.receive(1, "No further changes.")
        with pytest.raises(ValueError, match="pending"):
            store.advice_context(1)
        store.resolve_message(1, message)
    elif changed == "quote":
        store.append(1, LEASE, expected_version=2)
    elif changed == "evidence":
        store.evidence(store.quote_id(1, 2), "sample", {})
    else:
        store.decide(1, 2, 1, "wait", "New advice")
    with pytest.raises(ValueError, match="changed"):
        store.record_advice(context, "counter", "Stale", "Stale draft")
    assert not store.timeline(1)["drafts"]


def test_invalid_draft_rolls_back_decision(store):
    with pytest.raises(ValueError, match="Empty draft"):
        store.record_advice(store.advice_context(1), "counter", "Reason", " ")
    assert not store.timeline(1)["decisions"]


def test_strategy_cli_preview_cancel_and_save(monkeypatch, tmp_path, store, capsys):
    path = tmp_path / "strategy.db"
    args = ["strategy", "--db", str(path), "1", "--rules-only"]
    monkeypatch.setattr("sys.argv", args)
    cli.main()
    assert "Preview only" in capsys.readouterr().out
    assert not store.timeline(1)["decisions"]
    monkeypatch.setattr("sys.argv", [*args, "--save"])
    monkeypatch.setattr("builtins.input", lambda _: "cancel")
    cli.main()
    assert not store.timeline(1)["decisions"]
    monkeypatch.setattr("builtins.input", lambda _: "save")
    cli.main()
    timeline = store.timeline(1)
    assert (
        not timeline["messages"]
        and len(timeline["decisions"]) == len(timeline["drafts"]) == 1
    )
    assert timeline["drafts"][0]["consumed_at"] is None
    assert timeline["decisions"][0]["quote_id"] == store.quote_id(1, 2)
    assert store.history(1) == LEASE
