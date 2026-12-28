# Buyer workspace · Stage 11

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
- **Incomplete:** Keep known figures visible. Blank is unknown; enter zero only if confirmed. “Recommend next move” can draft a request for missing terms. A purchase with conflicting totals is not ranked.
- **Draft review:** Show dealer, quote version and message. Separate private notes from the draft. Editing is limited to the greeting. Save, discard or approve for simulation. No live send control.
- **Narrow screens:** Switch between Offer and Assistant tabs under the same case/dealer/quote header. Unsent questions are scoped to that thread and version until reload.
- **History:** Older versions are historical and read-only. The history dialog shows the whole thread, including saved drafts and messages. Only the latest version can start a review.

## What persists

Confirmed terms, source excerpts, limits, saved drafts and simulated messages live in local SQLite. Starting an alternative keeps the case limits, not the original quote history. Adding a revision means the same dealer, vehicle and deal type. Enter a complete new snapshot; missing values never inherit the old numbers.

Use one browser tab. Switching quotes or refreshing discards the current review. An older tab cannot reuse an approval. Reopen **Cases** and select the intended thread after restarting the server with the same database. A pending reply can be reviewed again, but unsaved edits, guided questions and permission to simulate are not restored.

The assistant answers guided questions about differences, totals, purchase OTD and hypothetical lease mileage without invoking a model or changing any confirmed terms. Only the review controls start the graph. The market example is a separate screening exercise, not a competing offer. To remove a shopping case, open **Cases → Delete case** and review all listed dealers and vehicles. **Cancel** keeps everything. **Permanently delete case** removes that case and its history from the local database, not just the selected vehicle. There is no undo. The web app does not retrieve live inventory, edit existing limits, close cases or contact a dealer.

## Manual acceptance · synthetic data only

[Start the app](../README.md#start-the-web-app) with a fresh database and local Gemma. Each sample button starts a new case.

| Check | Action and expected result |
|---|---|
| Lease comparison | Choose **SUV lease**. Quote 2 costs $24,000 versus $23,400. **Show calculation** counts 35 remaining payments. A 12,000-mile what-if leaves the confirmed 10,000 unchanged. |
| Draft and evidence | Enable the synthetic screen and draft a counter. Two listings qualify. Verify the older listing is flagged. Private cash ceiling is absent from the draft. **Edit greeting** changes only the greeting. |
| Approval and recovery | Approve once. Quote 2 remains current. Refresh and **Review pending reply**. Check $620 monthly and $620 due, then confirm. Expect quote 3 at $22,320. History has one exchange. Quote 1 cannot simulate. |
| Purchase | Start **Sedan purchase**. The $1,000 price cut is offset by $1,995 in add-ons. Approve and confirm revised terms. Expect $30,500 OTD, down $1,995. |
| Refusal | Start a fresh purchase. Choose **Add-ons cannot be removed** before drafting. Approve, then acknowledge. Expect a $1,995 selling-price offset request, no quote 3 and no second simulation. |
| Delete a disposable case | Create two new sample cases. Under **Cases**, cancel deletion once, then confirm for one of the new cases. Reload. Only the selected case should be gone. |
| Manual case | Paste the [initial lease](../examples/lease-initial.txt), set a private $650 cash ceiling and confirm. Add the [revision](../examples/lease-revised.txt). Save a draft without simulation. Add an alternative vehicle with only a term. It inherits the limit but no previous offer or draft. Return to the first thread to see both versions. |
