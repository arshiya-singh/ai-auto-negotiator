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

## Stage 6.5 — LM Studio baseline

- User started Qwen3.5 9B on an M1 Pro with 16 GB. Tested the loaded 4-bit model locally at 8,192 context, one synthetic request at a time. No cloud calls. An HTTP 200 could contain an empty final answer; turned off thinking for these short Qwen probes.
- Initial development probes: 2/6. The model supplied dollar amounts as cents and selected a number from an embedded instruction. Revised extraction to require literal money strings, convert with Decimal and check explicit term evidence. Clarified decision labels and delimited untrusted data.
- Revised run: 5/6. The hard-limit case returned counter despite recognizing over_limit and an inflexible dealer. A separate rerun reproduced that result. Keep constraints deterministic; do not automatically act on generated recommendations. These same examples were used for iteration, not held-out assessment.

## Stage 6.5 — paired Qwen thinking experiment

- Buyer asked whether disabling thinking explained the walk-away failure. Same Qwen3.5 9B 4-bit MLX instance, 8,192 context, temperature 0, 2,048 generated-token cap. One paired run per scenario and format, alternating mode order. LM Studio reported zero reasoning tokens off and positive counts on for every probe. No real tools executed or cloud requests made.

| Format | Thinking | Pass | Usable | Empty | Truncated | Mean seconds | Mean total tokens |
|---|---|---|---|---|---|---|---|
| Native schema | Off | 5/6 | 6 | 0 | 0 | 1.96 | 211.33 |
| Native schema | On | 1/6 | 1 | 5 | 0 | 2.23 | 219 |
| Prompt schema | Off | 5/6 | 5 | 0 | 0 | 2.50 | 362.83 |
| Prompt schema | On | 2/6 | 2 | 0 | 4 | 47.79 | 1893.33 |

- Native + off missed the hard-limit action. Native + on only returned a usable tool call. Prompt + off failed validation on missing terms. Prompt + on truncated on all three extraction cases and cost change; tool choice and hard limit passed.
- On hard limit, both prompt-schema variants passed (1.67 s off, 35.83 s on). No evidence that thinking was necessary. Output delivery and semantic correctness are different; one run on development examples cannot establish model superiority. Keep hard limits in code. No 4,096-token run yet.

## Stage 6.5 — Gemma 4 E4B Instruct

- LM Studio reported a 4-bit MLX build, 8,192 loaded context and thinking default on. Kept provider defaults for the first two runs, then requested off. Six synthetic development probes per run, temperature 0, 2,048 generated-token cap. Default is not forced on: native schema reported zero reasoning tokens for all five non-tool cases. All off requests reported zero. Separate paired tool check: both passed (0 vs 175 reported reasoning tokens).

| Format | Mode | Pass | Mean seconds | Mean total tokens |
|---|---|---|---|---|
| Native schema | Default | 3/6 | 3.63 | 200 |
| Prompt schema | Default | 6/6 | 14.17 | 703 |
| Native schema | Off | 4/6 | 1.41 | 168.33 |
| Prompt schema | Off | 6/6 | 1.51 | 316.83 |

- Native schema misclassified first-payment inclusion on missing terms and missed the hard-limit action in both modes. Default also misclassified first-payment inclusion on the untrusted-text probe. All responses usable. Prompt schema with thinking off is a candidate, not a final selection. Timing includes warm-up and run-order effects; validate on unseen cases.

## Stage 6.5 — Bonsai 27B and local model comparison

- LM Studio reported `prism-ml/bonsai-27b`, MLX 2-bit, 8,192 loaded context, architecture `qwen3_5`, provider default thinking on. Use architecture metadata for explicit modes without changing the provider default. Ran 18 sequential synthetic probes at temperature 0 and 2,048 generated tokens per request.
- Native default: 1/6 (7.59 s mean); only the tool call produced a usable answer. Native off: 3/6 (4.67 s), all usable; two first-payment inclusion errors and the wrong hard-limit action. Prompt schema off: 6/6 (5.87 s, 360.67 total tokens per request on average). All off responses reported zero reasoning tokens. No default-thinking prompt-schema run.
- Same prompt schema, thinking off: Gemma 6/6 at 1.51 s, Qwen 5/6 at 2.50 s, Bonsai 6/6 at 5.87 s. Try Gemma first on held-out cases. These timings are single runs and do not isolate model size, quantization or warm-up effects. No provider charges, real dealer actions or private quotes.

## Stage 6.5 — acceptance rerun

- Confirmed Gemma 4 E4B was the only loaded model. `uv run --locked python -m inference --model google/gemma-4-e4b --thinking off --prompt-json` reproduced 6/6 passes on the same development probes (1.87 s mean, 316.83 mean total tokens, zero reported reasoning tokens). No held-out accuracy claim. Use this profile as the initial Stage 7 candidate.
- `make check` passed all 89 offline tests with no type or lint issues. The buyer confirmed all three manual checks passed: the full Gemma benchmark, the isolated hard-limit probe and `make check`.

## Stage 7 — Deal Intelligence reviewer (accepted)

- Prompt: “We're ready to begin Stage 7 — Deal Intelligence Agent.” Prioritize the Dec 29 end-to-end workflow. Implemented the first specialist as a reusable Python module and local CLI. The buyer checks proposed fields and calculations before any quote is saved. No cloud inference, dealer contact, or private data used.
- Data: four synthetic text offers in `examples/`, plus development variations with conflicting terms, embedded instructions, bundled taxes, explicit payment exclusion and cents. Gemma 4 E4B via LM Studio, thinking requested off, prompt JSON. The model identifies supporting sentences rather than generating numbers. Python checks field-specific phrases, converts units, computes comparisons and enforces the write boundary. Corrections use buyer attribution. A pending reply resolves only on a successful append.
- Iteration: the initial prompt produced fenced JSON and confused tax inclusion with first-payment inclusion. Explicit JSON-only instructions and narrower citation guidance fixed the four main examples. A later attempt to improve exclusions regressed both full leases, so reverted it. Gemma still missed “not including the first payment” on a 39-month example; the CLI flagged a possible uncited term for manual review, not a guessed boolean. The purchase variation revealed a double-count risk: when inclusion language appears, withhold component amounts for verification.
- Verification: `make check` passed 118 offline tests (29 new), including stale-policy and stale-version rejection, rollback, manual recovery, citations and correction. Live CLI against isolated temporary SQLite: $23,400 → $24,000 despite −$40/month, unknown first payment blocked cost, correction then cancellation preserved two versions, and $500 purchase discrepancy flagged. These are development runs, not held-out evaluation or end-to-end multi-agent success rates.
- Buyer confirmed all five manual checks passed: initial lease, revision, correction and cancellation, purchase discrepancy and regression suite.
- Next: connect the reviewer to orchestration, selective market research and bounded strategy, then validate the approval → simulated reply → review loop. Keep the demo and evaluation separate.

## Stage 8 — Market Intelligence (accepted)

- Prompt: “yes, commit and push stage 7 and then begin stage 8”. Reused CarEdge search, the existing one-retry policy, quote-scoped snapshots and Gemma with thinking requested off. A lazy local adapter now serves both reviewers. Only call Gemma for a choice among multiple screened listings.
- The explicit five-row synthetic sample screened to two asks ($56,250–$57,400). Gemma picked #2 and flagged mileage for verification. No model call in screening-only mode. Use the same range regardless of the model's pick. Never silently replace a failed search with demo data.
- Live public-filter smoke test: CarEdge marked five results fresh but listing timestamps were ten days old. All were excluded under the local seven-day rule. A temporary SQLite round trip reproduced the exclusions and preserved the confirmed quote and financial report. No live responses stored in Git. Rechecked Stage 7 extraction after sharing the adapter.
- `make check`: 148 offline tests passed, including 30 new cases. Model selection tested live on synthetic listings; the live CarEdge run exercised the no-match-after-screening path, not a live nomination.
- Buyer questioned excluding provider-fresh listings after seven days. Widened the local window to 14 days, with a verification reminder at 7–13 days. This is not a verified CarEdge cutoff. Repeating the live search retained four ten-day-old BMW listings ($57,250–$57,645) from one dealer, excluded one in transit and produced a Gemma nomination with a drivetrain check. Updated the synthetic demo to exercise both thresholds. `make check` passed 152 tests.
- Buyer accepted Stage 8 and confirmed the live BMW comparison and `make check`. All qualifying vehicles came from one store; these are not independent competing offers.
- Next: pass screened evidence or an explicit quote-only result to the negotiation strategist. The specialist modules are not yet a complete orchestrated workflow.

## Stage 9 — Negotiation Strategy (accepted)

- Prompt context: proceed to the negotiation strategist after accepting Stage 8. Use confirmed terms and distinguish one store's inventory from competing offers. Keep private analysis separate from any dealer draft.
- Implemented bounded planning: code handles firm refusals, constraints, missing terms, unmatched offers and discrepancies. Gemma selects a tactic and tone for eligible counters. Render only predefined clauses populated with verified terms. Invalid tactics and free-form model text cannot become dealer messages. Explicit local save rechecks quote, policy, evidence, messages and decision state; no approval is granted.
- Data: synthetic lease and purchase examples, an add-on revision, synthetic inventory and temporary SQLite. Live Gemma selected matching upfront terms after a $600 lease cost increase, and removal of optional add-ons when a $1,000 discount was offset by $1,995 in add-ons. A firm limit breach produced walk_away without a draft. The $500 OTD discrepancy produced a clarification. Confirmed one saved decision and draft with no outgoing message.
- Validation: 180 offline tests passed, including 28 new strategy cases. The buyer confirmed Stage 9 manual validation passed. These are development checks, not the final end-to-end evaluation. Next: orchestrate the specialists, pause for buyer review and route a simulated reply back to intake.

## Stage 9.5 — Negotiation playbook (accepted)

- Buyer requested analysis of [IdentityCop's car negotiation skill](https://github.com/IdentityCop/car-negotiation-skill/tree/66a30c6b23715244592746df96bc75d5f5b5a4fd) and agreed to a focused adaptation. Used the payment-framing and price-offset concepts as references, not the external prompts or email automation. No skill installation.
- Private explanations now name observed cost patterns and quantify changes without attributing intent. Only confirmed, comparable totals support a pattern. The buyer distinguishes refusal to remove an entire purchase charge from an overall firm offer. Code requests a selling-price offset for the former and never repeats a removal request. Synthetic inventory cannot support a market claim.
- Tested synthetic lease and purchase revisions in temporary SQLite. Local Gemma selected match_upfront and remove_addons. The $1,995 add-on offset and $600 fee offset used confirmed amounts without inference; a firm higher-cost purchase without a hard limit produced wait and no draft. `make check` passed 187 offline tests. Buyer confirmed all five manual acceptance checks passed. Next: Stage 10 orchestration and simulated follow-up.

## Stage 10 — LangGraph negotiation loop (accepted)

- Buyer confirmed Stage 9.5 validation. Continued the request to prioritize an end-to-end workflow: conditional market screening, bounded strategy, an interrupt for draft review, a single-use simulated exchange, deal extraction, a separate confirmation interrupt and a new financial comparison. Local LangGraph 1.3.6 checkpoints stay in memory with tracing disabled. SQLite holds durable facts, not permission to resume a write.
- Initial resume failed because a tuple of evidence IDs came back as a list. Normalized the checkpoint representation before comparison rather than bypassing the stale-context guard. Isolated extraction from interrupts to avoid repeat inference on buyer edits.
- Synthetic demos plus live local Gemma: matching upfront terms lowered scheduled cost by $1,680 to $22,320; purchase OTD fell $1,995 to $30,500. Stopped and resumed a pending purchase in a separate process. A firm refusal triggered walk-away; fixed add-ons triggered a price-offset request. Four one-time approvals, no duplicate exchanges or synthetic evidence attached. The inventory demo was labeled and separate from real price evidence.
- `make check` passed 209 offline tests, including 22 graph checks. Buyer confirmed Stage 10 manual acceptance passed. These development scenarios are not a held-out success rate. Next: use the same graph and review events for the buyer workspace.

## Stage 11 — Buyer-facing web application (accepted)

- Prompt: finish the hybrid buyer workspace on top of Stage 10. Built a local Starlette/Uvicorn app with no frontend build. The browser displays financial reports and submits review events. SQLite and LangGraph remain responsible for durable history and approval checks. Manual alternatives share case limits but start their own history.
- Kept guided questions read-only and dealer drafts separate from private advice. The app distinguishes unknown values from zero, marks unverifiable comparisons and shows which inventory needs availability checks. No live dealer or market calls from the app.
- Iteration: a failed intake correction could overwrite the original citation on retry. Now validate a copy. Browser switching queues the selection and suppresses a late response. A deliberate second-tab approval returned HTTP 409 with no exchange recorded.
- Buyer feedback: add case deletion. Grouped dealer threads under their case, with explicit confirmation of all affected vehicles and a transactional check of the reviewed thread IDs and version counts.
- Validation: `make check` passed 228 offline tests, including 19 new HTTP cases. Ran JavaScript syntax checks and temporary Playwright scripts in Chrome with local Gemma, synthetic offers and isolated SQLite. Verified desktop and phone-width flows, quote correction, pending reply recovery, both refusals and manual alternatives. Simulated results: $22,320 lease and $30,500 purchase. Development checks only, not held-out evaluation or real savings.
- Buyer confirmed all Stage 11 manual acceptance checks, including case deletion. Next: Stage 12 held-out evaluation and submission.

## Stage 12 — Evaluation and project documentation

- Prepared the project report and distinguished coding prompts from the instructions the app uses at runtime.
- Fixed the application at `a1786c6`. Ten new synthetic quote pairs, 20 text offers and 33 local Gemma calls through the workspace. Eight pairs needed no correction; L4 and L5 needed three explicit first-payment flags restored in total. With those scripted corrections, both rounds passed in all ten cases. Median automated pair time was 6.05 s. See [results and limits](docs/evaluation.md). No timed human completion claim.
- Verified the browser walkthrough on a fresh database with synthetic quotes: paste and clarification, lease comparison, separate approval and confirmation, read-only mileage questions, history and the purchase refusal. The buyer approved the final 4:50 demo and Stage 12. The recording and report are separate submission materials.
- Keep these misses as regression cases. Recheck exclusion wording and refundable deposits on fresh language before changing the prompt. Do not tune on the recorded holdout and report a rerun as independent evidence.

## References

- Gen Academy Week 3 Project Handout (Dec 2026), pp. 3–4 and 7–10. Submit Google Doc (overview, datasets, prompts, iterations, learnings), demo ≤5 minutes and GitHub link.
- [CarEdge feature matrix](https://caredge.com/pricing#feature-matrix) — purchase vs. lease coverage.
- [CarEdge MCP](https://mcp.caredge.com/) — research interface and permissions.
- [Car Lease Negotiator](https://github.com/assafkip/car-lease-negotiator) — negotiation and calculation reference. Verify license and attribution before reusing code.

For each build iteration record the prompt, data source, change, test result, failure and lesson. Redact real buyer and dealer information.
