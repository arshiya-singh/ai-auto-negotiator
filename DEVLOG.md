# Development journal

## Product definition — v0.1

- Chose Project 3B over a search-first 3A adaptation: the important decision occurs after a quote changes. Use 3A research only where it adds evidence.
- Buyer preferences belong to individual cases. Lease negotiation is the flagship workflow; purchase review shares the same state and approval loop.
- Start with text and a scripted dealer so the core loop can be evaluated without external writes. Prefer explicit unknowns over guessed lender terms.
- Prior discovery: CarEdge MCP listed 14 tools, including purchase financing but no dedicated lease calculator. No end-to-end integration validated. The Voss-inspired skill is a reference, not installed or copied. Its calculator defaults are not lender evidence.
- Prompt record (user): “yes, let's move into the product definition”. AI-assisted work: translated the preceding discussion into a draft PRD, test scenarios and demo plan. No implementation tests run.
- Next decision: confirm text-first demo scope, then build the two-quote lease example and verify its calculations before integrating external tools.

## Interface decision — hybrid workspace

- Buyer selected option C: a deal workspace alongside context-aware chat. Start with quote evaluation, then a simulated reply and a comparison of revisions.
- Next: define agent routing and shared case state around the two-quote example. No live dealer contact.

## Architecture decision — deterministic work stays in code

- Buyer confirmed that predefined calculations do not need an agent. Use Python for financial results, constraint checks and routing. Use models selectively for interpretation, evidence selection and strategy.
- First test: compare two confirmed lease offers without an LLM or network access.

## Data model — negotiation memory

- Separate a shopping case from dealer/vehicle/transaction threads. Confirmed quotes are immutable versions; what-if calculations never mutate them.
- Keep durable financial facts in SQLite and workflow progress in LangGraph. Approval belongs to one draft revision, not a chat session.
- Design only. Next: validate the quote payload and two-offer calculation with synthetic tests.

## Case structure — objective first

- Buyer chose one case per shopping goal. Support several makes and models without duplicating preferences or merging negotiations.

## Workflow design — conditional routing

- Split quote review and approval into two linked Mermaid diagrams. Numeric comparisons bypass all model calls; another negotiation round requires a new reply or buyer request.

## Milestone 1 — local financial engine

- Prompt: “let's start with the first milestone then”. Built the Python environment with uv, Pydantic inputs, Decimal financial tools, CLI and pytest cases.
- Data: synthetic offers from the PRD and acceptance scenarios. No live data or model calls. Confirmed the $600 lease increase and $500 purchase discrepancy.
- Key distinction: a missing residual blocks the worksheet check, not the scheduled cash cost. Missing first-payment inclusion blocks that cost instead.
- Verification: 26 automated cases passed locally with Python 3.12. These are financial tests, not the end-to-end agent evaluation. Next: persist confirmed quote versions per thread.

## Validation follow-up

- The zero-interest test passed at runtime but supplied a string where a Decimal was declared. Fixed the input, optional field checks and result types. Added Pyright to the local `make check` gate. Verified 0 type errors and 26 passing tests.

## Milestone 2 — data and memory

- Prompt: “Incredible. Let's move onto the next milestone”. Added SQLite history using the standard library instead of an ORM: a local buyer needs explicit transactions and foreign keys, not a server or search index.
- Preserved case limits, dealer-specific quote versions, evidence and decision history. A review is session-only. Two sessions cannot advance one draft twice. A failed write rolls back both simulated messages.
- Iteration: added a multi-dealer CLI and prevented a reviewed rejection from reviving an outdated decision. Fixed type narrowing and a default argument flagged by validation.
- Validation: make check passed (44 tests, including 18 memory cases). Ran start, add, list, show and append in separate processes against a temporary database. Appending dealer A's third version left dealer B at one. No real quotes, network calls or messages used.

## Lease refinement — cash due at signing

- Buyer asked why the first payment and initial cash due matched. Kept SUV-1 unchanged and added an optional itemization, reconciliation and checks for overlapping capitalized fees. The revised SUV-1 quote leaves $2,040 unexplained, not necessarily a down payment.
- Added synthetic cases for no cash due, zero down with fees, combined deposits, inconsistent amounts and partial disclosures.

## Milestone 3 — read-only inventory research

- Prompt: “Let's resume the work. Point out any manual tests that you need from me. After I confirm that it's validated, then commit and push.”
- Integrated the Python MCP SDK with inventory_search and vehicle_get. No dealer-contact tools. Verified both tools with public BMW listings around sample ZIP 95113. A provider freshness label can differ from the age of a listing, so show both.
- Offline contract tests use synthetic responses. Live smoke test used a temporary SQLite database: a snapshot saved to v2 stayed off v1, and the original $600 lease cost delta did not change. No live responses stored in Git.
- Purchase fee estimates, lender lease programs and automatic comparable selection are outside this milestone.

## Manual test 3 — dealer website versus inventory coverage

- A buyer-provided Atlanta-area listing returned not_found both with and without the store slug. The separate NHTSA decoder identified a 2027 IONIQ 5 SEL. Added specs_only without treating the VIN as pricing evidence; labeled the optional slug and accepted multi-word model arguments. Verified 71 automated tests and the live fallback. The buyer confirmed manual tests 3–5 passed: VIN lookup, quote-specific evidence storage and invalid-input handling.

## References

- Gen Academy Week 3 Project Handout (Dec 2026), pp. 3–4 and 7–10. Submit Google Doc (overview, datasets, prompts, iterations, learnings), demo ≤5 minutes and GitHub link.
- [CarEdge feature matrix](https://caredge.com/pricing#feature-matrix) — purchase vs. lease coverage.
- [CarEdge MCP](https://mcp.caredge.com/) — research interface and permissions.
- [Car Lease Negotiator](https://github.com/assafkip/car-lease-negotiator) — negotiation and calculation reference. Verify license and attribution before reusing code.

For each build iteration record the prompt, data source, change, test result, failure and lesson. Redact real buyer and dealer information.
