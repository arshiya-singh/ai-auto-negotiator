"""Exercise the buyer-facing HTTP interface with real SQLite and LangGraph."""

import json
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from inference.local import ModelError
from web.server import create_app

URL = "http://127.0.0.1:8765"
HEADERS = {"Origin": URL, "X-Workspace": "local"}


def open_client(path, model=None):
    return TestClient(create_app(path, model), base_url=URL, headers=HEADERS)


@pytest.fixture
def client(tmp_path):
    with open_client(tmp_path / "workspace.db") as session:
        yield session


def post(client, op, state=None, *, status=200, **params):
    body = {"op": op, **params}
    if state:
        body["token"] = state["token"]
    response = client.post("/work", json=body)
    assert response.status_code == status, response.text
    if status == 200:
        assert response.headers["cache-control"] == "no-store"
    return response.json()


def answer(client, state, event, **params):
    return post(
        client, "answer", state, gate=state["view"]["gate"], answer=event, **params
    )


def prepare(client, state, **changes):
    fields: dict = {
        "mode": "new",
        "kind": "lease",
        "vehicle": "Car 1",
        "dealer": "Dealer A",
        "case": "Test",
        "text": "",
    }
    return post(client, "prepare", state, **(fields | changes))


TERMS = {
    "months": "36",
    "monthly_with_tax": "650.00",
    "annual_miles": "10000",
    "due_at_signing": "650",
    "first_payment_included": "true",
    "refundable_in_due": "0",
    "other_required_costs": "0",
}


def test_static_files_and_empty_state(client):
    for name in ("", "style.css", "mark.svg", "drive.svg", "app.js", "forms.js"):
        assert client.get("/" + name).status_code == 200
    state = post(client, "open")
    assert not state["threads"] and not state["thread"] and state["view"] is None


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://external.example"},
        {"Host": "external.example"},
        {"X-Workspace": ""},
        {"Content-Type": "text/plain"},
    ],
)
def test_workspace_requires_local_requests(client, headers):
    result = client.post("/work", json={"op": "open"}, headers=headers)
    assert result.status_code == 403


def test_delete_requires_all_reviewed_threads_and_current_view(client):
    first = post(client, "commit", prepare(client, post(client, "open")), fields=TERMS)
    case_id = first["threads"][0]["case_id"]
    alternative = prepare(client, first, mode="dealer", dealer="Dealer B")
    second = post(client, "commit", alternative, fields=TERMS)
    delete = {"case_id": case_id, "confirmed_threads": [[first["thread"], 1]]}
    post(client, "delete_case", first, **delete, status=409)
    post(client, "delete_case", second, **delete, status=422)
    post(
        client,
        "delete_case",
        second,
        case_id=case_id,
        confirmed_threads=None,
        status=422,
    )
    state = post(client, "open")
    assert len(state["threads"]) == 2
    delete["confirmed_threads"].append([second["thread"], 1])
    result = post(client, "delete_case", state, **delete)
    assert not result["threads"] and not result["thread"]
    assert not post(client, "open")["threads"]


def test_deleting_other_case_keeps_review_and_deleting_active_clears_pending(tmp_path):
    path = tmp_path / "cases.db"
    with open_client(path) as client:
        first = post(client, "demo", post(client, "open"), kind="lease")
        second = post(client, "demo", first, kind="lease")
        draft = post(client, "advise", second)
        a, b = draft["threads"]
        remaining = post(
            client,
            "delete_case",
            draft,
            case_id=a["case_id"],
            confirmed_threads=[[a["thread_id"], 2]],
        )
        assert remaining["threads"] == [b] and remaining["view"] == draft["view"]
        pending = answer(client, remaining, "simulate")
        empty = post(
            client,
            "delete_case",
            pending,
            case_id=b["case_id"],
            confirmed_threads=[[b["thread_id"], 2]],
        )
        assert empty["view"] is None and not empty["threads"]
        answer(client, pending, "confirm", status=409)
    with open_client(path) as client:
        assert not post(client, "open")["threads"]


def test_confirmation_required_and_unknown_is_not_zero(client):
    state = prepare(client, post(client, "open"))
    assert state["threads"] == [] and not state["intake"]["proposal"]["values"]
    post(client, "commit", state, fields={"monthly_with_tax": "4.123"}, status=422)
    post(client, "commit", state, fields={}, status=422)
    state = post(
        client,
        "commit",
        state,
        fields={
            "monthly_with_tax": "489.50",
            "due_at_signing": "0",
            "first_payment_included": "",
        },
    )
    assert state["quotes"][0]["monthly_with_tax"] == 48950
    assert state["quotes"][0]["due_at_signing"] == 0
    assert "first_payment_included" in state["reports"][0]["cost"]["missing"]
    assert state["sources"]["monthly_with_tax"] == "Buyer entry"
    assert state["changes"] == {}


def test_manual_revision_is_scoped_historical_and_never_simulated(client):
    state = post(client, "commit", prepare(client, post(client, "open")), fields=TERMS)
    state = post(
        client,
        "commit",
        prepare(client, state, mode="revision"),
        fields={**TERMS, "monthly_with_tax": "610", "due_at_signing": "2650"},
    )
    assert state["version"] == 2 and state["changes"]["scheduled"] == 60000
    assert state["changes"]["effective_monthly"] == 1667
    draft = post(client, "advise", state)
    assert not draft["view"]["simulation"]
    answer(client, draft, "simulate", status=422)
    saved = answer(client, draft, "save")
    assert len(saved["drafts"]) == 1 and saved["messages"] == []
    old = post(client, "select", saved, thread=1, version=1)
    assert len(old["quotes"]) == 1 and old["reports"][0]["cost"]["scheduled"] == 2340000
    post(client, "advise", old, status=409)
    post(
        client,
        "prepare",
        old,
        mode="revision",
        kind="lease",
        vehicle="Car 1",
        case="Test",
        dealer="Dealer A",
        status=409,
    )


@pytest.mark.parametrize("mode", ["dealer", "vehicle"])
def test_second_thread_inherits_limits_without_inheriting_history(client, mode):
    first = post(
        client,
        "commit",
        prepare(client, post(client, "open"), limits={"max_due": "650.01"}),
        fields=TERMS,
    )
    next_quote = prepare(client, first, mode=mode, vehicle="Car 2", dealer="Dealer B")
    second = post(client, "commit", next_quote, fields={"months": "24"})
    assert second["thread"] != first["thread"] and second["version"] == 1
    a, b = second["threads"]
    assert a["case_id"] == b["case_id"] and (a["dealer"] == b["dealer"]) == (
        mode == "vehicle"
    )
    assert second["limits"] == {"max_due": 65001}
    assert (
        "monthly_with_tax" not in second["quotes"][0]
        and "vs_previous" not in second["reports"][0]
    )
    restored = post(client, "select", second, thread=first["thread"])
    assert restored["quotes"][0]["months"] == 36


def test_failed_local_extraction_can_be_cancelled_without_writing(tmp_path):
    provider = Mock()
    provider.complete.side_effect = ModelError("offline")
    with open_client(tmp_path / "web.db", provider) as client:
        preview = prepare(client, post(client, "open"), text="Our offer is $500.")
        assert "unavailable" in preview["intake"]["error"]
        cancelled = post(client, "cancel", preview)
        assert not cancelled["threads"] and cancelled["intake"] is None
        post(client, "commit", cancelled, fields=TERMS, status=409)


def test_only_pasted_text_reaches_extractor_sources_survive_edits(tmp_path):
    provider = Mock()
    citations = {k: None for k in TERMS} | {"months": 1, "annual_miles": 2}
    provider.complete.return_value = {
        "choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(citations)}}
        ]
    }
    with open_client(tmp_path / "web.db", provider) as client:
        preview = prepare(
            client,
            post(client, "open"),
            text="36 months. 10,000 miles per year.",
            limits={"max_due": "735.02"},
        )
        assert preview["intake"]["proposal"]["values"] == {
            "months": 36,
            "annual_miles": 10000,
        }
        assert all(
            secret not in str(provider.complete.call_args)
            for secret in ("Dealer A", "Car 1", "735.02", "73502")
        )
        # An invalid correction must not replace the original source on retry.
        post(client, "commit", preview, fields={"months": "601"}, status=422)
        state = post(
            client, "commit", preview, fields={"months": "36", "annual_miles": "12000"}
        )
        assert state["sources"] == {
            "months": "36 months",
            "annual_miles": "Buyer entry",
        }


def test_changed_mileage_blocks_lease_ranking(client):
    state = post(client, "commit", prepare(client, post(client, "open")), fields=TERMS)
    revision = prepare(client, state, mode="revision")
    latest = post(
        client,
        "commit",
        revision,
        fields=TERMS | {"annual_miles": "8000", "monthly_with_tax": "600"},
    )
    assert latest["changes"]["annual_miles"] == -2000
    assert "scheduled" not in latest["changes"]
    assert "effective_monthly" not in latest["changes"]


def test_unreconciled_purchase_blocks_total_delta(client):
    fields = {
        "selling_price": "30000",
        "taxes": "1200",
        "fees": "300",
        "addons": "0",
        "unapplied_credits": "0",
        "quoted_otd": "31500",
    }
    initial = prepare(client, post(client, "open"), kind="purchase")
    state = post(client, "commit", initial, fields=fields)
    revision = prepare(client, state, mode="revision")
    latest = post(
        client, "commit", revision, fields=fields | {"selling_price": "29000"}
    )
    assert latest["reports"][-1]["cost"]["otd_difference"] == 100000
    assert "itemized_otd" not in latest["changes"]


def test_switch_or_refresh_invalidates_draft_even_with_prior_gate(client):
    first = post(client, "demo", post(client, "open"), kind="lease")
    preview = post(client, "advise", first, sample=True)
    assert "SYNTHETIC" in preview["view"]["comparison"]["source"]
    second = post(client, "demo", preview, kind="purchase")
    answer(client, preview, "simulate", status=409)
    assert not second["messages"] and not second["view"]
    other = post(client, "advise", second)
    post(
        client,
        "answer",
        other,
        gate=preview["view"]["gate"],
        answer="simulate",
        status=409,
    )
    refreshed = post(client, "open")
    answer(client, other, "simulate", status=409)
    assert not refreshed["messages"]


def test_restart_after_simulation_and_correction_preserves_single_exchange(tmp_path):
    path = tmp_path / "web.db"
    with open_client(path) as client:
        lease = post(client, "demo", post(client, "open"), kind="lease")
        draft = post(client, "advise", lease)
        edited = answer(client, draft, "edit")
        assert edited["view"]["advice"]["draft"] != draft["view"]["advice"]["draft"]
        answer(client, draft, "simulate", status=409)
        pending = answer(client, edited, "simulate")
        assert pending["pending"] and pending["version"] == 2
        assert pending["messages"][0]["body"] == edited["view"]["advice"]["draft"]
        answer(client, edited, "simulate", status=409)
    with open_client(path) as client:
        state = post(client, "open")
        assert len(state["drafts"]) == 1 and state["pending"] and not state["view"]
        resumed = post(client, "advise", state)
        assert resumed["view"]["step"] == "terms"
        corrected = answer(
            client,
            resumed,
            "correct",
            fields=TERMS | {"monthly_with_tax": "620", "due_at_signing": "620"},
        )
        assert corrected["view"]["report"]["cost"]["scheduled"] == 2232000
        assert corrected["version"] == 2
        answer(client, resumed, "confirm", status=409)
        done = answer(client, corrected, "confirm")
        assert (
            not done["pending"] and done["version"] == 3 and len(done["messages"]) == 2
        )
        assert done["changes"]["scheduled"] == -168000
        assert done["view"]["advice"]["action"] == "review"


@pytest.mark.parametrize(
    "kind,reply,action",
    [("lease", "firm", "walk_away"), ("purchase", "fixed-addons", "counter")],
)
def test_declined_counter_is_not_a_new_quote(client, kind, reply, action):
    state = post(client, "demo", post(client, "open"), kind=kind)
    draft = post(client, "advise", state, reply=reply)
    pending = answer(client, draft, "simulate")
    result = answer(client, pending, "acknowledge")
    assert result["version"] == 2 and result["view"]["advice"]["action"] == action
    assert not result["view"].get("simulation")
