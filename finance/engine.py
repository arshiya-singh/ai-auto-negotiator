"""All monetary inputs and outputs are integer USD cents."""

from decimal import ROUND_HALF_UP, Decimal, localcontext

from .models import Lease, Loan, Purchase, Request


def cents(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def financing(loan: Loan) -> dict:
    """Fixed-rate, equal end-of-month payments; totals use unrounded payment."""
    with localcontext(prec=40, rounding=ROUND_HALF_UP):
        rate = loan.apr / 12
        payment = (
            loan.principal * rate / (1 - (1 + rate) ** -loan.months)
            if rate
            else Decimal(loan.principal) / loan.months
        )
        total = cents(payment * loan.months)
        return {
            "monthly": cents(payment),
            "total": total,
            "interest": total - loan.principal,
        }


def missing(quote, fields):
    return [field for field in fields if getattr(quote, field) is None]


def lease_cost(q: Lease) -> dict:
    if (
        q.months is None
        or q.monthly_with_tax is None
        or q.due_at_signing is None
        or q.first_payment_included is None
        or q.refundable_in_due is None
        or q.other_required_costs is None
    ):
        return {
            "missing": missing(
                q,
                (
                    "months",
                    "monthly_with_tax",
                    "due_at_signing",
                    "first_payment_included",
                    "refundable_in_due",
                    "other_required_costs",
                ),
            )
        }
    remaining = q.months - int(q.first_payment_included)
    total = (
        q.due_at_signing
        - q.refundable_in_due
        + q.monthly_with_tax * remaining
        + q.other_required_costs
    )
    return {"scheduled": total, "effective_monthly": cents(Decimal(total) / q.months)}


def lease_terms(q: Lease) -> dict:
    if q.adjusted_cap is None or q.residual is None or q.months is None:
        return {"missing": missing(q, ("adjusted_cap", "residual", "months"))}
    # Keep the term in the denominator until the final division.
    spread = q.adjusted_cap - q.residual
    basis = q.adjusted_cap + q.residual
    result: dict[str, int | str | list[str]] = {
        "depreciation": cents(Decimal(spread) / q.months)
    }
    if q.base_monthly is not None:
        implied = Decimal(q.base_monthly * q.months - spread) / (basis * q.months)
        if implied < 0:
            result["conflict"] = "Base payment below depreciation; verify terms"
        else:
            result["implied_money_factor"] = str(
                implied.quantize(Decimal("0.00000001"))
            )
    if q.money_factor is None:
        result["missing_for_payment"] = ["money_factor"]
        return result
    rent = basis * q.money_factor
    base_numerator = spread + rent * q.months
    expected_base = cents(base_numerator / q.months)
    result.update(rent=cents(rent), expected_base=expected_base)
    if q.base_monthly is not None:
        result["base_difference"] = q.base_monthly - expected_base
    if q.monthly_tax_rate is None:
        result["missing_for_tax_inclusive_payment"] = ["monthly_tax_rate"]
    else:
        expected = base_numerator * (1 + q.monthly_tax_rate) / q.months
        result["expected_with_tax"] = cents(expected)
        if q.monthly_with_tax is not None:
            result["payment_difference"] = q.monthly_with_tax - cents(expected)
    return result


def purchase_cost(q: Purchase) -> dict:
    if (
        q.selling_price is None
        or q.taxes is None
        or q.fees is None
        or q.addons is None
        or q.unapplied_credits is None
    ):
        return {
            "missing": missing(
                q, ("selling_price", "taxes", "fees", "addons", "unapplied_credits")
            )
        }
    otd = q.selling_price + q.taxes + q.fees + q.addons - q.unapplied_credits
    if otd < 0:
        raise ValueError("Credits exceed the purchase total")
    result = {"itemized_otd": otd}
    if q.quoted_otd is not None:
        result["otd_difference"] = q.quoted_otd - otd
    return result


def signing_analysis(q: Lease) -> dict:
    """Reconcile known components against the quoted cash due, never add them twice."""
    parts = q.due_at_signing_breakdown
    items = parts.model_dump(exclude_none=True) if parts else {}
    conflicts = []
    first = q.monthly_with_tax if q.first_payment_included else None
    if q.first_payment_included is False:
        first = 0
    for key, amount in (
        ("first_payment", first),
        ("security_deposit", q.refundable_in_due),
    ):
        if amount is not None and items.setdefault(key, amount) != amount:
            conflicts.append(key)
    known = sum(items.values())
    result: dict = {"known_components": items, "known_total": known}
    if q.due_at_signing is None:
        result["status"] = "missing_total"
    else:
        gap = q.due_at_signing - known
        result["difference"] = gap
        if gap < 0 or (gap and parts and items.keys() == parts.model_dump().keys()):
            conflicts.append("due_at_signing")
        result["status"] = "unitemized" if gap else "balanced"
    if conflicts:
        result.update(status="conflict", conflicts=conflicts)
    duplicates = [
        name
        for name, amount in (q.capitalized_fees or {}).items()
        if amount and items.get(name)
    ]
    if duplicates:
        result["check_possible_duplicates"] = duplicates
    return result


def analyze(q, limits):
    if isinstance(q, Lease):
        signing = signing_analysis(q)
        cost = lease_cost(q)
        if signing["status"] == "conflict":
            cost = {"blocked": "Reconcile signing amounts before computing lease cost"}
        result = {"cost": cost, "terms": lease_terms(q), "signing": signing}
        checks = {
            "max_monthly": q.monthly_with_tax,
            "max_due": q.due_at_signing,
            "min_annual_miles": q.annual_miles,
        }
    else:
        result = {"cost": purchase_cost(q)}
        if q.loan:
            result["loan"] = financing(q.loan)
        checks = {
            "max_otd": result["cost"].get("itemized_otd"),
            "max_monthly": result.get("loan", {}).get("monthly"),
        }
        if q.quoted_otd is not None:
            checks["max_otd"] = max(q.quoted_otd, checks["max_otd"] or 0)
    result["limits"] = {}
    for key, actual in checks.items():
        limit = getattr(limits, key)
        if limit is None:
            continue
        status = "unknown"
        if actual is not None:
            ok = actual >= limit if key.startswith("min_") else actual <= limit
            status = "within" if ok else "exceeded"
            if (
                key == "max_otd"
                and ok
                and (
                    "missing" in result["cost"] or result["cost"].get("otd_difference")
                )
            ):
                status = "unresolved"
        result["limits"][key] = status
    return result


def compare(old, new, prior, current):
    """Compare adjacent snapshots. Positive deltas mean more expensive."""
    if old.kind != new.kind or old.vehicle.vehicle_id != new.vehicle.vehicle_id:
        return {"blocked": "Different vehicle or transaction"}
    if isinstance(old, Lease):
        differences = [
            f
            for f in ("months", "annual_miles")
            if getattr(old, f) is None or getattr(old, f) != getattr(new, f)
        ]
        if differences:
            return {"unmatched_or_unknown": differences}
        field = "scheduled"
    else:
        field = "itemized_otd"
    if field not in prior or field not in current:
        return {"blocked": "Incomplete costs"}
    result = {field + "_change": current[field] - prior[field]}
    if isinstance(old, Lease):
        result.update(
            monthly_change=new.monthly_with_tax - old.monthly_with_tax,
            upfront_change=new.due_at_signing - old.due_at_signing,
        )
    elif prior.get("otd_difference") or current.get("otd_difference"):
        result["warning"] = "Reconcile quoted and itemized totals before ranking"
    return result


def evaluate(request: Request) -> list[dict]:
    with localcontext(prec=40, rounding=ROUND_HALF_UP):
        reports = []
        for index, quote in enumerate(request.quotes):
            report = analyze(quote, request.limits)
            if index:
                report["vs_previous"] = compare(
                    request.quotes[index - 1],
                    quote,
                    reports[-1]["cost"],
                    report["cost"],
                )
                if (
                    isinstance(quote, Lease)
                    and "scheduled_change" in report["vs_previous"]
                ):
                    before = reports[-1]["signing"]["known_components"]
                    after = report["signing"]["known_components"]
                    report["signing"]["changes"] = {
                        k: v - before[k]
                        for k, v in after.items()
                        if k in before and v != before[k]
                    }
            reports.append(report)
        return reports
