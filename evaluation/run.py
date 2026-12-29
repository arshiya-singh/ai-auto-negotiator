"""Run the fixed synthetic quote pairs against local Gemma, not a live dealer.

From the repository root: uv run --locked python -m evaluation.run
Writes JSON to stdout only. A rerun is a regression check, not another holdout.
"""

import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from inference.local import LocalGemma
from memory import Store
from web import Workspace

LEASE = (
    "months",
    "annual_miles",
    "monthly_with_tax",
    "due_at_signing",
    "first_payment_included",
    "refundable_in_due",
    "other_required_costs",
)
PURCHASE = (
    "selling_price",
    "taxes",
    "fees",
    "addons",
    "unapplied_credits",
    "quoted_otd",
)


def form_value(key, value):
    if value is None:
        return ""
    if key in ("months", "annual_miles", "first_payment_included"):
        return json.dumps(value)
    return str(Decimal(value) / 100)


class LocalRun:
    def __init__(self, ceiling):
        self.ceiling = ceiling
        self.calls = 0
        self.model = LocalGemma()

    def complete(self, request):
        if self.ceiling in json.dumps(request).replace(",", ""):
            raise AssertionError("Private limit in model input")
        self.calls += 1
        return self.model.complete(request)


def evaluate_pair(case, store, result):
    lease = "max_monthly" in case
    limit = "max_monthly" if lease else "max_otd"
    total = "scheduled" if lease else "itemized_otd"
    keys = LEASE if lease else PURCHASE
    model = LocalRun(case[limit])
    workspace = Workspace(store, model)
    state = workspace.dispatch({"op": "open"})

    def send(op, **body):
        nonlocal state
        state = workspace.dispatch({"op": op, "token": state["token"], **body})

    for index, text in enumerate(case["offers"]):
        send(
            "prepare",
            mode="new" if index == 0 else "revision",
            kind="lease" if lease else "purchase",
            case=case["id"],
            dealer="Synthetic dealer",
            vehicle="Sample vehicle",
            limits={limit: case[limit]},
            text=text,
        )
        expected = dict(zip(keys, case["expected"][index], strict=True))
        proposal = state["intake"]["proposal"]
        values = proposal["values"]
        sources = proposal["sources"]
        # Record first-pass misses BEFORE using the fixture as a scripted reviewer.
        corrections = {
            key: form_value(key, value)
            for key, value in expected.items()
            if value != values.get(key)
        }
        bad_sources = [
            k for k in values if not sources.get(k) or sources[k] not in text
        ]
        row = {
            "proposed": values,
            "sources": sources,
            "corrections": list(corrections),
            "bad_sources": bad_sources,
        }
        result["rounds"].append(row)
        send("commit", fields=corrections)
        if state["version"] != index + 1 or any(
            state["quotes"][-1].get(k) != v for k, v in expected.items()
        ):
            raise AssertionError("Confirmation mismatch")
        send("advise")
        view = state["view"]
        advice = view["advice"]
        draft = advice["draft"] or ""
        amount = state["reports"][-1]["cost"].get(total)
        delta = state["changes"].get(total)
        row.update(total=amount, delta=delta, **advice)
        checks = {
            "total": amount == case["totals"][index],
            "delta": delta == (case["delta"] if index else None),
            "action": advice["action"] == (case["action"] if index else "counter"),
            "draft": bool(draft) == (advice["action"] in ("counter", "clarify")),
            "request": not index
            or not case["request"]
            or case["request"] in draft.lower(),
            "privacy": case[limit] not in draft.replace(",", "")
            and "max_" not in draft,
            "evidence": not bad_sources and view["market"].startswith("Quote only:"),
            "manual_only": not view.get("simulation") and not state["messages"],
        }
        if draft:
            send("answer", gate=view["gate"], answer="save")
            checks["saved_only"] = (
                not state["messages"] and state["drafts"][-1]["body"] == draft
            )
        row["failures"] = [key for key, passed in checks.items() if not passed]
    result["model_calls"] = model.calls


def main():
    cases = json.loads(Path(__file__).with_name("cases.json").read_text())
    results = []
    summary = {
        "started_utc": datetime.now(UTC).isoformat(),
        "app_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "model": "google/gemma-4-e4b",
        "cases": results,
    }
    for case in cases:
        result = {"id": case["id"], "rounds": []}
        with (
            TemporaryDirectory() as folder,
            Store(Path(folder) / "test.sqlite3") as store,
        ):
            start = time.monotonic()
            try:
                evaluate_pair(case, store, result)
            except Exception as exc:  # noqa: BLE001 - count every failed pair; never retry it
                result["error"] = f"{type(exc).__name__}: {exc}"
            elapsed = time.monotonic() - start
        result["seconds"] = round(elapsed, 3)
        result["after_review"] = (
            "error" not in result
            and elapsed < 600
            and all(not r["failures"] for r in result["rounds"])
        )
        result["unassisted"] = result["after_review"] and all(
            not r["corrections"] for r in result["rounds"]
        )
        results.append(result)
        print(
            case["id"],
            result["seconds"],
            result["unassisted"],
            result.get("error", ""),
            file=sys.stderr,
            flush=True,
        )
    summary.update(
        median_seconds=median(r["seconds"] for r in results),
        unassisted=sum(r["unassisted"] for r in results),
        after_review=sum(r["after_review"] for r in results),
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
