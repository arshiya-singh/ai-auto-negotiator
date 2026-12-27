"""Research CarEdge listings or read previously saved evidence."""

import argparse
import asyncio
import json
import sqlite3
from pathlib import Path

from pydantic import ValidationError

from inference.local import LocalGemma
from memory import Store

from . import Detail, Search
from .client import research
from .intelligence import VERIFY_AFTER_DAYS, compare_inventory
from .sample import sample_inventory


def summary(report: dict) -> str:
    if report["status"] in ("unavailable", "not_found"):
        return report["notice"]
    if report["status"] == "specs_only":
        specs = report["specs"]
        return f"{specs['year']} {specs['make']} {specs['model']} {specs.get('trim', '')} | VIN {specs['vin']}\n{report['notice']}"
    rows = report["listings"]
    if not rows:
        return "No matches for these filters. No evidence saved."
    lines = [f"CarEdge | {len(rows)} listing(s) | {report['retrieved_at']}"]
    for row in rows:
        price = row.get("asking_price_cents")
        asking = (
            f"${price // 100:,}.{price % 100:02d}"
            if price is not None
            else "not provided"
        )
        dealer = row["dealer"]
        lines.append(
            f"{row['year']} {row['make']} {row['model']} {row.get('trim', '')} | Ask: {asking} | {dealer['name']}"
        )
        lines.append(
            f"  VIN {row['vin']} | Dealer (--rooftop-slug): {row['rooftop_slug']} | Listed as of {row.get('listed_as_of', 'unknown')}"
        )
        age = row.get("listing_age_days")
        age_label = "unknown" if age is None else f"{age} days"
        lines.append(
            f"  Source age: {age_label} | CarEdge: {row['provider_freshness']}"
        )
        if row.get("in_transit"):
            lines.append("  In transit: not on the lot.")
        if (
            row["provider_freshness"] != "fresh"
            or age is None
            or age >= VERIFY_AFTER_DAYS
        ):
            lines.append(
                "  Check availability and advertised price before relying on this listing."
            )
    if report["skipped_rows"]:
        lines.append(f"Skipped {report['skipped_rows']} malformed or duplicate row(s).")
    if "saved" in report:
        saved = report["saved"]
        lines.append(
            f"Saved evidence {saved['evidence_id']} for thread {saved['thread']}, quote v{saved['version']}."
        )
    lines.append("Asking prices only. Confirm availability; not OTD or lease terms.")
    return "\n".join("".join(c for c in line if c.isprintable()) for line in lines)


def comparison_summary(review: dict) -> str:
    lines = [f"{review['source']} | reviewed {review['reviewed_at']}"]
    if review["retrieved_at"]:
        lines.append(f"Snapshot retrieved {review['retrieved_at']}")
    if "target" in review:
        target = review["target"]
        lines.append(
            f"{target['condition']} {target['year']} {target['make']} {target['model']} {target['trim']}"
        )
    if review["eligible"]:
        lines.append(
            f"{len(review['eligible'])} screened asking price(s): ${review['low_cents'] / 100:,.2f} to ${review['high_cents'] / 100:,.2f}"
        )
        for car in review["eligible"]:
            age = car["age_days"]
            miles = car["miles"] if car["miles"] is not None else "unknown"
            distance = (
                car["distance_miles"]
                if car["distance_miles"] is not None
                else "unknown"
            )
            lines.append(
                f"#{car['id']} {car['dealer']} | {car['vin']} | ${car['asking_price_cents'] / 100:,.2f} | "
                f"{age} day{'s' if age != 1 else ''} old | {miles} mi odometer | "
                f"{distance} mi away | {car['drivetrain'] or 'unknown drivetrain'}"
                + (
                    " | Verify availability and price"
                    if car["verify_availability"]
                    else ""
                )
            )
    for excluded in review["excluded"]:
        lines.append(f"Excluded #{excluded['id']}: {', '.join(excluded['issues'])}")
    if "nomination" in review:
        pick = review["nomination"]
        value = pick["value"] if pick["value"] is not None else "not listed"
        lines.append(
            f"Gemma: inspect #{pick['candidate']} first. Verify {pick['check'].replace('_', ' ')} ({value}) before relying on this comparison."
        )
        lines.extend(f"  {contrast}" for contrast in pick["contrasts"])
    if "reason" in review:
        lines.append(review["reason"])
    lines.append(review["notice"])
    return "\n".join("".join(c for c in line if c.isprintable()) for line in lines)


def parser_for_market():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("private/negotiations.sqlite3"))
    cmds = parser.add_subparsers(dest="command", required=True)
    search = cmds.add_parser("search")
    search.add_argument("--model", nargs="+", required=True)
    for field in ("zip", "make", "year", "condition"):
        search.add_argument("--" + field, required=True)
    search.add_argument("--radius", type=int, default=50)
    search.add_argument("--limit", type=int, default=5)
    search.add_argument("--trim")
    search.add_argument(
        "--compare",
        action="store_true",
        help="Screen this search and nominate a listing using local Gemma",
    )
    compare = cmds.add_parser(
        "compare",
        help="Review a synthetic sample or one saved search without contacting CarEdge",
    )
    source = compare.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument(
        "--saved", nargs=3, type=int, metavar=("THREAD", "VERSION", "EVIDENCE")
    )
    compare.add_argument("--screen-only", action="store_true", help="Skip Gemma")
    compare.add_argument("--summary", action="store_true")
    detail = cmds.add_parser("detail")
    detail.add_argument("vin", type=str.upper)
    detail.add_argument(
        "--rooftop-slug",
        help="Optional dealer identifier from search; selects a store when several list the same VIN.",
    )
    for command in (search, detail):
        command.add_argument(
            "--summary",
            action="store_true",
            help="Human-readable listing prices in dollars",
        )
        command.add_argument(
            "--attach",
            nargs=2,
            type=int,
            metavar=("THREAD", "VERSION"),
            help="Save as evidence for this exact local quote",
        )
    saved = cmds.add_parser("saved", help="Offline: show research for a quote")
    saved.add_argument("thread", type=int)
    saved.add_argument("version", type=int)
    return parser


def main():
    parser = parser_for_market()
    args = vars(parser.parse_args())
    if args["command"] == "search":
        args["model"] = " ".join(args["model"])
    db = args.pop("db")
    command = args.pop("command")
    target = args.pop("attach", None)
    concise = args.pop("summary", False)
    compare = args.pop("compare", False)
    identifier = None
    try:
        if command == "compare":
            if args["demo"]:
                snapshot = sample_inventory()
            else:
                if not db.is_file():
                    parser.error("No local database. Start a shopping case first.")
                thread, version, evidence = args["saved"]
                with Store(db) as store:
                    snapshots = store.market_history(thread, version)
                snapshot = next(
                    (
                        item["report"]
                        for item in snapshots
                        if item["evidence_id"] == evidence
                    ),
                    None,
                )
                if snapshot is None:
                    parser.error("No such market evidence on that thread and version.")
            review = compare_inventory(
                snapshot, provider=None if args["screen_only"] else LocalGemma()
            )
            print(
                comparison_summary(review) if concise else json.dumps(review, indent=2)
            )
            return
        if command == "saved" or target:
            if not db.is_file():
                parser.error("No local database. Start a shopping case first.")
            with Store(db) as store:
                if command == "saved":
                    print(
                        json.dumps(
                            store.market_history(args["thread"], args["version"]),
                            indent=2,
                        )
                    )
                    return
                identifier = store.quote_id(target[0], target[1])
        query = (
            Search.model_validate(args)
            if command == "search"
            else Detail.model_validate(args)
        )
        result = asyncio.run(research(query))
        if compare:
            result["comparison"] = compare_inventory(result, provider=LocalGemma())
        if target and identifier is not None and result["status"] == "ok":
            with Store(db) as store:
                evidence_id = store.attach_market(
                    target[0], target[1], identifier, result
                )
            result["saved"] = {
                "thread": target[0],
                "version": target[1],
                "evidence_id": evidence_id,
            }
        print(summary(result) if concise else json.dumps(result, indent=2))
        if compare and concise:
            print(comparison_summary(result["comparison"]))
        if result["status"] in ("unavailable", "not_found"):
            raise SystemExit(1)
    except ValidationError as exc:
        parser.error(str(exc.errors(include_input=False, include_url=False)))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
