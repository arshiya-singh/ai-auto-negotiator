"""Negotiation advice from confirmed terms. No messaging or acceptance capability."""

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict

from finance.engine import evaluate
from finance.models import Lease, Purchase, Request
from inference.local import ModelError, Provider
from market.intelligence import compare_inventory


@dataclass(frozen=True)
class Advice:
    action: Literal["clarify", "counter", "wait", "walk_away", "review"]
    explanation: str
    draft: str | None = None
    selection: str = "rules"


class Plan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    tactic: str
    tone: Literal["collaborative", "direct"]


def money(cents: int) -> str:
    return f"${Decimal(cents) / 100:,.2f}"


def market_context(snapshots: list[dict]) -> str:
    """Rescreen the latest attached search, never reuse yesterday's nomination."""
    for item in reversed(snapshots):
        report = item["report"]
        if "zip" not in report.get("query", {}):
            continue
        review = compare_inventory(report)
        if not review["eligible"]:
            break
        stores = {
            report["listings"][car["id"] - 1]["rooftop_slug"]
            for car in review["eligible"]
        }
        scope = "one store only" if len(stores) == 1 else f"{len(stores)} stores"
        return (
            f"Evidence #{item['evidence_id']}: {len(review['eligible'])} screened listing(s), {scope}, "
            f"asking {money(review['low_cents'])}–{money(review['high_cents'])}. "
            "Verify vehicle match, availability and price. Not competing offers or lease terms."
        )
    return "Quote only: no qualifying saved market search for this version."


def counter(
    provider: Provider | None, reasons: list[str], options: dict[str, str], market: str
) -> Advice:
    # Compose from trusted clauses only. Model output is never rendered as dealer text.
    tactic = next(iter(options))
    tone = "collaborative"
    selection = "rules"
    if provider is not None and len(options) > 1:
        task = """You are a buyer's negotiation strategist. Choose the most useful next counter from the given tactics and a tone. Address the verified cost driver first. Prefer a concrete request that preserves comparability over a broad discount. Advertised asks are not competing offers. Return one JSON object, no markdown: {\"tactic\":\"one exact key from tactics\",\"tone\":\"collaborative\" or \"direct\"}."""
        facts = {"reasons": reasons, "market": market, "tactics": options}
        try:
            reply = provider.complete(
                {
                    "messages": [
                        {"role": "system", "content": task},
                        {"role": "user", "content": json.dumps(facts)},
                    ]
                }
            )
            choice = reply["choices"][0]
            if choice["finish_reason"] != "stop" or choice["message"].get("tool_calls"):
                raise ValueError("Incomplete strategy")
            plan = Plan.model_validate_json(choice["message"]["content"])
            if plan.tactic not in options:
                raise ValueError("Disallowed tactic")
            tactic, tone = plan.tactic, plan.tone
            selection = "local model"
        except (
            ModelError,
            httpx.HTTPError,
            ValueError,
            KeyError,
            IndexError,
            AttributeError,
            TypeError,
        ):
            selection = "rules (local model unavailable or invalid)"
    opening = "Thanks for the quote. " if tone == "collaborative" else ""
    return Advice(
        "counter",
        " ".join(reasons),
        opening + options[tactic],
        f"{selection}: {tactic}",
    )


FIELDS = {
    "months": "the number of months",
    "annual_miles": "the annual mileage allowance",
    "monthly_with_tax": "the monthly payment including tax",
    "due_at_signing": "total cash due at signing",
    "first_payment_included": "whether the first payment is included at signing",
    "refundable_in_due": "the refundable portion of cash due at signing",
    "other_required_costs": "other required costs not already included",
    "selling_price": "the selling price",
    "taxes": "taxes",
    "fees": "mandatory fees",
    "addons": "add-ons",
    "unapplied_credits": "credits not already applied",
    "quoted_otd": "the written out-the-door total before trade-in or financing",
}


def advise(
    history: Request,
    *,
    provider: Provider | None = None,
    firm: bool = False,
    market: str = "Quote only.",
) -> Advice:
    """Firm means the buyer reports no further concessions are available."""
    quote = history.quotes[-1]
    report = evaluate(history)[-1]
    cost = report["cost"]
    change = report.get("vs_previous", {})
    over = [name for name, status in report["limits"].items() if status == "exceeded"]
    if over and firm:
        return Advice(
            "walk_away",
            "A hard limit is exceeded and the dealer will not revise the offer.",
        )
    if cost.get("blocked") or report.get("signing", {}).get(
        "check_possible_duplicates"
    ):
        return Advice(
            "clarify",
            "Signing amounts need reconciliation.",
            "Could you separate charges due at signing from those rolled into the lease and reconcile the total?",
        )
    missing = list(cost.get("missing", []))
    if isinstance(quote, Lease) and quote.annual_miles is None:
        missing.append("annual_miles")
    if isinstance(quote, Purchase) and quote.quoted_otd is None:
        missing.append("quoted_otd")
    if missing:
        fields = ", ".join(FIELDS[key] for key in missing)
        return Advice(
            "clarify", f"Missing: {fields}.", f"Could you confirm {fields} in writing?"
        )
    if cost.get("otd_difference"):
        difference = cost["otd_difference"]
        direction = "above" if difference > 0 else "below"
        return Advice(
            "clarify",
            f"Quoted OTD is {money(abs(difference))} {direction} the itemized {money(cost['itemized_otd'])}.",
            f"Could you reconcile the {money(abs(difference))} difference between the itemized charges and the out-the-door quote?",
        )
    if "unknown" in report["limits"].values():
        return Advice(
            "clarify",
            "Cannot verify the monthly financing limit.",
            "Could you confirm the loan amount, APR and term in writing?",
        )
    if report.get("terms", {}).get("conflict"):
        return Advice(
            "clarify",
            "Base payment conflicts with the lease worksheet.",
            "Could you confirm the adjusted cap cost, residual, term and base payment on the worksheet?",
        )
    if change.get("unmatched_or_unknown"):
        return Advice(
            "clarify",
            "Term or mileage changed or was not disclosed; costs are not equivalent.",
            "Could you quote the same term and annual mileage as the previous offer so I can compare costs?",
        )
    if change.get("warning") or change.get("blocked"):
        return Advice(
            "clarify",
            "Previous and current costs cannot be reliably compared.",
            "Could you provide both offers with a like-for-like itemized breakdown?",
        )
    reasons = []
    if over:
        reasons.append("Hard limit exceeded: " + ", ".join(over) + ".")
    delta = change.get("scheduled_change", change.get("itemized_otd_change", 0))
    if delta > 0:
        if change.get("monthly_change", 0) < 0:
            reasons.append(f"Monthly payment fell {money(-change['monthly_change'])}.")
        if isinstance(quote, Lease):
            if change.get("upfront_change", 0) > 0:
                reasons.append(
                    f"Cash due at signing rose {money(change['upfront_change'])}."
                )
            reasons.append(
                f"Scheduled cost rose {money(delta)} to {money(cost['scheduled'])}."
            )
        else:
            prior = history.quotes[-2]
            if isinstance(prior, Purchase):
                for key, label in (
                    ("selling_price", "Selling price"),
                    ("fees", "Fees"),
                    ("addons", "Add-ons"),
                ):
                    before, after = getattr(prior, key), getattr(quote, key)
                    if before is not None and after is not None and before != after:
                        direction = "rose" if after > before else "fell"
                        reasons.append(
                            f"{label} {direction} {money(abs(after - before))}."
                        )
            reasons.append(
                f"Itemized OTD rose {money(delta)} to {money(cost['itemized_otd'])}."
            )
    if firm and reasons:
        return Advice(
            "wait",
            " ".join(reasons) + " Compare alternatives; do not repeat the counter.",
        )
    if not reasons:
        if report.get("signing", {}).get("status") == "unitemized":
            gap = money(report["signing"]["difference"])
            return Advice(
                "clarify",
                f"{gap} due at signing remains unexplained.",
                f"Could you itemize the remaining {gap} due at signing?",
            )
        return Advice(
            "review",
            "No configured limit breach or supported cost increase. Review the written terms yourself; this is not acceptance.",
        )

    options = {}
    if isinstance(quote, Lease):
        mileage = (
            "a higher annual mileage allowance"
            if "min_annual_miles" in over
            else f"{quote.annual_miles:,} miles per year"
        )
        terms = f"{quote.months} months and {mileage}"
        if "max_due" in over or change.get("upfront_change", 0) > 0:
            # Do not propose even the first payment if the buyer may require zero drive-off.
            previous = history.quotes[-2] if len(history.quotes) > 1 else None
            first_only = (
                isinstance(previous, Lease)
                and previous.first_payment_included
                and previous.due_at_signing == previous.monthly_with_tax
                and previous.refundable_in_due == 0
                and previous.monthly_with_tax is not None
                and previous.monthly_with_tax > 0
                and (
                    history.limits.max_due is None
                    or previous.monthly_with_tax <= history.limits.max_due
                )
            )
            upfront = (
                "only the first payment due at signing"
                if first_only
                else "less cash due at signing"
            )
            options["match_upfront"] = (
                f"What lower total cost can you offer for {terms} with {upfront}? Please itemize the amount due."
            )
            options["reduce_price"] = (
                f"Could you lower the selling price and rework the lease for {terms} with {upfront}? Please show the full payment schedule."
            )
        else:
            options["lower_payment"] = (
                f"Could you lower the tax-inclusive payment for {terms} without increasing upfront or other charges?"
            )
            options["reduce_price"] = (
                f"What selling price reduction can you offer for {terms} without increasing cash due at signing?"
            )
    else:
        if quote.addons:
            options["remove_addons"] = (
                "Could you remove optional add-ons and send a lower itemized out-the-door quote?"
            )
        options["reduce_price"] = (
            "Could you reduce the selling price and show the revised out-the-door total with all fees included?"
        )
        if quote.fees:
            options["reduce_fees"] = (
                "Which fees can you reduce or waive to lower the out-the-door total?"
            )
    return counter(provider, reasons, options, market)
