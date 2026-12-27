# Acceptance scenarios

These are planned tests, not measured results. Use synthetic cases and a scripted dealer with fixed responses. Save expected outcomes separately from agent prompts.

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
