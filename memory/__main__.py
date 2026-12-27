"""Local CLI for confirmed quotes; never contacts a dealer."""

import argparse
import json
import sqlite3
from pathlib import Path

from pydantic import ValidationError

from finance.engine import evaluate
from finance.models import Request

from . import Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("private/negotiations.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser(
        "start", help="Import one confirmed thread into a new case"
    )
    start.add_argument("label")
    start.add_argument("dealer")
    start.add_argument("input", type=Path)
    add = commands.add_parser("add", help="Add a different dealer to an existing case")
    add.add_argument("case", type=int)
    add.add_argument("dealer")
    add.add_argument("input", type=Path)
    commands.add_parser("list")
    for name in ("show", "append"):
        command = commands.add_parser(name)
        command.add_argument("thread", type=int)
        if name == "append":
            command.add_argument("input", type=Path)
            command.add_argument(
                "--after", required=True, type=int, help="Last version reviewed"
            )
    args = parser.parse_args()
    try:
        with Store(args.db) as store:
            if args.command == "list":
                print(json.dumps(store.list_threads(), indent=2))
                return
            if args.command == "show":
                thread = args.thread
            else:
                request = Request.model_validate_json(args.input.read_bytes())
                evaluate(request)
                if args.command in ("start", "add"):
                    case = args.label if args.command == "start" else args.case
                    thread = store.import_dealer(case, args.dealer, request)
                else:
                    thread = args.thread
                    if (
                        "limits" in request.model_fields_set
                        and request.limits != store.history(thread).limits
                    ):
                        raise ValueError(
                            "A quote import cannot change existing case limits"
                        )
                    store.append(thread, request, expected_version=args.after)
            history = store.history(thread)
            print(
                json.dumps(
                    {
                        "thread_id": thread,
                        "unit": "USD cents",
                        "versions": [
                            {
                                "version": i,
                                "sources": store.quote_sources(thread, i),
                                "quote": q.model_dump(mode="json", exclude_none=True),
                                "report": r,
                            }
                            for i, (q, r) in enumerate(
                                zip(history.quotes, evaluate(history), strict=True), 1
                            )
                        ],
                    },
                    indent=2,
                )
            )
    except ValidationError as exc:
        parser.error(str(exc.errors(include_input=False, include_url=False)))
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
