"""Walk through a local negotiation. No real dealer communication."""

import argparse
import json
import sqlite3
from pathlib import Path

from deal import FIELDS
from inference.local import LocalGemma
from market.__main__ import comparison_summary
from memory import Store
from strategy.playbook import money

from . import Negotiation, start_demo


def show_report(report: dict):
    cost = report["cost"]
    change = report.get("vs_previous", {})
    for key, label in (
        ("scheduled", "Scheduled cost"),
        ("itemized_otd", "Itemized OTD"),
    ):
        if key in cost:
            print(f"{label}: {money(cost[key])}")
    for key, label in (
        ("monthly_change", "Monthly"),
        ("upfront_change", "Upfront"),
        ("scheduled_change", "Scheduled cost"),
        ("itemized_otd_change", "Itemized OTD"),
    ):
        if key in change:
            delta = change[key]
            direction = "higher" if delta > 0 else "lower" if delta < 0 else "unchanged"
            print(f"  {label}: {money(abs(delta))} {direction} vs previous")
    if "missing" in cost or "blocked" in cost or cost.get("otd_difference"):
        print("Cost check (USD cents):", json.dumps(cost))
    if "blocked" in change or "unmatched_or_unknown" in change or "warning" in change:
        print("Comparison check:", json.dumps(change))
    if report["limits"]:
        print("Private limit checks:", json.dumps(report["limits"]))


def present(view: dict) -> str:
    print(f"\nConfirmed version: {view['version']}")
    if view["step"] == "refusal":
        print("Simulated dealer reply:", json.dumps(view["text"]))
        return input("acknowledge (no new terms), or stop [stop]: ").strip()
    if view["step"] == "terms":
        print("Proposed fields (USD cents, whole months/miles, true/false or null):")
        print(f"Pending dealer reply {view['message']}:", json.dumps(view["text"]))
        proposal = view["proposal"]
        for name in FIELDS[proposal["kind"]]:
            source = proposal["sources"].get(
                name, proposal["warnings"].get(name, "unknown")
            )
            print(f"{name} = {json.dumps(proposal['values'].get(name))}  [{source}]")
        if view["error"]:
            print(view["error"])
        if view["report"]:
            show_report(view["report"])
        return input("field=value, confirm to save terms, or stop [stop]: ").strip()
    if view.get("result"):
        print(view["result"])
    show_report(view["report"])
    if view.get("comparison"):
        print(comparison_summary(view["comparison"]))
    advice = view.get("advice")
    if advice:
        print(f"Private recommendation: {advice['action']} ({advice['selection']})")
        print(advice["explanation"])
        print(view["market"])
    if view["step"] == "done" or not advice:
        return ""
    print("\nDealer draft (not sent):", advice["draft"])
    options = "simulate once (type simulate), " if view["simulation"] else ""
    return input(f"{options}edit greeting, save locally, or stop [stop]: ").strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument(
        "--manual",
        action="store_true",
        help="Skip inference, enter reply fields by hand",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser(
        "demo", help="Create an isolated synthetic shopping case"
    )
    demo.add_argument("kind", choices=FIELDS)
    demo.add_argument(
        "--reply",
        choices=("revised", "firm", "fixed-addons"),
        default="revised",
        help="Scripted dealer response after approval",
    )
    demo.add_argument(
        "--sample-market",
        action="store_true",
        help="Also show a synthetic market screen, not real evidence",
    )
    resume = commands.add_parser("run", help="Start a fresh review of a saved thread")
    resume.add_argument("thread", type=int)
    resume.add_argument(
        "--numbers-only", action="store_true", help="No model, no actions"
    )
    args = parser.parse_args()
    if args.command == "demo" and args.kind == "lease" and args.reply == "fixed-addons":
        parser.error("Use fixed-addons only for a purchase")
    if args.command == "run" and not args.db.is_file():
        parser.error("Database not found")
    try:
        with Store(args.db) as store:
            thread = (
                start_demo(store, args.kind) if args.command == "demo" else args.thread
            )
            scope = store.timeline(thread)["context"]
            print(
                f"Thread {thread} • {scope['label']} • {store.review_context(thread)['dealer']} • {scope['vehicle_id']} • {scope['mode']}"
            )
            session = Negotiation(
                store,
                thread,
                provider=None if args.manual else LocalGemma(),
                numbers_only=getattr(args, "numbers_only", False),
                sample_market=getattr(args, "sample_market", False),
                reply=getattr(args, "reply", "revised"),
            )
            view = session.start()
            while True:
                answer = present(view)
                if view["step"] == "done":
                    break
                view = session.respond(view["gate"], answer)
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.error(str(exc))
    except (KeyboardInterrupt, EOFError):
        parser.exit(
            1, "Stopped. Use run with the same thread ID to review saved state.\n"
        )


if __name__ == "__main__":
    main()
