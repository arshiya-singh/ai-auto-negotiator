# AI Auto Negotiator

A negotiation-first web app for US car shoppers. Bring a dealer quote, see what changed, and decide what to ask for next.

**Stage 11: local buyer workspace.** Review offers, draft a counter and simulate one exchange. LangGraph coordinates the three specialists. Python calculates costs and enforces limits. Only the buyer can confirm terms. No real dealer contact.

## Start the web app

Install [uv](https://docs.astral.sh/uv/). For local inference, serve `google/gemma-4-e4b` from LM Studio at `127.0.0.1:1234`. From the project root:

```bash
uv sync --locked
uv run --locked python -m web
```

Open **[http://127.0.0.1:8765](http://127.0.0.1:8765)** in one tab. No frontend build, API keys or cloud inference required. Stop the server with Ctrl+C. Add `--manual` to skip inference and enter all terms yourself. Add `--db "$(mktemp -d)/demo.sqlite3"` to start fresh. The default `private/workspace.sqlite3` persists between runs and is **not encrypted**. Use synthetic or redacted text and labels only. This is a single-user loopback app, not a hosted service.

1. Choose **SUV lease**. The $40 monthly drop actually costs $600 more overall. Open **Show calculation** to see why.
2. Optionally enable **Simulation settings → Show synthetic market screen**. Choose **Draft counteroffer**. Review private guidance separately from the dealer draft. Editing the greeting requires another review. **Save draft** only saves locally.
3. **Approve for simulation** records one scripted exchange. Check the reply against its source. After any edits, choose **Update preview**, then **Confirm new quote**. Expect $22,320, down $1,680 from quote 2. These are fictional offers, not real savings.
4. To try your own synthetic example, choose **+ New quote → Paste quote** with [this lease](examples/lease-initial.txt), then **+ Add revision** with [these revised terms](examples/lease-revised.txt). Enter **dollars** in web forms; leave unknowns blank. Manual cases have no simulator.

To remove a case, open **Cases → Delete case**. Review the listed dealers and vehicles before confirming. This deletes the entire case and all its history from the local database, with no undo.

See [workspace behavior and checks](docs/ui-ux.md) for purchase, restart and historical review. Guided questions are read-only, not open-ended chat. The web app screens existing market evidence or a labeled example; live lookup is separate.

## Run the same negotiation from the CLI

Load `google/gemma-4-e4b` in LM Studio on localhost:1234. In one shell, from the repository root:

```bash
uv sync --locked
DB="$(mktemp -d)/round.sqlite3"
uv run python -m workflow --db "$DB" demo lease --sample-market
```

Every `demo` creates a **new synthetic case** with two confirmed versions. The first lease costs $23,400; the second costs $24,000 despite a $40 lower monthly payment. The optional inventory example demonstrates screening, not evidence for the synthetic vehicle. It never contacts CarEdge or attaches example prices.

1. Review the counter. Type `edit` to toggle the greeting and review again. Type `simulate` only to approve the exact displayed draft for one local scripted exchange. Alternatively, `save` stores a local draft without simulation and `stop` exits.
2. Check the pending reply against the source excerpts. Correct fields with `field=value` in cents, whole units, true/false or null. Type `confirm` only after checking the terms. The lease should show $620 monthly and $620 due, $22,320 scheduled cost, **$1,680 less** than v2. The recommendation is buyer review, not acceptance.
3. Verify the stored comparison with `uv run python -m workflow --db "$DB" run 1 --numbers-only`. This skips all inference. Substitute the actual thread ID if needed.

### Restart and refusal checks

```bash
uv run python -m workflow --db "$DB" demo purchase
# Type simulate, then stop at the proposed terms. Use the printed thread ID below.
uv run python -m workflow --db "$DB" run 2
# Review the pending reply, then confirm. Expect $30,500 OTD, down $1,995.
uv run python -m workflow --db "$DB" demo lease --reply firm
uv run python -m workflow --db "$DB" demo purchase --reply fixed-addons
```

For the last two cases type `simulate`, then `acknowledge`. Expect a walk-away recommendation on the firm over-limit lease and a $1,995 selling-price offset request on the purchase. Neither refusal creates v3. Use `save` or `stop` for the offset draft. Each simulation case has one scripted response.

`run THREAD` starts a **fresh review** of persisted state, never a replay of approval. A pending reply is re-extracted; unconfirmed edits do not survive exit. An existing manual case cannot simulate. The graph uses saved search evidence on the selected version only; use the market CLI for live retrieval. Use `--manual` before the subcommand to skip inference. Without a model the draft falls back to rules and reply terms need manual entry. See [workflow boundaries](docs/workflow.md).

## Ask the Negotiation Strategy Agent

Use an existing confirmed thread or start a temporary example. With Gemma loaded in LM Studio, run:

```bash
DB="$(mktemp -d)/strategy.sqlite3"
uv run python -m memory --db "$DB" start SUV "Dealer A" examples/lease.json >/dev/null
uv run python -m strategy --db "$DB" 1 --save
uv run python -m strategy --db "$DB" 1 --firm
uv run python -m memory --db "$DB" start Sedan "Dealer B" examples/purchase.json >/dev/null
uv run python -m strategy --db "$DB" 2
```

- The lease revision costs $600 more and exceeds the configured cash limit. Expect a counter requesting the same term and mileage with only the first payment due at signing. The private explanation is separate from the dealer draft. With `--save`, type `save` to store this decision and draft locally. Anything else cancels. Saving does **not** approve, send or simulate anything.
- `--firm` means **you** confirm the dealer refuses further changes. The same over-limit lease now calls for walking away, with no draft. The purchase calls for clarification of a $500 discrepancy. By default both are previews. Use `--rules-only` to skip inference.
- The argument is a thread ID. Only the latest confirmed quote in an open case is considered. Review pending replies first. A saved inventory search on that version is screened again locally. One store's listings are not independent offers. No new CarEdge search runs here.
- Python handles missing terms, cost changes and hard limits. For counters Gemma selects an allowed tactic and tone. Python assembles the message from reviewed wording and verified terms, not arbitrary generated prose. Invalid model output falls back to a labeled rules-based draft. No automatic acceptance or disclosure of budget amounts.

### Negotiation playbook: when a charge cannot be removed

The private explanation flags a **payment shift** when lower installments and higher upfront cash do not reduce scheduled lease cost. It flags a **discount offset** when the vehicle price drops, add-ons or fees rise, and itemized OTD does not fall. Changed lease terms or mileage trigger a request for comparable figures, not a verdict about dealer intent.

```bash
DB="$(mktemp -d)/playbook.sqlite3"
uv run python -m memory --db "$DB" start Sedan "Dealer B" examples/purchase-revised.json >/dev/null
uv run python -m strategy --db "$DB" 1
uv run python -m strategy --db "$DB" 1 --fixed addons
uv run python -m strategy --db "$DB" 1 --firm
```

Here a $1,000 discount and $1,995 in new add-ons raise OTD by $995. If the dealer refuses to remove **all** quoted add-ons but can negotiate price, use `--fixed addons` to request a $1,995 reduction instead. Use `--fixed fees` only for the entire confirmed fee amount. These inputs apply to the current request, not future versions. A missing or conflicting amount requires clarification. If the whole offer is final, use `--firm` instead: this example recommends waiting without a draft. A firm hard-limit breach calls for walking away. None of these previews sends a message.

## Review dealer text with Gemma 4 E4B

Run `uv sync --locked`. Load `google/gemma-4-e4b` in LM Studio on localhost:1234. Use one short synthetic or redacted offer per UTF-8 file (up to 4,000 characters). The database is unencrypted. These commands use an isolated temporary workspace; keep the same shell open.

```bash
DB="$(mktemp -d)/review.sqlite3"
uv run python -m deal --db "$DB" start SUV "Dealer A" SUV-1 lease examples/lease-initial.txt
uv run python -m deal --db "$DB" append 1 examples/lease-revised.txt
uv run python -m memory --db "$DB" show 1
```

Check the dealer, vehicle, proposed terms and excerpts. Type `confirm` for each lease to save versions 1 and 2. Expect $23,400 then $24,000 scheduled cost: monthly −$40, upfront +$2,000, total +$600. The $2,040 unitemized at signing isn't necessarily a down payment. `show` reads the saved sources and recalculates without the model.

```bash
uv run python -m deal --db "$DB" append 1 examples/lease-unclear.txt
uv run python -m deal --db "$DB" start Sedan "Dealer B" CAR-2 purchase examples/purchase-offer.txt
```

- Unclear lease: expect a question about the first payment and no scheduled total. Try `first_payment_included=true` as a synthetic buyer correction. The preview updates and shows **Buyer entry**. Type `cancel` to keep the two confirmed versions. Purchase: check for a $500 difference between $31,500 itemized and $32,000 quoted.
- Use integer **USD cents** for edits (e.g. `due_at_signing=265000`), whole months/miles, `true` or `false`. Clear a term with `field_name=null`. Missing values never carry forward. Empty input cancels. Even a partial quote needs explicit confirmation. Use `--manual` before the subcommand to skip inference; invalid model output also offers manual entry.
- `append` takes a thread ID. To review a pending dealer message already in SQLite use `reply THREAD_ID MESSAGE_ID` instead. Only confirm if it contains new terms. Confirmation resolves that message and appends the quote together. Neither command contacts a dealer. A new file review stores short source excerpts, not the entire file.
- Gemma receives numbered sentences, not case limits, tools or quote history. It proposes sentence IDs via prompt JSON with thinking requested off. Python checks supported phrases and units, detects conflicting values and runs the financial engine. This verifies a matching phrase, not every interpretation: check negations, eligibility and bundled fees yourself. Unknown wording may require manual entry. Use explicit dollar figures (including $0), tax treatment, annual miles, first-payment treatment, refundable deposits and other required costs. Use the structured finance inputs below for worksheets or financing.

## Local model benchmark (optional)

Start LM Studio on localhost port 1234 and load one chat model. Run `uv run python -m inference` from the repo root. To repeat one scenario run `uv run python -m inference --only hard_limit`. The CLI checks loaded instances, sends six sequential synthetic requests, and prints per-case grades, latency and token usage. Exit 1 means at least one model answer missed the rubric. Use `make check` for offline software tests. No OpenRouter calls, case data, real tool execution or automatic model loading.

This is a development set, not a safety certification. A successful tool probe only means the model requested the expected read tool with the right arguments. Contract amounts are matched against source strings before Python converts dollars to cents. Budget enforcement must stay in code regardless of model score.

### Compare thinking modes on Qwen3.5, Bonsai 27B and Gemma 4

```bash
uv run python -m inference --thinking off
uv run python -m inference --thinking on
uv run python -m inference --compare-thinking
uv run python -m inference --compare-thinking --prompt-json
```

Each comparison sends 12 sequential requests, alternating which mode goes first. Add `--only hard_limit` for a single pair. The default is 2,048 generated tokens per request; use `--max-tokens 4096` for a separately labeled budget experiment. The CLI defaults to thinking off for model IDs containing `qwen3.5` and leaves provider settings unchanged for Gemma and Bonsai. Use `--thinking default` to omit thinking flags even on Qwen. For Bonsai and Gemma, explicit controls require advertised `on` and `off` support. Explicit modes request `reasoning_effort` via the OpenAI-compatible API. Qwen3.5-family builds (including Bonsai with architecture `qwen3_5`) also receive the chat template flag. Treat the requested mode as unverified when usage disagrees.

**Two separate experiments:** native mode requests JSON-schema-constrained decoding; `--prompt-json` instead places the same schema in the system prompt and leaves decoding unconstrained. The tool-choice probe uses native tools in both. Compare on/off within a format: prompt lengths and constraints differ across formats.

A pass requires all scored fields to match. Usable means the answer reached field comparison after parsing, source checks and any required tool selection. Empty answers, token-limit truncation and other failures count against the full denominator. Mean total tokens already includes reasoning where reported; missing counts stay null. The CLI warns when usage doesn't corroborate the requested mode. It does not log reasoning text. These are single-run development checks; repeat with held-out examples before choosing an inference profile.

## Try it

With [uv](https://docs.astral.sh/uv/) installed, run from this directory:

```bash
uv sync --locked
uv run python -m finance examples/lease.json
uv run python -m finance examples/purchase.json
make check  # locked sync, compilation, formatting, lint, Pyright, pytest
```

The two synthetic lease offers show a $40 lower payment but $600 higher scheduled cost. The purchase has a $500 discrepancy. The CLI returns **USD cents**: 60000 means $600. Positive changes mean the new amount is higher. Differences are dealer minus calculated amounts.

## Compare inventory with the Market Intelligence Agent

```bash
uv run python -m market compare --demo --summary
uv run python -m market compare --demo --screen-only --summary
```

The labeled synthetic sample needs no CarEdge connection. Both commands should screen five listings down to two asking prices ($56,250–$57,400). The first also asks local Gemma which listing to inspect first and what to verify. The second runs without inference. Neither writes evidence.

For a live search, add `--trim "30 xDrive" --compare` to the example below. If no listings qualify, continue with confirmed quote terms only. See [screening rules and saved comparisons](docs/market-research.md#stage-8--market-intelligence).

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
- The CLI handles confirmed quotes. The workflow CLI uses the single-use approval APIs tested in [test_memory.py](tests/test_memory.py); it is not a live negotiation service.

## Finance CLI input contract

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
