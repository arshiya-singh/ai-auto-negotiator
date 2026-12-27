"""Review a short synthetic or redacted offer locally. Save only after confirmation."""

import argparse
import json
import sqlite3
from pathlib import Path

import httpx
from pydantic import ValidationError

from finance.engine import evaluate
from finance.models import Request, Vehicle
from inference.local import LocalModel, ModelError, local_client
from memory import Store

from . import FIELDS, FIRST, Kind, Proposal, extract


def propose(kind: Kind, text: str, manual: bool) -> Proposal:
    if not manual:
        try:
            with local_client() as client:
                model = LocalModel.connect(client, "google/gemma-4-e4b")
                model.thinking = False
                return extract(model, kind, text)
        except (
            ModelError,
            httpx.HTTPError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ):
            print(
                "Local extraction unavailable or invalid. Enter terms manually or cancel."
            )
    return Proposal(kind)


def preview(proposal: Proposal, vehicle: Vehicle, history: Request | None) -> Request:
    quote = proposal.quote(vehicle)
    request = Request(quotes=[quote])
    combined = (
        Request(quotes=[*history.quotes, quote], limits=history.limits)
        if history
        else request
    )
    report = evaluate(combined)[-1]
    print("Calculated preview (USD cents):", json.dumps(report, indent=2))
    if not history:
        print("No prior version in this thread.")
    change = report.get("vs_previous", {})
    if "scheduled_change" in change:
        print(
            "Change vs previous: "
            + ", ".join(
                f"{label} {change[key] / 100:+,.2f} USD"
                for label, key in (
                    ("monthly", "monthly_change"),
                    ("upfront", "upfront_change"),
                    ("scheduled cost", "scheduled_change"),
                )
            )
        )
    if "unmatched_or_unknown" in change:
        print("Ask for matching term and annual mileage before comparing costs.")
    for name in report["cost"].get("missing", []):
        if name == FIRST:
            print("Ask: Does the amount due at signing include the first payment?")
        else:
            print(f"Ask: What is the {name.replace('_', ' ')}?")
    if report["cost"].get("otd_difference"):
        print("Ask for an itemized explanation of the out-the-door difference.")
    return request


def review(
    proposal: Proposal, vehicle: Vehicle, history: Request | None
) -> Request | None:
    print(
        "Check each field against the original. Use integer USD cents, whole months/miles, true/false or null."
    )
    while True:
        for name in FIELDS[proposal.kind]:
            source = proposal.sources.get(name, proposal.warnings.get(name, "unknown"))
            print(f"{name} = {json.dumps(proposal.values.get(name))}  [{source}]")
        request = None
        try:
            request = preview(proposal, vehicle, history)
        except ValidationError as exc:
            for error in exc.errors(include_input=False, include_url=False):
                print("Check", *error["loc"], error["msg"])
        except ValueError as exc:
            print(exc)
        action = input(
            "field=value, confirm to save locally, or cancel [cancel]: "
        ).strip()
        if action in ("", "cancel"):
            return None
        if action == "confirm":
            if request is not None:
                return request
            print("Resolve validation errors first.")
            continue
        name, _, raw = action.partition("=")
        try:
            value = json.loads(raw)
            if value is not None and type(value) is not (
                bool if name == FIRST else int
            ):
                raise ValueError
            proposal.correct(name, value)
        except ValueError:
            print("Invalid edit. Example: months=36 or first_payment_included=null")


def run(store: Store, args: argparse.Namespace):
    history = None
    policy = None
    if args.command == "start":
        kind = args.kind
        vehicle = Vehicle(vehicle_id=args.vehicle)
        print(f"New {kind} • {args.label} • {args.dealer} • {vehicle.vehicle_id}")
    else:
        thread = store.review_context(args.thread)
        policy = thread["policy_revision"]
        history = store.history(args.thread)
        previous = history.quotes[-1]
        kind, vehicle = previous.kind, previous.vehicle
        print(
            f"Thread {args.thread} • {thread['label']} • {thread['dealer']} • {vehicle.vehicle_id} • {kind} after v{len(history.quotes)}"
        )
    text = (
        store.pending_reply(args.thread, args.message)
        if args.command == "reply"
        else args.input.read_text(encoding="utf-8")
    ).strip()
    if not text or len(text) > 4000:
        raise ValueError("Use one short redacted offer (1–4000 characters)")
    print("Untrusted dealer text:", json.dumps(text))
    proposal = propose(kind, text, args.manual)
    request = review(proposal, vehicle, history)
    if request is None:
        print("Cancelled. No quote saved.")
        return
    if history is None:
        thread_id = store.import_dealer(
            args.label, args.dealer, request, sources=proposal.sources
        )
        version = 1
    else:
        thread_id = args.thread
        store.append(
            thread_id,
            request,
            expected_version=len(history.quotes),
            expected_policy=policy,
            source_message=args.message if args.command == "reply" else None,
            sources=proposal.sources,
        )
        version = len(history.quotes) + 1
    print(f"Saved thread {thread_id}, version {version}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db", required=True, type=Path, help="Local unencrypted SQLite file"
    )
    parser.add_argument("--manual", action="store_true", help="Skip LM Studio")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start", help="Review the first quote in a new case")
    start.add_argument("label")
    start.add_argument("dealer")
    start.add_argument("vehicle")
    start.add_argument("kind", choices=FIELDS)
    append = commands.add_parser(
        "append", help="Review a revised offer in an existing thread"
    )
    append.add_argument("thread", type=int)
    reply = commands.add_parser(
        "reply", help="Review new terms from a pending local dealer message"
    )
    reply.add_argument("thread", type=int)
    reply.add_argument("message", type=int)
    for command in (start, append):
        command.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        with Store(args.db) as store:
            run(store, args)
    except (EOFError, KeyboardInterrupt):
        parser.exit(1, "Review interrupted. Check history before retrying.\n")
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
