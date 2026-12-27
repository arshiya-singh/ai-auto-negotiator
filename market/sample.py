"""Explicitly synthetic, never used as live evidence."""

from datetime import UTC, datetime, timedelta

from . import Search, normalize


def sample_inventory() -> dict:
    query = Search(
        zip="95113",
        make="BMW",
        model="X3",
        year=2026,
        condition="new",
        trim="30 xDrive",
    )
    rows = []
    for index, (price, distance, miles, age, trim, transit) in enumerate(
        [
            ("56250.00", 7, 112, 10, "30 xDrive", False),
            ("57400.00", 27, 9, 1, "30 xDrive", False),
            ("51000.00", 10, 16, 16, "30 xDrive", False),
            ("63000.00", 9, 4, 1, "M50", False),
            ("49900.00", 15, 3, 2, "30 xDrive", True),
        ],
        1,
    ):
        rows.append(
            {
                "vin": f"TEST{index:013d}",
                "rooftop_slug": f"sample-{index}",
                "dealer": {
                    "name": f"Sample Dealer {index}",
                    "distance_miles": distance,
                },
                "year": query.year,
                "make": query.make,
                "model": query.model,
                "trim": trim,
                "condition": query.condition,
                "drivetrain": "AWD",
                "price": price,
                "in_transit": transit,
                "miles": miles,
                "listed_as_of": (datetime.now(UTC) - timedelta(days=age)).isoformat(),
            }
        )
    report = normalize(
        query, {"data": {"rows": rows}, "freshness": {"status": "fresh"}}
    )
    report["source"] = "SYNTHETIC DEMO — not market evidence"
    return report
