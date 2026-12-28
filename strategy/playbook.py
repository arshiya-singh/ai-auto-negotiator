"""Observable quote changes and buyer-confirmed constraints, not dealer intent."""

from decimal import Decimal
from typing import Literal

from finance.models import Lease, Purchase, Quote, Request

FixedCharge = Literal["addons", "fees"]
CHARGES = {"addons": "add-ons", "fees": "fees"}


def money(cents: int) -> str:
    return f"${Decimal(cents) / 100:,.2f}"


def changed_terms(history: Request) -> str:
    """Explain only disclosed changes, never interpret a missing value as zero."""
    old, new = history.quotes[-2:]
    notes = []
    if isinstance(old, Lease) and isinstance(new, Lease):
        if old.months and new.months and old.months != new.months:
            notes.append(f"Term changed from {old.months} to {new.months} months.")
        if (
            old.annual_miles
            and new.annual_miles
            and old.annual_miles != new.annual_miles
        ):
            notes.append(
                f"Annual mileage changed from {old.annual_miles:,} to {new.annual_miles:,} miles."
            )
    return " ".join(notes) or "Prior term or mileage was not disclosed."


def cost_driver(history: Request, change: dict) -> str | None:
    """Called only after the finance engine has established comparable totals."""
    if change.get("monthly_change", 0) < 0 and change["scheduled_change"] >= 0:
        if change["upfront_change"] > 0:
            return "Payment shift: lower installments, more cash upfront and no overall savings."
        return "Lower payment without a lower scheduled cost."
    if change.get("itemized_otd_change", -1) < 0:
        return None
    old, new = history.quotes[-2:]
    if not isinstance(old, Purchase) or not isinstance(new, Purchase):
        return None
    if old.selling_price is None or new.selling_price is None:
        return None
    labels = {
        "selling_price": "selling price",
        **CHARGES,
        "taxes": "taxes",
        "unapplied_credits": "unapplied credits",
    }
    changes = []
    higher_charge = False
    for key, label in labels.items():
        before, after = getattr(old, key), getattr(new, key)
        if before is None or after is None or before == after:
            continue
        higher_charge |= key in CHARGES and after > before
        direction = "rose" if after > before else "fell"
        changes.append(f"{label} {direction} {money(abs(after - before))}")
    if new.selling_price < old.selling_price and higher_charge:
        return "Discount offset: " + "; ".join(changes) + "."
    if change["itemized_otd_change"] > 0 and changes:
        return "Price breakdown: " + "; ".join(changes) + "."
    return None


def price_offset(quote: Quote, fixed: FixedCharge) -> tuple[str, str]:
    """A refusal on a line item is not a refusal on the entire deal."""
    if not isinstance(quote, Purchase) or fixed not in CHARGES:
        raise ValueError("A fixed charge must be purchase add-ons or fees")
    amount = getattr(quote, fixed)
    if not amount:
        raise ValueError(
            "Confirm a positive amount for that charge before requesting an offset"
        )
    label = CHARGES[fixed]
    return (
        f"Buyer reports the {label} ({money(amount)}) cannot be removed. Ask for a price offset instead.",
        f"If the {label} must stay, could you reduce the selling price by {money(amount)} instead and send an updated itemized out-the-door quote?",
    )
