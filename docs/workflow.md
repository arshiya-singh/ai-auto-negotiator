# Negotiation workflow · LangGraph design

**Stage 10 implements one approved simulation and its follow-up** in [workflow](../workflow/__init__.py). SQLite is durable; LangGraph checkpoints are in-memory and scoped to one run. The diagrams below describe the wider target design, including features beyond the current CLI and [browser workspace](ui-ux.md). Both use the same graph.

- `load` reads the thread, checks for pending replies and evaluates confirmed quotes. Numbers-only requests end here. Market screening is conditional: use a saved search or an explicitly labeled example, never silently replace missing evidence. Live retrieval remains in the market CLI.
- `strategy → review` produces a private explanation and a bounded draft. A LangGraph interrupt waits for the buyer. Editing the greeting produces a fresh interrupt without repeating inference. A gate ID is scoped to the current review. Local save is not simulation authority.
- `apply` rechecks the reviewed context and uses one SQLite transaction for decision, draft, consumed approval and both simulated messages. The simulator is a fixed script, not an external service. Only the exact displayed draft may be recorded as the outbound message.
- A new offer goes through `extract → confirm → append`. Extraction runs separately from the interrupt so edits do not rerun the model. The pending message resolves and v3 is appended together only on confirmation. A known scripted refusal requires acknowledgment, not a new quote. The graph re-evaluates and stops or displays the next draft with no further simulation.
- On restart, `run THREAD` rebuilds from persisted state. Saved drafts remain in history; a new run may generate different wording and requires fresh review. No unconfirmed field edits, approval tokens or remote checkpoints survive. LangSmith tracing is disabled for graph execution.

## 1. From quote to next move

Blue nodes use AI judgment. Rectangles without color are ordinary code or tools. Yellow nodes pause for the buyer. The graph does not call all three agents on every turn.

```mermaid
flowchart TD
    Start([Buyer request or dealer reply]) --> Load["Load case, dealer, vehicle and transaction"]
    Load --> Input{Input type?}
    Input -->|Existing quote| Math
    Input -->|Structured terms| Check
    Input -->|Dealer text| Review["Deal reviewer: extract terms and sources"]
    Review --> Check["Validate fields and flag conflicts"]
    Check --> Confirm["Buyer confirms or corrects terms"]
    Confirm -->|Correct| Check
    Confirm -->|Confirm known terms| Save["Append immutable quote version"]
    Save --> Math["Calculate supported totals and compare revisions"]
    Math --> Goal{What does the buyer need?}
    Goal -->|Numbers only| Result([Show results and missing inputs])
    Goal -->|Advice| Need{Decision-critical terms missing?}
    Need -->|Yes| Ask["Prepare a targeted clarification"]
    Need -->|No| Market{Market evidence needed?}
    Market -->|Yes| Research["Market researcher: select comparable listings"]
    Research -->|Evidence or fallback| Rules
    Market -->|No| Rules["Apply hard limits and evidence rules"]
    Rules --> Strategy["Strategist: choose an allowed next move"]
    Strategy -->|Counter or clarify| Draft
    Ask --> Draft["Validate draft against facts and privacy rules"]
    Strategy -->|Wait, walk away or review deal| Stop([Explain recommendation and stop])
    Draft -->|Pass| Gate["Buyer reviews draft in diagram 2"]
    Draft -->|Fail| Block([Withhold draft and flag issue])
    classDef agent fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef human fill:#fef3c7,stroke:#b45309,color:#451a03
    class Review,Research,Strategy agent
    class Confirm,Gate human
```

- **Scope first.** Resolve the selected case and thread before reading a quote. Ask the buyer if ambiguous. “What changed?” compares versions in this thread only. A what-if uses a temporary copy and cannot change a confirmed quote or authorize an action.
- **Missing is not zero.** An unknown money factor blocks a markup verdict, not a cash-flow comparison. An unknown first-payment inclusion can block the total itself. Ask only for what the requested decision requires.
- **Use research selectively.** Call read-only CarEdge tools for comparable listings. Retry transient failures once. If unavailable, label the limitation and continue with verified terms; never invent market evidence. A listing price cannot verify a lender buy rate.
- **Bound the choices.** Above a hard limit, allow a compliant counter or recommend walking away, never proceeding. If terms meet the goal, recommend buyer review, not automatic acceptance. A rejected counter with no new terms is a message, not a new quote: reassess alternatives without repeating the same counter automatically.

## 2. Approval and the next round

The buyer can revise a draft without rerunning market research. The only side effect authorized here is advancing the local simulator. Manual cases accept pasted replies; neither path sends a real message.

```mermaid
flowchart TD
    Draft["Validated draft"] --> Review["Pause for buyer review"]
    Review -->|Edit| Edit["New draft revision; invalidate approval"]
    Edit --> Validate{Still safe and current?}
    Validate -->|Yes| Review
    Validate -->|No| Hold([Block action and request fresh review])
    Review -->|Discard or pause| EndRun([Save status and stop])
    Review -->|Manual case| Manual([Wait for buyer to paste a reply])
    Review -->|Approve simulation| Guard{Current and unused approval?}
    Guard -->|No| Hold
    Guard -->|Yes| Apply["Consume approval and save scripted exchange atomically"]
    Apply --> Reply["Attach reply to original thread"]
    Manual -->|Pasted reply| Reply
    Reply --> Next([Return to diagram 1 with new evidence])
    classDef human fill:#fef3c7,stroke:#b45309,color:#451a03
    class Review human
```

The approval check runs inside the same SQLite transaction as the simulated exchange. Require an open simulation case, matching active thread, latest confirmed quote, unchanged policy and draft revisions, no pending new terms and an unused approval. Duplicate clicks or a restart cannot create a second reply. Any failure rolls back the entire exchange.

## State at each handoff

| Boundary | What happens |
|---|---|
| Start | Capture case, thread, quote, policy revision and run ID. Route structured numeric requests without a model. |
| Pause | Use a LangGraph interrupt for corrections or draft review. Save pending fields or draft ID. Resume only on an explicit buyer event. |
| Switch thread | Keep delayed results attached to the originating thread. Do not display or execute them in the new one. |
| Resume | Reload durable versions. If they changed, require fresh review. Never treat a checkpoint as permission. |
| Finish | Persist the decision and evidence when applicable. End this run, not the shopping case. Only the buyer closes the case. |

## Trace: the lower payment that costs more

For two confirmed 36-month quotes with the first installment included at signing and no other costs:

1. **“What changed?”** Load → calculate → show results. No model call. The old total is $650 + 35 × $650 = $23,400. The new total is $2,650 + 35 × $610 = $24,000.
2. **“How should I respond?”** Skip market research. Apply limits → strategist → validate → pause. Ask for the same term and mileage with only the first payment due at signing.
3. **“Approve for simulation.”** Recheck revisions → simulate once → attach reply. If the dealer responds with new terms, the buyer confirms them before a new version is saved.

See [agent responsibilities](agent-architecture.md), [data model](data-model.md) and [acceptance scenarios](evaluation.md).
