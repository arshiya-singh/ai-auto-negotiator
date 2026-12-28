"""Single-buyer workspace. The browser never supplies a draft, price delta or approval state."""

import json
import re
from copy import deepcopy
from dataclasses import asdict, dataclass
from decimal import Decimal
from secrets import token_urlsafe

import httpx

from deal import FIELDS, FIRST, Kind, Proposal, extract
from finance.engine import evaluate
from finance.models import Limits, Request, Vehicle
from inference.local import ModelError, Provider
from memory import Store
from workflow import Negotiation, start_demo


class StaleView(ValueError):
    pass


def field_value(key: str, raw: str) -> int | bool | None:
    """Parse browser form strings. Only blank means unknown; money is in dollars."""
    value = raw.strip()
    if not value:
        return None
    if key == FIRST:
        if value not in ("true", "false"):
            raise ValueError("Choose yes, no or unknown")
        return value == "true"
    if key in {"annual_miles", "months", "min_annual_miles"}:
        if not re.fullmatch(r"[0-9]{1,7}", value) or int(value) == 0:
            raise ValueError("Use positive whole numbers for months and miles")
        return int(value)
    if not re.fullmatch(r"[0-9]{1,11}(?:\.[0-9]{1,2})?", value):
        raise ValueError("Enter dollars without commas, for example 489.50")
    return int(Decimal(value) * 100)


def corrections(kind: Kind, values: dict, fields: dict) -> dict:
    changes = {}
    for name, raw in fields.items():
        if name not in FIELDS[kind] or not isinstance(raw, str):
            raise ValueError("Invalid term")
        value = field_value(name, raw)
        if values.get(name) != value:
            changes[name] = value
    return changes


def label(data: dict, key: str) -> str:
    text = data.get(key, "").strip()
    if not 1 <= len(text) <= 80 or not text.isprintable():
        raise ValueError(f"Enter a short {key} name")
    return text


@dataclass
class Intake:
    mode: str
    vehicle: Vehicle
    proposal: Proposal
    case: str
    dealer: str
    limits: Limits
    policy: int | None
    text: str
    error: str


class Workspace:
    def __init__(self, store: Store, provider: Provider | None):
        self.store = store
        self.provider = provider
        self.token = token_urlsafe()
        self.thread = 0
        self.version = 0
        self.flow: Negotiation | None = None
        self.view: dict | None = None
        self.intake: Intake | None = None

    def _select(self, thread: int, version: int = 0):
        if type(thread) is not int or type(version) is not int:
            raise ValueError("Select a valid thread and version")
        if thread:
            history = self.store.history(thread)
            version = version or len(history.quotes)
            if not 1 <= version <= len(history.quotes):
                raise ValueError("Unknown quote version")
            self.store.select_thread(thread)
        self.flow = self.view = self.intake = None
        self.thread, self.version = thread, version

    def _latest(self):
        if not self.thread or self.version != len(
            self.store.history(self.thread).quotes
        ):
            raise StaleView("Select the latest confirmed quote first")

    def _prepare(self, data: dict):
        mode = data["mode"]
        if mode not in ("new", "revision", "vehicle", "dealer"):
            raise ValueError("Unknown intake mode")
        policy = None
        limits = Limits()
        kind: Kind = data["kind"]
        vehicle = Vehicle(vehicle_id=label(data, "vehicle"))
        case, dealer = label(data, "case"), label(data, "dealer")
        if mode == "new":
            limits = Limits.model_validate(
                {k: field_value(k, v) for k, v in data.get("limits", {}).items()}
            )
        else:
            self._latest()
            scope = self.store.review_context(self.thread)
            if self.store.timeline(self.thread)["context"]["mode"] != "manual":
                raise ValueError("Keep demo cases separate from manual offers")
            policy = scope["policy_revision"]
            case = scope["label"]
            if mode != "dealer":
                dealer = scope["dealer"]
            if mode == "revision":
                self.store.advice_context(self.thread)
                previous = self.store.history(self.thread).quotes[-1]
                kind, vehicle = previous.kind, previous.vehicle
        if kind not in FIELDS:
            raise ValueError("Select lease or purchase")
        text = data.get("text", "").strip()
        if len(text) > 4000:
            raise ValueError("Use a redacted quote up to 4,000 characters")
        proposal = Proposal(kind)
        error = ""
        if text:
            try:
                if not self.provider:
                    raise ModelError("Manual mode")
                proposal = extract(self.provider, kind, text)
            except (
                ModelError,
                httpx.HTTPError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
            ):
                error = "Local extraction unavailable. Enter the terms below or cancel."
        self.flow = self.view = None
        self.intake = Intake(
            mode, vehicle, proposal, case, dealer, limits, policy, text, error
        )

    def _commit(self, fields: dict):
        item = self.intake
        if not item:
            raise StaleView("Start a fresh quote review")
        # A failed validation must not overwrite evidence in the review.
        proposal = deepcopy(item.proposal)
        for key, value in corrections(proposal.kind, proposal.values, fields).items():
            proposal.correct(key, value)
        quote = proposal.quote(item.vehicle)
        request = Request(quotes=[quote])
        evaluate(request)
        thread = self.thread
        if item.mode == "new":
            thread = self.store.import_dealer(
                item.case,
                item.dealer,
                Request(quotes=[quote], limits=item.limits),
                sources=proposal.sources,
            )
        elif item.mode == "revision":
            self._latest()
            self.store.advice_context(thread)
            self.store.append(
                thread,
                request,
                expected_version=self.version,
                expected_policy=item.policy,
                sources=proposal.sources,
            )
        else:
            if item.policy is None:
                raise StaleView("Case changed")
            thread = self.store.add_alternative(
                thread,
                request,
                dealer=item.dealer if item.mode == "dealer" else None,
                sources=proposal.sources,
                expected_policy=item.policy,
            )
        self._select(thread)

    def _respond(self, data: dict):
        self._latest()
        flow, view = self.flow, self.view
        if (
            not flow
            or not view
            or not view.get("gate")
            or data.get("gate") != view["gate"]
        ):
            raise StaleView("Review expired. Request a fresh review.")
        action = data["answer"]
        if action == "correct" and view["step"] == "terms":
            proposal = view["proposal"]
            edits = corrections(proposal["kind"], proposal["values"], data["fields"])
            for key, value in edits.items():
                view = flow.respond(view["gate"], f"{key}={json.dumps(value)}")
        else:
            allowed = {
                "draft": {"edit", "simulate", "save"},
                "terms": {"confirm"},
                "refusal": {"acknowledge"},
            }
            if action not in allowed[view["step"]] or (
                action == "simulate" and not view.get("simulation")
            ):
                raise ValueError("Action unavailable for this review")
            view = flow.respond(view["gate"], action)
        self.view = view
        self.version = view["version"]
        if view["step"] == "done":
            self.flow = None

    def dispatch(self, data: dict) -> dict:
        op = data["op"]
        if op != "open" and data.get("token") != self.token:
            raise StaleView(
                "This workspace changed. Reload to review its current state."
            )
        if op == "open":
            threads = [t for t in self.store.list_threads() if t["versions"]]
            ids = [t["thread_id"] for t in threads]
            latest = ids[-1] if ids else 0
            self._select(self.thread if self.thread in ids else latest)
        elif op == "select":
            self._select(data["thread"], data.get("version", 0))
        elif op == "delete_case":
            case_id, reviewed = data["case_id"], data["confirmed_threads"]
            if (
                type(case_id) is not int
                or not isinstance(reviewed, list)
                or not reviewed
            ):
                raise ValueError("Review the entire case before deleting it")
            self.store.delete_case(case_id, expected_threads=reviewed)
            if any(thread == self.thread for thread, _ in reviewed):
                self._select(0)
        elif op == "demo":
            self._select(start_demo(self.store, data["kind"]))
        elif op == "advise":
            self._latest()
            self.intake = None
            self.flow = Negotiation(
                self.store,
                self.thread,
                provider=self.provider,
                reply=data.get("reply", "revised"),
                sample_market=data.get("sample", False),
            )
            self.view = self.flow.start()
        elif op == "answer":
            self._respond(data)
        elif op == "prepare":
            self._prepare(data)
        elif op == "commit":
            self._commit(data["fields"])
        elif op == "cancel":
            self._select(self.thread, self.version)
        else:
            raise ValueError("Unknown workspace action")
        self.token = token_urlsafe()
        return self.present()

    def present(self) -> dict:
        result = {
            "token": self.token,
            "model": bool(self.provider),
            "threads": [t for t in self.store.list_threads() if t["versions"]],
            "thread": self.thread,
            "version": self.version,
            "view": self.view,
            "intake": {
                "proposal": asdict(self.intake.proposal),
                "case": self.intake.case,
                "dealer": self.intake.dealer,
                "vehicle": self.intake.vehicle.model_dump(),
                "text": self.intake.text,
                "error": self.intake.error,
            }
            if self.intake
            else None,
        }
        if not self.thread:
            return result
        history = self.store.history(self.thread)
        timeline = self.store.timeline(self.thread)
        quotes = history.quotes[: self.version]
        reports = evaluate(Request(quotes=quotes, limits=history.limits))
        changes = {}
        if len(quotes) > 1:
            before, after = quotes[-2:]
            for field in FIELDS[after.kind]:
                old, new = getattr(before, field), getattr(after, field)
                if type(old) is int and type(new) is int:
                    changes[field] = new - old
            delta = reports[-1]["vs_previous"]
            if "scheduled_change" in delta:
                changes["scheduled"] = delta["scheduled_change"]
                changes["effective_monthly"] = (
                    reports[-1]["cost"]["effective_monthly"]
                    - reports[-2]["cost"]["effective_monthly"]
                )
            if "itemized_otd_change" in delta and not delta.get("warning"):
                changes["itemized_otd"] = delta["itemized_otd_change"]
        result.update(
            quotes=[q.model_dump(mode="json", exclude_none=True) for q in quotes[-2:]],
            reports=reports[-2:],
            changes=changes,
            sources=self.store.quote_sources(self.thread, self.version),
            limits=history.limits.model_dump(exclude_none=True),
            messages=timeline["messages"],
            drafts=timeline["drafts"],
            pending=any(m["pending"] for m in timeline["messages"]),
        )
        return result
