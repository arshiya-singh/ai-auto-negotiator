# Milestone 3: market research

The application uses the [CarEdge remote MCP server](https://mcp.caredge.com/) directly. No Pi connector, sign-in or LLM is required. The client uses inventory_search and vehicle_get. If a detail lookup explicitly returns not_found, it sends just the VIN to CarEdge’s decode_vin tool (NHTSA vPIC). A specs_only result is not evidence of a listing, cannot be attached as a price comparable and does not verify stock. Searches send explicit filters including ZIP. Details send a VIN and optional dealer slug. No tool sends the local quote, case limits, messages, buyer identity or draft text. CarEdge can log requests; use public listing examples.

## Manual acceptance

Run from the repo root in one terminal. Use a fresh temporary location to avoid touching personal cases:

```bash
uv sync --locked
db="$(mktemp -d)/acceptance.sqlite3"
uv run python -m memory --db "$db" start "Market test" "Sample dealer" examples/lease.json
uv run python -m market --db "$db" search --zip 95113 --make BMW --model X3 --year 2026 --condition new --limit 3 --summary --attach 1 2
```

1. Expect up to three asking prices in dollars, VINs, dealer names and listing dates. Results change over time. A successful search prints the evidence ID for thread 1, quote version 2. No matches or failure saves nothing. The example is synthetic; attaching results is a storage test, not a claim that SUV-1 is a comparable BMW.
2. The VIN alone is sufficient for most listings. The optional SLUG is the entire value after “Dealer (--rooftop-slug)” in a search result, not the numeric dealer ID. A not_found response means no matching listing was returned, not a network outage. Replace VIN and SLUG below with values from one result. Confirm the same vehicle and store. If multiple dealers list the same VIN, the slug selects the listing. Compare the price with the dealer's current listing if available. Check trim, mileage, fees, discounts and availability independently.

```bash
uv run python -m market detail VIN --rooftop-slug SLUG --summary
```

3. Read the local snapshot. These commands use no CarEdge calls. Version 1 should return an empty list; version 2 should include the saved listings and retrieval time. The financial comparison should still show scheduled_change of 60000 cents.

```bash
uv run python -m market --db "$db" saved 1 1
uv run python -m market --db "$db" saved 1 2
uv run python -m memory --db "$db" show 1
```

## Interpretation and limits

- One page only, default five records, maximum 20. Radius defaults to 50 miles, maximum 250. Optional trim filter: `--trim "30 xDrive"`. Provider matching may include longer model names. This is candidate inventory, not a statistically representative market valuation.
- Output preserves source timestamps and provider labels. The summary flags listings at least seven days old as a local caution, not an assertion that a car sold. Age is measured at retrieval. Unavailable amounts are omitted, not converted to zero.
- Only explicit `--attach THREAD VERSION` stores a successful snapshot locally, including query parameters and ZIP. This can invalidate a draft review for that quote. It never updates quoted terms. The user decides whether a listing is relevant.
- A valid empty result is no_matches. A transient failure gets one retry (12-second timeout per attempt). Final failure is unavailable (exit 1); local analysis and saved evidence remain available. Tests inject failures rather than relying on outages. Never treat estimates or advertised prices as completed sales, out-the-door offers or lender lease terms.
