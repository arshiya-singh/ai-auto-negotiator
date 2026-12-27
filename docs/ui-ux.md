# Hybrid interface — first screen

The workspace answers “What changed?” The conversation answers “What should I do next?” Both use the same confirmed quote data.

## Desktop: reviewing a revised lease

```text
Case: SUV lease    Dealer A    Quote 2 of 2       Simulation only
─────────────────────────────────────────────────────────────────
Offer comparison                     | Negotiation assistant
                                     |
                 Prior      Current  | The payment fell $40, but
Monthly           $650         $610  | you pay $2,000 more up front.
Due at signing    $650       $2,650  | Total cost rises $600.
Term             36 mo        36 mo  |
Miles/year      10,000       10,000  | [Show calculation]
Total          $23,400      $24,000  | [Draft counteroffer]
                                     |
[View source]  [Add revision]        | [Ask about Quote 2 ...]
```

Both offers include payment one at signing. “Show calculation” expands the total: due at signing + 35 monthly payments. Never rely on color alone to communicate changes.

## Interaction states

- **Empty:** Show “Paste quote” and “Enter terms” before any dashboard metrics.
- **Incomplete:** Highlight missing terms beside the affected result. Chat asks a focused question. Keep known figures visible.
- **Draft review:** Show dealer, quote version and editable message. Separate private notes from draft text. Actions: “Approve for simulation”, “Edit”, “Discard”. No live send control.
- **Narrow screens:** Switch between Offer and Chat tabs under one persistent case/dealer/quote header. Preserve unsent text per thread.
- **History:** Mark older versions as historical. Require review of the latest quote before enabling simulation.
