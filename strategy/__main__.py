"""Recommend one next move for the latest confirmed quote. Never contact a dealer."""

import argparse
import sqlite3
from pathlib import Path

from inference.local import LocalGemma
from memory import Store

from . import advise, market_context


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("thread", type=int)
    parser.add_argument(
        "--firm",
        action="store_true",
        help="Buyer confirms the dealer will not negotiate further",
    )
    parser.add_argument(
        "--rules-only", action="store_true", help="Skip local inference"
    )
    parser.add_argument(
        "--save",
        action="store_true",
        help="Offer to save the reviewed recommendation and draft locally",
    )
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("No database. Start a case and confirm an offer first.")
    try:
        with Store(args.db) as store:
            context = store.advice_context(args.thread)
            scope = store.review_context(args.thread)
            history = store.history(args.thread)
            market = market_context(store.market_history(args.thread, context.version))
            advice = advise(
                history,
                provider=None if args.rules_only else LocalGemma(),
                firm=args.firm,
                market=market,
            )
            if store.advice_context(args.thread) != context:
                raise ValueError("Strategy context changed; request fresh advice")
            print(
                f"Thread {args.thread} • {scope['label']} • {scope['dealer']} • {history.quotes[-1].vehicle.vehicle_id} • v{context.version}"
            )
            print(f"Private recommendation: {advice.action} ({advice.selection})")
            print(advice.explanation)
            print(market)
            if advice.draft:
                print("\nDealer draft (not sent):")
                print(advice.draft)
            else:
                print("No dealer message recommended.")
            if (
                args.save
                and input(
                    "\nType save to store locally without sending [cancel]: "
                ).strip()
                == "save"
            ):
                explanation = (
                    f"{advice.explanation}\n{market}\nSelection: {advice.selection}"
                )
                decision, draft = store.record_advice(
                    context, advice.action, explanation, advice.draft
                )
                print(
                    f"Saved decision {decision}"
                    + (f", draft {draft}" if draft else "")
                    + ". No message sent."
                )
            else:
                print("Preview only. Nothing saved or sent.")
    except (EOFError, KeyboardInterrupt):
        parser.exit(1, "Review interrupted.\n")
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
