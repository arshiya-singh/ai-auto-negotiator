"""Run the local-only buyer workspace."""

import argparse
from pathlib import Path

import uvicorn

from inference.local import LocalGemma

from .server import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("private/workspace.sqlite3"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--manual",
        action="store_true",
        help="No inference; use manual terms and rule-based drafts",
    )
    args = parser.parse_args()
    app = create_app(args.db, None if args.manual else LocalGemma(), args.port)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=args.port,
        proxy_headers=False,
        access_log=False,
        headers=[
            (
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            ),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
        ],
    )


if __name__ == "__main__":
    main()
