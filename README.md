# AI Auto Negotiator

A negotiation-first web app for US car shoppers. Bring a dealer quote, see what changed, and decide what to ask for next.

**Status:** Milestone 3 — local financial calculations, SQLite history and read-only US inventory research through CarEdge MCP. No LLM, web UI or dealer outreach.

## Try it

With [uv](https://docs.astral.sh/uv/) installed, run from this directory:

```bash
uv sync --locked
uv run python -m finance examples/lease.json
uv run python -m finance examples/purchase.json
make check  # locked sync, compilation, formatting, lint, Pyright, pytest
```

The two synthetic lease offers show a $40 lower payment but $600 higher scheduled cost. The purchase has a $500 discrepancy. The CLI returns **USD cents**: 60000 means $600. Positive changes mean the new amount is higher. Differences are dealer minus calculated amounts.

## Research US listings

```bash
uv run python -m market search --zip 95113 --make BMW --model X3 --year 2026 --condition new --limit 3 --summary
```

Remove `--summary` for JSON with integer cents. Use `detail VIN --rooftop-slug SLUG` with a result's VIN and dealer slug to check the exact listing. See [market research and manual checks](docs/market-research.md) for saving evidence and failure behavior.

## Save and resume a shopping case

Run these from the project root. The first command creates a **new** case each time. On a fresh database the first case and thread IDs are 1. Otherwise substitute the IDs from `list`.

```bash
uv run python -m memory start "Replace my SUV" "Dealer A" examples/lease.json
uv run python -m memory list
uv run python -m memory add 1 "Dealer B" examples/purchase.json
uv run python -m memory list
uv run python -m memory show 1
uv run python -m memory show 2
```

- `add` takes a **case ID** and creates a distinct dealer. `show` takes a **thread ID**. It recalculates reports under the current case limits. Amounts are cents.
- For a revised quote use `uv run python -m memory append 1 private/revision.json --after 2`. This expects thread 1 to have exactly two confirmed versions. Supply only **new** quotes for the same vehicle and transaction, not the full history. Omit limits to inherit them.
- Local file: `private/negotiations.sqlite3` (ignored by Git, **not encrypted**). Use synthetic or redacted input. Add `--db private/sandbox.sqlite3` before the subcommand for a separate workspace. No automatic dealer contact.
- The CLI handles confirmed quotes. Messages, evidence, decisions, draft review and single-use simulated approvals are Python APIs tested in [test_memory.py](tests/test_memory.py), not a live negotiation service.

## Input contract

Copy an example to `private/` for local experiments. One request contains an optional limits object and a chronological list of quotes for one negotiation thread. Each report compares against the previous quote, not all dealers. Use the same vehicle_id only for the same car. [Pydantic models](finance/models.py) define the fields.

- Use integer cents, whole months and miles/year. Rates are decimal fractions as strings: "0.06" for 6% APR. Omit unknowns or use null; use 0 only for confirmed zero. Missing inputs block only dependent calculations.
- Lease: monthly_with_tax is the actual equal installment. due_at_signing includes any first payment and refundable deposit paid upfront. Identify those separately. other_required_costs counts only mandatory nonrefundable costs not already included. Exclude conditional charges. max_due checks cash needed, including deposits.
- Optional lease worksheet check: adjusted_cap, residual (dollars converted to cents), months, money_factor and monthly_tax_rate model a standard monthly-tax lease. Use base_monthly **before tax** to derive an implied factor. No lender base rate or markup is assumed.
- Purchase: selling_price plus taxes, fees and addons not already included, minus unapplied_credits. Supply applicable tax amounts yourself. Loan principal is independent of OTD; fixed-rate estimates use unrounded installments for total interest. Actual lender rounding may differ.
- Decimal calculations round displayed cents half up. Limits are individual checks, not approval. Confirm incentive eligibility, tax treatment and vehicle condition before interpreting cost deltas. No automatic deal ranking.

## Lease signing breakdown

Run `uv run python -m finance examples/itemized-lease.json`. The optional `due_at_signing_breakdown` explains the quoted total; it never adds charges to that total. Use `security_deposit` for the combined refundable deposits. Keep the top-level payment inclusion and refundable amount explicit for cash-flow calculations.

A positive `signing.difference` is cash due beyond known components, not necessarily a down payment. Partial breakdowns can leave an unitemized balance. Conflicting totals or inconsistent first payments/deposits block scheduled cost until corrected. Optional `capitalized_fees` records fees already rolled into the lease; overlapping categories warrant review, not automatic removal.

## Design

- [Product requirements and Week 3 agent framework](docs/PRD.md)
- [Negotiation workflow — Mermaid diagrams](docs/workflow.md)
- [Agent architecture and calculation boundaries](docs/agent-architecture.md)
- [Data model and negotiation memory](docs/data-model.md)
- [User journeys](docs/user-journeys.md) · [Functional requirements](docs/functional-requirements.md) · [Hybrid interface](docs/ui-ux.md)
- [Acceptance scenarios](docs/evaluation.md)
- [Decision log, sources and submission notes](DEVLOG.md)

Gen Academy Week 3: Project 3B (deal review), with research from 3A. Track 2: Python, LangGraph and LangChain. Use synthetic examples in the public repository. Keep real quotes, contact details, credentials and session databases outside it.
