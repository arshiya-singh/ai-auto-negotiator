# Data model and negotiation memory — v0.1

Design for the local, single-buyer MVP. SQLite is the source of truth. Chat explains the records; it does not replace them.

## Milestone 2 implementation

[Store](../memory/__init__.py) uses Python's built-in sqlite3 and a [versioned schema](../memory/schema.sql). One local session per workspace; call select_thread when changing the active thread. A Review is session-only. Only an explicit approve_simulation call records consumption and a caller-supplied scripted exchange atomically. It cannot contact anyone. A pending reply must be reviewed before another simulation. The storage layer expects already redacted, privacy-checked text.

The tables below describe the target model. Currently vehicle identity uses a case-local vehicle ID and optional description. Financial payloads use the Milestone 1 models. Reports are recomputed under current limits, not historical policy snapshots. A separate approval row records consumption, not reusable pending authorization. Stage 7 adds local text extraction and review via `python -m deal`. Unconfirmed fields live in memory. Confirmation stores field excerpts or buyer-entry labels with a single version; a pending reply is resolved in the same transaction. The CLI checks the originating thread, policy revision and quote count before appending. Stage 10 uses session-only LangGraph checkpoints, draft review and a single approved simulated response per demo. A restart rebuilds a run from SQLite rather than restoring an authorization. Unconfirmed edits are not durable.

## What belongs together?

A **case** is one shopping decision, e.g. “Replace my SUV.” A **thread** tracks one dealer, one vehicle and one transaction type within that case. A **quote** is one confirmed snapshot of that offer, not a running total or a chat message.

Dealer A offering a lease and a purchase on the same VIN creates two threads. Two successive lease proposals for that VIN create two quote versions in the lease thread. Different terms (36 vs 48 months) stay visible as revisions, but cannot be ranked as equivalent.

A buyer can start with one model or add different makes and models to the same objective. For example, an X3 lease and a GLC lease share the SUV budget but have independent quote histories. Comparing alternatives across models is not the same as measuring a price concession on one vehicle.

## Persistent records

Each record has an ID and a UTC creation time. References are SQLite foreign keys. Enable foreign keys on every connection. Scope records to their parent; never look up a quote by version number alone.

| Record | Parent and key fields | Responsibility |
|---|---|---|
| Case | label, status (open/paused/closed), mode (manual/simulation), location, preferences, private limits, policy revision | Keep buyer goals separate from dealer-facing content. Increment policy revision when limits change. |
| Dealer | case ID, display name, optional external ID | Local identity; names need not be unique. |
| Vehicle | case ID, VIN if known, year, make, model, trim, stock reference | Use a local ID even without a VIN. Never merge cars based on model alone. |
| Thread | case ID, dealer ID, vehicle ID, lease/purchase | Unique by these four fields. Dealer and vehicle must belong to this case. |
| Message | thread ID, author, origin, redacted text, optional reply-to ID | Preserve inbound replies, buyer questions and approved simulated messages independently of confirmed terms. |
| Quote | thread ID, version, source message ID if any, kind (proposal/correction), confirmed terms, field sources | Unique (thread ID, version). Immutable after confirmation. Corrections append a new version. |
| Evidence | thread ID, quote ID, source, retrieved time, applicability, minimal facts | Preserve which listing or program supported a claim at the time. A listing is not a lender buy rate. |
| Decision | quote ID, policy revision, evidence IDs, action, buyer-facing explanation, calculation inputs and formula version | Preserve the basis of a past recommendation. New evidence or limits require reassessment. |
| Draft | decision ID, revision, exact text, status | Edits create a new revision and supersede the old one. Private strategy is not part of the text. |
| Approval | exact draft ID, review time, status, consumption time | At most one successful simulated action per draft. Dealer and quote follow from the draft's parent chain. |

The case owns all these records. Enforce same-case and same-thread references with composite keys or transactional checks. Closing retains history; deletion removes dependent records and checkpoints. Do not persist credentials, credit applications or raw personal documents.

## Quote terms

Use validated lease and purchase payloads with a schema version. Keep identities and relationships relational; store the variable terms and field-level evidence as typed JSON validated by Python before writing.

- **Both:** currency (USD), MSRP, selling price, taxes, fees, add-ons, incentives and eligibility. Each item records its amount, whether already included, and treatment (upfront, financed, recurring, refundable or end-of-term).
- **Lease:** term months, miles/year, payment, tax inclusion, due at signing, number of installments included at signing, adjusted cap cost, residual dollars or percentage with basis, quoted money factor and lender. Keep a verified base rate separate.
- **Purchase:** quoted out-the-door total and itemization before trade-in or financing. Reconcile against calculated OTD; never overwrite the dealer's number.
- **Units:** integer cents for quoted dollars, integer months and miles, decimal strings for rates (e.g. "0.00200"). Use Decimal for calculations. Keep precision until the documented rounding step.
- **Missing ≠ zero:** unknown is null, an explicit zero is 0. Do not carry omitted terms forward unless confirmed. Each field can cite a buyer entry or message excerpt. Estimates and derived values stay separate from quoted facts.

## Worked case: did the lower payment save money?

Same thread, 36 months, 10,000 miles/year, tax included, one installment included at signing, no other charges or deposits.

| Version | Payment | Due at signing | Derived scheduled cost |
|---|---:|---:|---:|
| 1 | $650 | $650 | $650 + 35 × $650 = $23,400 |
| 2 | $610 | $2,650 | $2,650 + 35 × $610 = $24,000 |

The comparison reads both versions, not chat history. The buyer pays $600 more. If the second quote omits whether the first installment is included, show an unresolved field instead of that conclusion.

## Runtime state versus memory

- **Workspace:** selected case, thread and quote IDs. Chat and offer panels use the same selection. A historical view cannot approve a draft.
- **LangGraph run:** run ID, originating thread and quote IDs, policy revision, pending extracted terms, missing fields, tool results, retry count and next step. Late results stay in the originating thread. Mark stale results historical rather than applying them to newer terms.
- **What-if:** calculations run on a temporary copy. Asking about 12,000 miles never revises a 10,000-mile offer.
- **Resume:** reload confirmed records and saved drafts. A checkpoint is a position in the workflow, not permission to act. Never replay an approval on restart.

## Approval invariant

Only an open simulation case may advance the scripted dealer. Check the active thread, latest confirmed quote, unchanged draft revision and current policy revision on explicit approval. Switching dealers, editing a draft, changing limits or receiving a new offer invalidates pending authorization. Block simulation while a new offer awaits confirmation.

In one SQLite transaction, recheck the conditions, consume approval once, and append the scripted interaction with a unique approval reference. Roll back together on failure. A repeated click must not create another reply. The simulator receives only the approved text and its own scenario, not buyer limits.

## First persistence tests

1. Two dealers both have version 1. Revising one leaves the other untouched.
2. A purchase and lease for the same car never become each other's prior version.
3. An omitted installment count blocks the total; explicit zero is valid.
4. A hypothetical mileage change leaves confirmed terms and version count intact.
5. An edit, new quote or changed budget blocks stale approval. Double-clicking produces one reply.
6. Restart restores history without an action. Deleting a case removes only its records.

See [functional requirements](functional-requirements.md) and [agent architecture](agent-architecture.md).
