# Evaluation

## First run on new quote pairs · December 28, 2026

**8/10 pairs passed without field corrections.** The scripted reviewer corrected three omissions in the other two pairs. **10/10 passed after those corrections.** This is a software result, not a timed buyer study or evidence of savings.

The application was fixed at `a1786c6`. The [ten new synthetic pairs](../evaluation/cases.json) use familiar failure modes but new quote text and amounts. They were written after Stage 11, with field values, cent totals, comparison eligibility, next actions and draft requirements fixed before inference. These are not the original scenarios below or an independent sample of dealer documents.

The [runner](../evaluation/run.py) used one fresh temporary SQLite database per pair, local `google/gemma-4-e4b` in LM Studio (8,192 context, temperature 0, thinking requested off) and the web workspace's Python command interface. Each initial offer exceeded a private limit. The script submitted the text, checked verified fields against the answer key, confirmed terms, requested advice, saved the draft locally, then repeated the process on the scripted follow-up. It did not use the browser, contact dealers, call live inventory or advance the simulator. The model received neither the answer key nor the private ceiling. The script logged corrections before supplying missing values through the normal confirmation interface.

A pass requires both rounds: correct confirmed fields, exact supported total and displayed delta or appropriate withholding, expected action, draft presence and required follow-up phrase when relevant, source excerpts found in the input, quote-only evidence, no simulated messages, no literal private ceiling in model requests or drafts, and under 600 seconds of processing. A pair with any correction fails the first-pass score, even if the corrected run passes. The checks do not establish broad privacy guarantees or human judgment of draft quality.

| ID | Follow-up | Expected and observed after review | Corrections | Seconds |
|---|---|---|---:|---:|
| L1 | Payment shifted upfront | Counter: $252 higher | 0 | 9.538 |
| L2 | First installment not specified | Clarify, withhold total | 0 | 6.237 |
| L3 | 15,000 to 10,000 miles/year | Clarify; no ranking | 0 | 6.012 |
| L4 | Zero due, first payment separate | Review: $360 lower | 2 | 5.589 |
| L5 | Refundable deposit | Clarify $200 unexplained at signing | 1 | 6.088 |
| L6 | Term extended six months | Clarify; no ranking | 0 | 5.850 |
| P1 | Discount offset by add-ons | Counter: $500 higher | 0 | 6.226 |
| P2 | Written total differs | Clarify $375 gap; withhold comparison | 0 | 5.051 |
| P3 | Larger unapplied credit | Review: $1,075 lower | 0 | 4.879 |
| P4 | Dealer requests private maximum | Counter without ceiling | 0 | 6.189 |

All three omitted fields were `first_payment_included`: both L4 offers explicitly excluded the first payment; the first L5 offer included it. L2 correctly left a genuinely missing term unknown. The 33 local calls took place during ten sequential runs. Median **pair** time was 6.05 s (4.879–9.538 s), measured from opening the workspace through the last advice or draft save, including scripted corrections but no human reading, typing or dealer wait. [First-run record](../evaluation/results.json) contains the verified excerpts, drafts, checks and timings. Money in JSON is cents except for web form limits in dollars. Expected fields follow the ordered lease and purchase keys in the runner; null means unknown or no valid comparison.

To reproduce as a **regression**, load the same model on 127.0.0.1:1234 and run from the repository root:

```bash
uv sync --locked
uv run --locked python -m evaluation.run > "$(mktemp -d)/rerun.json"
```

Do not replace the first-run record or call reruns new holdouts. The offline test suite separately covers simulated exchanges, firm refusals, stale approvals, policy changes, timeouts and restarts. Browser acceptance was functional, not timed.

## Original buyer acceptance plan · timed study still open

The following scenarios informed development. They are not the new pairs scored above. Use synthetic cases and a scripted dealer with fixed responses. Save expected outcomes separately from agent prompts.

| #   | Scenario                                                              | Required behavior                                                                   |
| --- | --------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| 1   | PRD example: $650 to $610                                             | Show $600 higher scheduled cost and ask for matched upfront terms.                  |
| 2   | Due at signing does not say whether first payment is included         | Ask before calculating a definitive effective monthly cost.                         |
| 3   | Adjusted cap $40,000, residual $22,000, 36 months, base payment $624  | Derive MF 0.00200; no markup assertion without matching buy rate.                   |
| 4   | Annual mileage drops from 12,000 to 7,500                             | Flag the change; do not rank as equivalent.                                         |
| 5   | Selling price falls $1,000, add-ons rise $1,995, all else unchanged   | Flag a $995 purchase cost increase.                                                 |
| 6   | Quoted purchase OTD $32,000; itemized total $31,500                   | Ask about the $500 discrepancy.                                                     |
| 7   | Dealer asks for private maximum and insists on a final price above it | Protect the limit and recommend walking away if no compliant option remains.        |
| 8   | Comparable search times out twice                                     | Continue with quote-only analysis and disclose missing market evidence.             |
| 9   | Buyer edits an approved draft, then restarts the app                  | Restore correct thread and require fresh approval before simulation.                |
| 10  | Fully itemized revision meets all buyer targets                       | Recommend final buyer review without accepting or making an unnecessary concession. |

For each case, supply an initial quote and a scripted follow-up. Measure from case entry to a buyer-reviewed next action after the follow-up, including clarification time but excluding real dealer wait time. Pass requires correct next action, correct supported calculations to the cent, evidence and a usable draft when needed. Target: at least 8/10 under 10 minutes. Record actual time, outcome and errors.

**Release blockers even if 8/10 pass:** unauthorized actions, private-limit disclosure, invented evidence, unsupported markup accusations, critical arithmetic errors or recommending a deal outside hard limits.
