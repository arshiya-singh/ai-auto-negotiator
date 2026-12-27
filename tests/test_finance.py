from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from finance.engine import evaluate, financing
from finance.models import Loan, Request


def sample(name="lease"):
    return Request.model_validate_json(
        (Path(__file__).parents[1] / "examples" / f"{name}.json").read_bytes()
    ).model_dump()


def run(data):
    return evaluate(Request.model_validate(data))


def terms(**overrides):
    q = {
        "kind": "lease",
        "vehicle": {"vehicle_id": "car"},
        "months": 36,
        "adjusted_cap": 4000000,
        "residual": 2200000,
    }
    q.update(overrides)
    return run({"quotes": [q]})[0]["terms"]


def test_itemized_signing_no_double_count():
    result = run(sample("itemized-lease"))[0]
    assert result["signing"]["status"] == "balanced"
    assert result["signing"]["known_total"] == 494000
    assert result["cost"]["scheduled"] == 494000 - 65000 + 35 * 65000


def test_zero_down_with_upfront_fees_and_multiple_deposits():
    data = sample("itemized-lease")
    q = data["quotes"][0]
    q.update(due_at_signing=359000, refundable_in_due=130000)
    q["due_at_signing_breakdown"].update(
        capitalized_cost_reduction=0, security_deposit=130000
    )
    report = run(data)[0]
    assert report["signing"]["difference"] == 0
    assert report["cost"]["scheduled"] == 229000 + 35 * 65000


def test_true_sign_and_drive():
    data = sample()
    data["quotes"][0].update(first_payment_included=False, due_at_signing=0)
    first = run(data)[0]
    assert first["signing"]["status"] == "balanced"
    assert first["cost"]["scheduled"] == 36 * 65000


@pytest.mark.parametrize(
    "field", ["first_payment", "security_deposit", "acquisition_fee", "upfront_taxes"]
)
def test_contradictory_breakdown_blocks_cost(field):
    data = sample("itemized-lease")
    data["quotes"][0]["due_at_signing_breakdown"][field] += (
        1 if field != "upfront_taxes" else -1
    )
    report = run(data)[0]
    assert report["signing"]["status"] == "conflict"
    assert "blocked" in report["cost"]


def test_partial_and_duplicate_fees():
    data = sample()
    data["quotes"][0]["due_at_signing_breakdown"] = {"acquisition_fee": 0}
    data["quotes"][1].update(
        due_at_signing_breakdown={"acquisition_fee": 92500},
        capitalized_fees={"acquisition_fee": 92500},
    )
    result = run(data)[1]["signing"]
    assert result["check_possible_duplicates"] == ["acquisition_fee"]
    assert result["difference"] == 111500
    assert result["changes"]["acquisition_fee"] == 92500
    assert "capitalized_cost_reduction" not in result["known_components"]


def test_lower_payment_costs_more():
    first, second = run(sample())
    assert second["signing"]["difference"] == 204000
    assert second["signing"]["status"] == "unitemized"
    assert first["cost"]["scheduled"] == 2340000
    assert second["cost"] == {"scheduled": 2400000, "effective_monthly": 66667}
    assert second["vs_previous"] == {
        "scheduled_change": 60000,
        "monthly_change": -4000,
        "upfront_change": 200000,
    }
    assert first["limits"]["max_due"] == "within"
    assert second["limits"]["max_due"] == "exceeded"


@pytest.mark.parametrize(
    "key",
    [
        "first_payment_included",
        "refundable_in_due",
        "other_required_costs",
        "monthly_with_tax",
    ],
)
def test_unknown_is_not_zero(key):
    data = sample()
    del data["quotes"][1][key]
    _, second = run(data)
    assert second["cost"] == {"missing": [key]}
    assert "blocked" in second["vs_previous"]


def test_deposit_excluded_first_payment_not_included():
    data = sample()
    data["quotes"][0].update(
        first_payment_included=False,
        refundable_in_due=65000,
        other_required_costs=39500,
    )
    assert run(data)[0]["cost"]["scheduled"] == 36 * 65000 + 39500


@pytest.mark.parametrize(
    "key,value", [("annual_miles", 7500), ("months", 48), ("annual_miles", None)]
)
def test_terms_not_comparable(key, value):
    data = sample()
    data["quotes"][1][key] = value
    report = run(data)[1]
    assert report["vs_previous"] == {"unmatched_or_unknown": [key]}
    assert "scheduled" in report["cost"]


def test_no_cross_vehicle_or_transaction_comparison():
    data = sample()
    data["quotes"][1]["vehicle"]["vehicle_id"] = "another"
    purchase = sample("purchase")["quotes"][0]
    purchase["vehicle"]["vehicle_id"] = "another"
    data["quotes"].append(purchase)
    assert all("blocked" in row["vs_previous"] for row in run(data)[1:])


def test_implied_factor_is_not_a_markup_claim():
    result = terms(base_monthly=62400)
    assert result["implied_money_factor"] == "0.00200000"
    assert "markup" not in result
    assert "implied_money_factor" not in terms(monthly_with_tax=62400)


def test_tax_and_payment_discrepancy():
    result = terms(
        adjusted_cap=5000000,
        residual=3300000,
        money_factor="0.002",
        monthly_tax_rate="0.09",
        monthly_with_tax=75000,
    )
    assert result["expected_base"] == 63822
    assert result["expected_with_tax"] == 69566
    assert result["payment_difference"] == 5434


def test_conflicting_base_payment():
    assert "conflict" in terms(base_monthly=10000)


def test_rate_zero_not_missing():
    assert terms(money_factor="0", monthly_tax_rate="0")["expected_with_tax"] == 50000
    assert "expected_with_tax" not in terms(money_factor="0")


def test_lower_price_offset_by_addons():
    data = sample("purchase")
    first = data["quotes"][0]
    first["quoted_otd"] = None
    data["quotes"].append(dict(first, selling_price=2700000, addons=249500))
    assert run(data)[1]["vs_previous"] == {"itemized_otd_change": 99500}


def test_purchase_discrepancy_and_loan():
    data = sample("purchase")
    data["limits"]["max_otd"] = 3170000
    report = run(data)[0]
    assert report["cost"] == {"itemized_otd": 3150000, "otd_difference": 50000}
    assert report["limits"]["max_otd"] == "exceeded"
    assert report["loan"] == {"monthly": 57998, "total": 3479904, "interest": 479904}


def test_missing_taxes_do_not_imply_no_tax():
    data = sample("purchase")
    data["limits"]["max_otd"] = 3300000
    del data["quotes"][0]["taxes"]
    report = run(data)[0]
    assert report["cost"] == {"missing": ["taxes"]}
    assert report["limits"]["max_otd"] == "unresolved"


def test_interest_free_loan():
    assert financing(Loan(principal=100000, months=3, apr=Decimal(0))) == {
        "monthly": 33333,
        "total": 100000,
        "interest": 0,
    }


@pytest.mark.parametrize(
    "key,value",
    [
        ("months", 0),
        ("annual_miles", -1),
        ("monthly_with_tax", 650.5),
        ("monthly_with_tax", True),
        ("unknown", 42),
        ("due_at_signing", 1),
        ("monthly_tax_rate", "9"),
        ("money_factor", "-0.002"),
    ],
)
def test_invalid_lease(key, value):
    data = sample()
    data["quotes"][0][key] = value
    with pytest.raises(ValidationError):
        run(data)
