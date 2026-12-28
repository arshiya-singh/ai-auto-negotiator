# Agent architecture — Week 3 design

**Rule:** If the inputs and rules determine the answer, use code. If the answer depends on an unresolved fact, ask for it. Use a model only when interpreting language, choosing evidence or planning a response requires judgment.

## Three specialist roles, not three mandatory calls

| Specialist | Judgment | Skip when |
|---|---|---|
| Deal reviewer | Interpret ambiguous dealer wording and cite the source phrase for each proposed field. | The buyer enters structured terms or asks about an already confirmed quote. |
| Market researcher | Choose defensible comparables and explain material differences. | No market claim is needed. A direct inventory lookup is just a read tool. |
| Negotiation strategist | Choose among allowed moves and draft a response grounded in evidence, using the negotiation playbook as guidance. | The buyer only wants a calculation, comparison or saved fact. |

LangGraph coordinates these roles with ordinary conditional edges, not a supervisor model. No separate calculator, memory, approval or message-sending agent.

## Stage 9 implementation

The three specialists are independently callable. The strategy CLI reads the latest confirmed version, recalculates costs and screens the latest saved inventory search on that version. It labels one-store evidence separately. No listing is a competing quote. It does not run a new search, send dealer text to the strategist or pass the buyer's numeric limits to the model.

The strategy policy selects clarification, a bounded counter, waiting, walking away or final buyer review. Only a counter with multiple eligible tactics needs a model call. Gemma selects a tactic key and tone; Python renders the dealer message from approved clauses. Preview is read-only. An explicit save records the decision and optional draft atomically after rechecking context. The [Stage 10 workflow](workflow.md) uses a separate, explicit simulation event. The market node screens saved searches; live lookup remains a standalone read tool. The local graph does not issue external writes.

## Stage 11: one buyer, one workspace

The [web server](../web/server.py) serializes commands on one worker that owns SQLite. [Workspace](../web/__init__.py) owns the selection, unconfirmed intake and current LangGraph run. The browser submits an event, not a new message body, computed total or approval flag. A rotating view token rejects stale forms and older tabs; a separate graph gate binds the event to the displayed review. Neither replaces the database checks at write time.

A thread switch requested during inference is queued in the browser. It does not render the late result under the new selection. Reload reads durable history and discards the old gate. These protections are for a local single-user app, not authentication.

## Execution path

See the [workflow diagrams](workflow.md) for conditional routes, buyer pauses and the simulator loop.

1. Load the [case, negotiation thread and quote version](data-model.md) from SQLite. Keep hypothetical inputs separate.
2. Accept structured terms directly or route free text to the reviewer. Validate ranges, units, fee inclusion and conflicts in code. Ask for confirmation before saving a new version.
3. Run supported calculations and compare versions in Python. Missing prerequisites block only the affected result. A numeric request ends here.
4. If market evidence is necessary, use read-only CarEdge tools. Retry a transient failure once; otherwise proceed without a market claim. Listings cannot establish a lender's base money factor.
5. Code excludes prohibited actions, including recommending acceptance above a hard limit. For advice, pass allowed moves, verified facts and unresolved questions to the strategist. Validate the response before display. Keep private limits out of the message draft.
6. Pause for buyer review. Only an explicit approval matching the current dealer, latest quote and unchanged draft may advance the local simulator once. Persist the reply in that thread and return to intake. No live dealer writes.

## Calculation contract

Use decimal amounts, explicit tax treatment and a documented rounding policy. Return the amount, unit, input sources and formula, or a list of missing/conflicting inputs. Never ask a model to fill a numeric gap. Store unrounded intermediate amounts and round displayed currency to cents.

For equal monthly installments, with no additional charges or refundable deposits:

    scheduled cost = due at signing + (term − payments included at signing) × monthly payment

Count each additional required nonrefundable fee once. Separate refundable amounts. Do not use this simplified formula when payment schedules differ.

## First implementation test — no model, network or database

For two comparable 36-month leases with the first payment included at signing:

- Original: $650 + 35 × $650 = $23,400.
- Revised: $2,650 + 35 × $610 = $24,000.
- Expected: monthly payment falls $40; scheduled cost rises $600.
- If first-payment inclusion is unknown, return a clarification request, not a number.
- If annual mileage changes, show the cash flows but suppress an equivalent-deal ranking.

Only “How should I respond?” needs the strategist here. See [acceptance scenarios](evaluation.md).
