# User journeys

The first release starts with a quote. The buyer can switch between reading the numbers and talking to the agent without re-entering information.

## First complete journey: evaluate a deal → negotiate → review the reply

1. **Start a case.** Choose lease or purchase, enter constraints, then paste a dealer quote or fill in terms. Confirm anything ambiguous.
2. **Review.** The workspace displays the confirmed offer. For the [PRD example](PRD.md), the first quote is $650/month for 36 months, $650 due including the first payment. The agent explains what it can verify and asks for missing information.
3. **Negotiate.** Ask “Can we get the payment down without increasing cash due?” Review an editable inquiry. Approving it advances only the simulator. Alternatively, paste a reply received elsewhere.
4. **Compare.** The dealer offers $610/month with $2,650 due. The workspace preserves both versions. The agent explains that total cost rose $600 and suggests holding upfront cash, term and mileage constant.
5. **Decide.** Edit the next draft, reject it, or pause. Returning to the case restores the same dealer and offer history. A recommendation never accepts a deal.

**Alternate paths:** If the first payment's inclusion is unknown, ask before calculating. If the vehicle is a purchase, compare itemized out-the-door totals instead. If market research fails, explain the limitation and continue with quote arithmetic.

## Additional entry points

| Buyer goal | Week 3 | Later |
|---|---|---|
| Evaluate an existing quote | Full flow above | PDF and image intake |
| Negotiate a specific vehicle | Start with dealer terms and draft a response | Start from a listing URL |
| Manage ongoing negotiations | Resume one dealer thread at a time | Compare multiple dealers side by side |
| Find a vehicle | Use comparable listings as supporting evidence | Search-first recommendations and shortlists |
