"""Research CarEdge listings or read previously saved evidence."""

import argparse
import asyncio
import json
import sqlite3
from pathlib import Path

from pydantic import ValidationError

from memory import Store

from . import Detail, Search
from .client import research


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
        if row["provider_freshness"] != "fresh" or age is None or age >= 7:
            lines.append(
                "  Check availability: source date is old or freshness is unconfirmed."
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
    identifier = None
    try:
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
        if result["status"] in ("unavailable", "not_found"):
            raise SystemExit(1)
    except ValidationError as exc:
        parser.error(str(exc.errors(include_input=False, include_url=False)))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
