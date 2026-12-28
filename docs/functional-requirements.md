# Functional requirements — hybrid workspace

Scope: the first [buyer journey](user-journeys.md). These are acceptance criteria for the [Stage 11 workspace](ui-ux.md). See [offline HTTP tests](../tests/test_web.py) and the manual browser checks for coverage.

| ID | Given / when | Expected behavior |
|---|---|---|
| FR1 | Buyer selects a case, dealer and quote | Both workspace and chat show the same selection. With no active quote, ask for one instead of using an unrelated thread. |
| FR2 | Buyer confirms pasted or manually entered terms | Save a version. Show source values and calculations separately. Missing critical inputs prompt a question, not a default. |
| FR3 | Buyer asks “What changed?” | Compare the selected quote against the preceding version in that dealer thread. Without a prior version, say so. |
| FR4 | Buyer asks “What if I drive 12,000 miles?” | Label the answer hypothetical. Never change the actual quote or invent a mileage-adjusted payment. |
| FR5 | Buyer requests a draft | Display the proposed message separately from private strategy. Never expose the buyer's ceiling. |
| FR6 | Buyer approves a draft | Advance only the local simulator, once. Editing the text, changing dealers or receiving a revision invalidates pending approval. |
| FR7 | Buyer switches dealers while a response is pending | Keep late results in their originating thread. Don't show another dealer's terms in the active view. |
| FR8 | Buyer pauses and returns after restart | Restore quote history and drafts. Never send or simulate automatically on resume. |
| FR9 | Research is unavailable | Show which evidence is missing. Keep supported calculations and manual entry available. |
| FR10 | Buyer adds a second model at the same dealer under one goal | Reuse case limits, open a separate vehicle thread and show no prior quote for that model. Keep the first model’s history and draft separate. |

For financial checks and release blockers, see [evaluation.md](evaluation.md).
