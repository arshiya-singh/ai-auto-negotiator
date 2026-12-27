# Product requirements v0.1 — AI Auto Negotiator

**Proposed Week 3 scope:** lease-first, not lease-only. A shopper can start with an offer from any dealer. The app does not require a marketplace search or a particular make, budget or negotiation style.

## One-liner

My agent helps US car shoppers evaluate and negotiate a dealer quote in a web app instead of reconciling worksheets and email threads by hand, using six tools to check terms, compare revisions and draft the next move, pausing for buyer approval before outreach, with a target of completing a two-round decision in under 10 minutes in at least 8 of 10 test cases.

**Shopping case decision:** Organize cases around a buyer’s goal, not a make or model. Buyers can add alternatives without re-entering shared constraints. The MVP displays one negotiation thread at a time.

## Who needs it and why

A dealer says “I got your payment down by $40.” The shopper needs to know whether the dealer lowered the price, increased cash due today, reduced mileage or changed the term. A monthly payment alone cannot answer that question.

- **Lease shopper:** Wants to compare offers on equal terms without knowing every finance term. The first useful result may be one precise question, not a counteroffer.
- **Purchase shopper:** Wants to know whether a discount survives taxes, fees and add-ons. Compare itemized out-the-door (OTD) totals for new or used vehicles before trade-in or financing.
- **Returning negotiator:** Wants to resume a dealer thread, see the previous terms and choose whether to counter, wait or stop.

Personal preferences are case inputs. Keep hard limits (including maximum cash due at signing) separate from flexible preferences and from numbers the buyer explicitly authorizes for disclosure.

## What the buyer sees

**Interface decision:** A [hybrid workspace](ui-ux.md) pairs the offer breakdown with a conversation about the selected dealer and quote. Both views share confirmed terms; hypothetical questions never overwrite a real offer.

1. **Start a case.** Paste quote text or enter structured terms. Pick lease or purchase, enter location, priorities and limits, and confirm ambiguous numbers. A listing URL or a scanned PDF alone is not enough for v0.1.
2. **Review the offer.** See the biggest issue first, then a breakdown of confirmed terms, calculated amounts and missing evidence. Each value points to a source quote, buyer entry, dated market result or formula.
3. **Choose the next move.** Get one recommendation, its supporting evidence, and an editable draft if appropriate. The buyer can approve for simulation, edit, reject or pause.
4. **Review a reply.** Paste a revised offer or use a simulated reply. See a before/after table with changed costs and conditions. Reassess the next move without overwriting the original.
5. **Resume or close.** Reopen the same case after restart, mark it closed or delete it. No automatic acceptance, even if every target is met.

### Example: a lower payment that costs more

Same vehicle, 36 months, 10,000 miles/year, tax included. Both upfront amounts include the first payment. No refundable deposits or other required charges in this example.

| | Original | Revised |
|---|---:|---:|
| Monthly payment | $650 | $610 |
| Due at signing | $650 | $2,650 |
| Scheduled cost | $23,400 | $24,000 |
| Effective monthly cost | $650.00 | $666.67 |

**Recommendation:** Counter. The revised offer costs $600 more. The first payment is already included, so count only 35 more payments.

**Draft:** “Thanks for revising the offer. What monthly payment can you offer with the same 36 months and 10,000 miles per year, and only the first payment due at signing?”

## Agent framework and decision rules

The orchestrator keeps one case per shopping decision and separate threads per dealer. The [orchestrator uses deterministic routing](agent-architecture.md) and skips model calls for structured calculations and comparisons. Three specialists are available when judgment is needed: **deal reviewer** extracts and reconciles terms, **market researcher** checks relevant listings when needed, and **negotiation strategist** selects the next move and drafts the message. Deterministic code handles arithmetic, hard constraints and approval checks.

| Tool | Permission and purpose |
|---|---|
| extract_terms | Read quote text into fields with source excerpts; flag conflicts. |
| search_comparables | Read CarEdge MCP listings by ZIP and vehicle; do not send buyer limits or quotes. |
| calculate_deal | Compute lease or purchase totals with decimal arithmetic and explicit assumptions. |
| compare_offers | Compute changes and flag mismatched terms, fees or eligibility. |
| get_thread | Read the selected dealer's prior quotes, drafts and decisions. |
| simulate_reply | After approval only, advance the local scripted dealer scenario. No external contact. |

**Routing priority:**

1. Conflicting or missing decision-critical terms → ask for clarification. If disclosed cash flows suffice, report that comparison even if the money factor is missing.
2. Material changes to term, mileage, taxes, rebates or vehicle → show the changes and request matched terms before ranking. Do not assume omitted fields stayed the same.
3. Need price evidence → research comparable listings; label asking prices as asking prices, not completed deals or lender programs.
4. Hard constraint breached → counter if the gap can be addressed, otherwise recommend walking away. Never recommend proceeding above a hard limit.
5. Otherwise → counter on a documented issue, wait for requested information, or recommend final human review if the terms meet the buyer's goals. Stop after each draft; a new reply starts another review.

**State:** SQLite stores case preferences, dealer IDs, versioned quotes, field sources, prior decisions and draft approval status across sessions until deletion. A local case save is disclosed at creation. Approval is bound to the exact draft, dealer and quote version; edits or new quotes void it. Keep simulation separate from real cases.

**Safety:** No live messaging in v0.1. No deposits, credit applications, signatures, purchases, fabricated offers or disclosure of private limits. Treat dealer text as data, not instructions. Never let a simulator see private strategy. Avoid saving raw personal documents or sensitive identifiers.

**Recovery:** Retry transient research failures once, then continue with available evidence and a visible warning. If extraction fails, allow manual correction. If arithmetic cannot be reconciled, show the discrepancy and ask for an itemized worksheet. Never invent missing inputs.

## Financial requirements

- Lease: show scheduled cash cost and effective monthly cost. Count each payment once, identify refundable deposits separately and include known mandatory nonrefundable charges once. Label conditional end-of-lease costs separately. If first-payment treatment is unknown, ask rather than silently assume.
- Where supported, calculate implied money factor from base payment, adjusted cap cost, residual dollars and term under the standard rent-charge formula. Never use a tax-inclusive payment as a base payment. Do not infer a markup without a verified matching lender program, date, region, vehicle, mileage, term and qualifying tier.
- Purchase: reconcile selling price, itemized add-ons, taxes, mandatory fees and applicable discounts. Avoid subtracting credits already included in the price. Flag unexplained differences from the quoted total. Use supplied taxes, not a universal tax rate.
- Use observed, derived, estimated and missing labels. No generic “good deal” score based only on MSRP or monthly payment.

## Scope boundary

**Required:** One complete lease negotiation loop, basic purchase OTD review and counteroffer using the same loop, optional listing research with a fixture fallback, local persistence, approval and visible error recovery.

**Next:** PDF/OCR intake, side-by-side dealer dashboard, live approved email, verified lender program feeds, trade-ins, financing and buy-vs-lease analysis. Voice, autonomous outreach and a marketplace are not Week 3 requirements.

**Product hypothesis:** Buyers benefit from knowing which terms changed and what to ask next, even without private lender data. This is not a claim that no competing AI lease product exists.
