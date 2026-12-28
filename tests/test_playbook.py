"""Check playbook decisions against synthetic revisions, not dealer intent."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from finance.models import Limits, Request
from memory import Store
from strategy import __main__ as cli
from strategy import advise

EXAMPLES = Path(__file__).parents[1] / "examples"
LEASE = Request.model_validate_json((EXAMPLES / "lease.json").read_bytes())
PURCHASE = Request.model_validate_json(
    (EXAMPLES / "purchase-revised.json").read_bytes()
)


def revise(history: Request, **values) -> Request:
    data = history.model_dump()
    data["quotes"][-1].update(values)
    return Request.model_validate(data)


def test_shift_is_private_and_requires_no_savings():
    result = advise(LEASE)
    assert "Payment shift" in result.explanation and "$600.00" in result.explanation
    assert result.draft and "Payment shift" not in result.draft
    cheaper = revise(LEASE, due_at_signing=75000)
    assert "Payment shift" not in advise(cheaper).explanation
    equal = advise(revise(LEASE, due_at_signing=205000))
    assert "stayed at $23,400.00" in equal.explanation


def test_non_comparable_change_does_not_get_a_payment_verdict():
    result = advise(revise(LEASE, months=48, annual_miles=7500))
    assert result.action == "clarify"
    assert "36 to 48" in result.explanation and "10,000 to 7,500" in result.explanation
    assert "Payment shift" not in result.explanation


def test_discount_offset_without_assuming_intent():
    result = advise(PURCHASE)
    assert "Discount offset" in result.explanation
    assert "$995.00" in result.explanation
    assert result.draft and "remove optional add-ons" in result.draft
    cheaper = revise(PURCHASE, addons=50000, quoted_otd=3100000)
    assert advise(cheaper).action == "review"
    fees = revise(PURCHASE, addons=0, fees=160000, quoted_otd=3150000)
    assert "fees rose $1,000.00" in advise(fees).explanation
    assert "stayed at $31,500.00" in advise(fees).explanation


@pytest.mark.parametrize(
    "field, amount", [("addons", "$1,995.00"), ("fees", "$600.00")]
)
def test_charge_refusal_only_uses_confirmed_amount(field, amount):
    provider = Mock()
    history = Request(quotes=PURCHASE.quotes, limits=Limits(max_otd=3098754))
    result = advise(
        history, fixed=field, provider=provider, market="Other store asks $27,321"
    )
    provider.complete.assert_not_called()
    assert result.action == "counter" and result.selection == "rules: price_offset"
    assert result.draft and f"reduce the selling price by {amount}" in result.draft
    assert (
        "remove" not in result.draft
        and "30,987" not in result.draft
        and "27,321" not in result.draft
    )
    assert advise(history, firm=True).action == "walk_away"


def test_refusal_cannot_bypass_missing_or_conflicting_charges():
    for amount in (None, 170000):
        result = advise(revise(PURCHASE, addons=amount), fixed="addons")
        assert (
            result.action == "clarify" and result.draft and "reduce" not in result.draft
        )
    with pytest.raises(ValueError, match="positive amount"):
        advise(Request(quotes=PURCHASE.quotes[:1]), fixed="addons")
    with pytest.raises(ValueError, match="purchase"):
        advise(LEASE, fixed="fees")


def test_cli_stance_is_explicit_and_does_not_mutate_terms(
    tmp_path, monkeypatch, capsys
):
    path = tmp_path / "playbook.db"
    with Store(path) as store:
        store.import_dealer("Sedan", "Dealer B", PURCHASE)
    args = ["strategy", "--db", str(path), "1", "--fixed", "addons"]
    monkeypatch.setattr("sys.argv", [*args, "--firm"])
    with pytest.raises(SystemExit):
        cli.main()
    monkeypatch.setattr("sys.argv", [*args, "--save"])
    monkeypatch.setattr("builtins.input", lambda _: "save")
    cli.main()
    assert "price_offset" in capsys.readouterr().out
    with Store(path) as store:
        timeline = store.timeline(1)
        assert "Buyer reports" in timeline["decisions"][0]["explanation"]
        assert "$1,995.00" in timeline["drafts"][0]["body"]
        assert not timeline["messages"] and store.history(1) == PURCHASE
