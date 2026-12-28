"""One local negotiation run. Checkpoints are not approval credentials."""

from dataclasses import asdict
from pathlib import Path
from typing import Any, TypedDict
from uuid import uuid4

import httpx
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context
from pydantic import ValidationError

from deal import Proposal, extract
from finance.engine import evaluate
from finance.models import Request
from inference.local import ModelError, Provider
from market.intelligence import compare_inventory
from market.sample import sample_inventory
from memory import AdviceContext, Store
from strategy import advise, market_context

# Fixed synthetic scenarios. No case, strategy or buyer limits go to a dealer service.
FIRM = "We cannot revise this offer further. Our quoted terms are final."
FIXED = "The add-ons cannot be removed. We can still discuss the selling price."
REPLIES = {
    "lease": "36 months. 10,000 miles per year. $620 per month including tax. $620 due at signing including the first payment. Refundable deposit: $0. Other required costs: $0.",
    "purchase": "Selling price: $27,500. Taxes: $2,400. Fees: $600. Add-ons: $0. Unapplied credits: $0. Out-the-door total: $30,500.",
}


def start_demo(store: Store, kind: str) -> int:
    file = {"lease": "lease.json", "purchase": "purchase-revised.json"}[kind]
    request = Request.model_validate_json(
        (Path(__file__).parents[1] / "examples" / file).read_bytes()
    )
    return store.import_dealer(
        f"Synthetic {kind}", "Demo dealer", request, simulation=True
    )


def snapshot(context: AdviceContext) -> dict:
    # Checkpoints serialize tuples as lists. Compare the same wire shape on resume.
    return {**asdict(context), "evidence_ids": list(context.evidence_ids)}


class Start(TypedDict):
    event: str


class State(Start):
    version: int
    stance: str
    policy: int
    message: int | None
    context: dict
    report: dict
    market: str
    comparison: dict | None
    advice: dict
    simulation: bool
    proposal: dict
    error: str
    result: str


class Negotiation:
    """Bind one interruptible graph to a single active local thread and session."""

    def __init__(
        self,
        store: Store,
        thread: int,
        *,
        provider: Provider | None = None,
        numbers_only: bool = False,
        sample_market: bool = False,
        reply: str = "revised",
    ):
        self.store = store
        self.thread = thread
        self.provider = provider
        self.numbers_only = numbers_only
        self.sample_market = sample_market
        scope = store.select_thread(thread)["context"]
        self.selection = store.selection
        if reply not in ("revised", "firm", "fixed-addons") or (
            reply == "fixed-addons" and scope["kind"] != "purchase"
        ):
            raise ValueError("Invalid response for this scenario")
        self.reply_text = {
            "firm": FIRM,
            "fixed-addons": FIXED,
            "revised": REPLIES[scope["kind"]],
        }[reply]
        if sample_market and scope["mode"] != "simulation":
            raise ValueError("Sample inventory is only for simulations")
        self.config: RunnableConfig = {
            "configurable": {"thread_id": uuid4().hex},
            "recursion_limit": 100,
        }
        self.pending: str | None = None
        self.started = False
        graph = StateGraph(State, input_schema=Start)
        graph.add_node("load", self._load)
        graph.add_node("market", self._market)
        graph.add_node("strategy", self._strategy)
        graph.add_node("review", self._review)
        graph.add_node("apply", self._apply)
        graph.add_node("extract", self._extract)
        graph.add_node("confirm", self._confirm)
        graph.add_node("refusal", self._refusal)
        graph.add_conditional_edges(
            "refusal", lambda s: "load" if s["event"] == "acknowledge" else END
        )
        graph.add_node("append", self._append)
        graph.add_edge(START, "load")
        graph.add_conditional_edges("load", self._route)
        graph.add_edge("market", "strategy")
        graph.add_conditional_edges(
            "strategy", lambda s: "review" if s["advice"]["draft"] else END
        )
        graph.add_conditional_edges(
            "review", lambda s: {"edit": "review", "stop": END}.get(s["event"], "apply")
        )
        graph.add_conditional_edges(
            "apply", lambda s: "load" if s["event"] == "simulate" else END
        )
        graph.add_edge("extract", "confirm")
        graph.add_conditional_edges(
            "confirm",
            lambda s: {"confirm": "append", "stop": END}.get(s["event"], "confirm"),
        )
        graph.add_edge("append", "load")
        self.graph = graph.compile(checkpointer=InMemorySaver())

    def _guard(self):
        if self.selection is not self.store.selection:
            raise ValueError("Thread selection changed; start a fresh review")

    def start(self) -> dict:
        if self.started:
            raise ValueError("Run already started")
        self.started = True
        return self._invoke({"event": "start"})

    def respond(self, gate: str, answer: str) -> dict:
        if not self.pending or gate != self.pending:
            raise ValueError("No matching active review")
        self.pending = None
        return self._invoke(Command(resume=answer))

    def _invoke(self, event: Start | Command) -> dict:
        self._guard()
        with tracing_context(enabled=False):
            state = self.graph.invoke(event, self.config)
        self._guard()
        if state.get("__interrupt__"):
            pause = state["__interrupt__"][0]
            self.pending = pause.id
            return {"gate": pause.id, **pause.value}
        return {
            "step": "done",
            "result": state.get("result", ""),
            "version": state["version"],
            "report": state["report"],
            "advice": state.get("advice"),
            "market": state.get("market"),
        }

    def _load(self, state: State) -> dict:
        timeline = self.store.timeline(self.thread)
        scope = timeline["context"]
        if scope["status"] != "open":
            raise ValueError("Case is not open")
        pending = [row for row in timeline["messages"] if row["pending"]]
        if len(pending) > 1 and not self.numbers_only:
            raise ValueError("Review pending messages individually with the deal CLI")
        history = self.store.history(self.thread)
        message = pending[0]["id"] if pending else None
        script = self.store.scripted_response(self.thread, len(history.quotes))
        info: dict[str, Any] = {
            "stance": {FIRM: "firm", FIXED: "fixed-addons"}.get(script or "", ""),
            "version": len(history.quotes),
            "policy": scope["policy_revision"],
            "message": message,
            "report": evaluate(history)[-1],
            "simulation": scope["mode"] == "simulation" and not timeline["messages"],
            "market": "Quote only: no qualifying saved market search for this version.",
            "comparison": None,
            "error": "",
            "advice": {},
        }
        if message is None and not self.numbers_only:
            context = self.store.advice_context(self.thread)
            if (
                context.version != info["version"]
                or context.policy_revision != info["policy"]
            ):
                raise ValueError("Quote changed during load")
            info["context"] = snapshot(context)
        return info

    def _route(self, state: State) -> str:
        if self.numbers_only:
            return END
        if state["message"] is not None:
            return "refusal" if state["stance"] else "extract"
        if state["stance"]:
            return "strategy"
        report = state["report"]
        if (
            report["cost"].get("missing")
            or report["cost"].get("blocked")
            or report["cost"].get("otd_difference")
        ):
            return "strategy"
        if (self.sample_market and state["simulation"]) or state["context"][
            "evidence_ids"
        ]:
            return "market"
        return "strategy"

    def _market(self, state: State) -> dict:
        saved = self.store.market_history(self.thread, state["version"])
        searches = [item for item in saved if "zip" in item["report"].get("query", {})]
        if searches:
            report = searches[-1]["report"]
        elif self.sample_market and state["simulation"]:
            report = sample_inventory()
        else:
            return {}
        review = compare_inventory(report, provider=self.provider)
        # A labeled demonstration is never supplied as genuine market leverage.
        return {"comparison": review, "market": market_context(searches)}

    def _current(self, state: State) -> AdviceContext:
        self._guard()
        context = self.store.advice_context(self.thread)
        if snapshot(context) != state["context"]:
            raise ValueError("Strategy context changed; request fresh advice")
        return context

    def _strategy(self, state: State) -> dict:
        self._current(state)
        advice = advise(
            self.store.history(self.thread),
            provider=self.provider,
            firm=state["stance"] == "firm",
            fixed="addons" if state["stance"] == "fixed-addons" else None,
            market=state["market"],
        )
        self._current(state)
        return {"advice": asdict(advice)}

    def _review(self, state: State) -> dict:
        self._current(state)
        advice = state["advice"]
        answer = interrupt(
            {
                "step": "draft",
                "version": state["version"],
                "report": state["report"],
                "advice": advice,
                "market": state["market"],
                "comparison": state["comparison"],
                "simulation": state["simulation"],
            }
        )
        if answer == "edit":
            # Limit edits to a safe salutation. Every revision requires a fresh click.
            prefix = "Thanks for the quote. "
            draft = advice["draft"]
            edited = (
                draft.removeprefix(prefix)
                if draft.startswith(prefix)
                else prefix + draft
            )
            return {"event": "edit", "advice": {**advice, "draft": edited}}
        if answer == "save" or (answer == "simulate" and state["simulation"]):
            return {"event": answer}
        return {"event": "stop", "result": "Stopped. No draft saved or sent."}

    def _apply(self, state: State) -> dict:
        context = self._current(state)
        advice = state["advice"]
        explanation = f"{advice['explanation']}\n{state['market']}\nSelection: {advice['selection']}"
        if state["event"] == "simulate" and state["simulation"]:
            reply = self.store.simulate_advice(
                context, advice["action"], explanation, advice["draft"], self.reply_text
            )
            return {"result": f"Simulated once. Reply {reply} awaits confirmation."}
        if state["event"] != "save":
            raise ValueError("No approval")
        _, draft = self.store.record_advice(
            context, advice["action"], explanation, advice["draft"]
        )
        return {"result": f"Saved local draft {draft}. No message sent."}

    def _refusal(self, state: State) -> dict:
        message = state["message"]
        if message is None:
            raise ValueError("No pending reply")
        self.store.check_pending(
            self.thread, state["version"], state["policy"], message
        )
        answer = interrupt(
            {
                "step": "refusal",
                "version": state["version"],
                "message": message,
                "text": self.store.pending_reply(self.thread, message),
            }
        )
        if answer != "acknowledge":
            return {"event": "stop", "result": "Reply still pending. No quote saved."}
        self._guard()
        self.store.acknowledge_reply(
            self.thread, state["version"], state["policy"], message
        )
        return {"event": "acknowledge", "result": "Reply reviewed. No new quote."}

    def _extract(self, state: State) -> dict:
        message = state["message"]
        if message is None:
            raise ValueError("No pending reply")
        text = self.store.pending_reply(self.thread, message)
        kind = self.store.history(self.thread).quotes[-1].kind
        if self.provider:
            try:
                return {"proposal": asdict(extract(self.provider, kind, text))}
            except (
                ModelError,
                httpx.HTTPError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
            ):
                pass
        return {
            "proposal": asdict(Proposal(kind)),
            "error": "Extraction unavailable. Enter terms manually or stop.",
        }

    def _confirm(self, state: State) -> dict:
        message = state["message"]
        if message is None:
            raise ValueError("No pending reply")
        self.store.check_pending(
            self.thread, state["version"], state["policy"], message
        )
        text = self.store.pending_reply(self.thread, message)
        history = self.store.history(self.thread)
        proposal = Proposal(**state["proposal"])
        preview = None
        error = state["error"]
        try:
            quote = proposal.quote(history.quotes[-1].vehicle)
            preview = evaluate(
                Request(quotes=[*history.quotes, quote], limits=history.limits)
            )[-1]
        except (ValidationError, ValueError):
            error = (
                error
                or "Missing or inconsistent terms. Correct the proposal before confirming."
            )
        answer = interrupt(
            {
                "step": "terms",
                "version": state["version"],
                "message": message,
                "text": text,
                "proposal": state["proposal"],
                "report": preview,
                "error": error,
            }
        )
        if answer == "confirm" and preview is not None:
            return {"event": "confirm"}
        if answer in ("stop", "cancel", ""):
            return {
                "event": "stop",
                "result": f"Reply {message} is still pending. No new quote saved.",
            }
        try:
            proposal.edit(answer)
        except (ValueError, TypeError):
            return {
                "event": "edit",
                "error": "Use field=value in cents, whole units, true/false or null.",
            }
        return {"event": "edit", "proposal": asdict(proposal), "error": ""}

    def _append(self, state: State) -> dict:
        self._guard()
        proposal = Proposal(**state["proposal"])
        vehicle = self.store.history(self.thread).quotes[-1].vehicle
        self.store.append(
            self.thread,
            Request(quotes=[proposal.quote(vehicle)]),
            expected_version=state["version"],
            expected_policy=state["policy"],
            require_latest_reply=True,
            source_message=state["message"],
            sources=proposal.sources,
        )
        return {"result": f"Confirmed quote v{state['version'] + 1}."}
