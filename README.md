# AI Auto Negotiator

Compare US car lease and purchase quotes, check what changed, and draft a counteroffer. The app runs locally. **It never contacts a dealer or accepts an offer.**

In the sample lease, the dealer cuts the monthly payment by $40. Is the revised offer cheaper?

| 36-month lease | Monthly payment | Due at signing | Scheduled cost |
| --- | ---: | ---: | ---: |
| Original | $650 | $650 | $23,400 |
| Revised | $610 | $2,650 | $24,000 |

**The revised offer costs $600 more.** Both quotes include the first payment at signing, so only 35 payments remain. The $1,400 saved on those payments doesn't cover the extra $2,000 upfront.

## Prerequisites

For the web app and CLI, install [uv](https://docs.astral.sh/uv/getting-started/installation/). The project requires **Python 3.11 or newer**. By default, `uv` downloads a compatible Python version if needed. The first setup needs internet access to download dependencies.

| To run | You also need |
| --- | --- |
| AI-assisted quote review and drafting | [LM Studio](https://lmstudio.ai/) with `google/gemma-4-e4b` loaded and its local server running at `127.0.0.1:1234`. |
| Live US inventory searches | Internet access to CarEdge. The sample inventory works offline after setup. |
| `make check` | [Make](https://www.gnu.org/software/make/). The software tests do not require LM Studio. |

## Start the web app

From the repository root, install the locked dependencies and start in manual mode:

```bash
uv sync --locked
uv run --locked python -m web --manual
```

Open [127.0.0.1:8765](http://127.0.0.1:8765) in one tab. Manual mode uses rules for drafts and lets you enter terms yourself. No model, API key or frontend build is required. Stop the server with **Ctrl+C**.

**To use local AI**, start LM Studio as described above, then run `uv run --locked python -m web` without `--manual`.

## Try the sample negotiation

1. Choose **SUV lease** and open **Show calculation** to check the $600 increase.
2. Choose **Draft counteroffer**. Compare the private guidance with the message intended for the dealer. **Save draft** stores it locally without starting a simulation.
3. To see a scripted reply instead, choose **Approve for simulation**. Check the proposed terms against the reply, entering any missing values in **dollars**. After edits, select **Update preview**.
4. Choose **Confirm new quote** only when the terms match. The fictional third quote costs $22,320, down $1,680 from the revision.

To try a different case, choose **+ New quote** and use the [initial lease](examples/lease-initial.txt), then **+ Add revision** with the [revised terms](examples/lease-revised.txt). Leave unknown amounts blank. Only sample cases have scripted replies.

> **Privacy:** Use synthetic or redacted data. This single-user app stores case history in `private/workspace.sqlite3`, which is not encrypted. Add `--db "$(mktemp -d)/demo.sqlite3"` to the launch command for a fresh database. **Cases → Delete case** permanently removes the entire case and its history.

## How it works

LangGraph coordinates three specialists. Python calculates costs, checks buyer limits and enforces approval rules. The buyer confirms each new quote.

| Specialist | What it does |
| --- | --- |
| Deal Intelligence | Proposes terms from dealer text and shows the source excerpts for review. |
| Market Intelligence | Screens comparable listings. The web app uses saved evidence or a labeled example. [Live CarEdge searches](docs/cli.md#research-us-listings) run separately from the CLI. |
| Negotiation Strategy | Recommends what to ask for next, keeping private limits out of the dealer draft. |

See the [workflow diagrams](docs/workflow.md), [agent architecture](docs/agent-architecture.md) and [data model](docs/data-model.md).

## Development and evaluation

Run `make check` for dependency sync, compilation, formatting, linting, type checking and automated tests. The [local model benchmark](docs/cli.md#local-model-benchmark-optional) is separate from the software tests.

- [Command-line guide](docs/cli.md) · [Financial inputs](docs/cli.md#finance-cli-input-contract) · [Market research](docs/market-research.md)
- [Workspace walkthrough](docs/ui-ux.md) · [User journeys](docs/user-journeys.md) · [Product requirements](docs/PRD.md) · [Functional requirements](docs/functional-requirements.md)
- [Evaluation](docs/evaluation.md) · [Development log](DEVLOG.md) · [MIT license](LICENSE)

Built for Gen Academy Week 3, Project 3B (deal review), with market research from Project 3A.
