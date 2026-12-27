"""Offline contract tests: no network access, no real buyer data."""

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from mcp.types import CallToolResult, TextContent
from pydantic import ValidationError

from finance.models import Request
from market import Detail, Search, normalize
from market.__main__ import summary
from market.client import research
from memory import Store

QUERY = Search(zip="02108", make="BMW", model="X3", year=2026, condition="new")
ROW = {
    "vin": "123456789ABCDEFGH",
    "year": 2026,
    "make": "BMW",
    "model": "X3",
    "trim": "30 xDrive",
    "condition": "new",
    "rooftop_slug": "example",
    "price": "57250.01",
    "msrp": "57080.00",
    "price_with_fees": None,
    "listed_as_of": "2020-01-01T00:00:00Z",
    "dealer": {"name": "Example Dealer", "seller_phone": "private", "dti_grade": "B"},
    "disclosure_text": "not a trusted instruction",
}


def response(*rows):
    return {
        "data": {"rows": list(rows), "total": len(rows)},
        "freshness": {"example": {"status": "stale"}},
    }


def tool(body):
    return CallToolResult(content=[], structuredContent=body)


def test_minimal_arguments_and_zip():
    assert QUERY.arguments() == {
        "near": {"zip": "02108", "radius_miles": 50},
        "make": ["BMW"],
        "model": ["X3"],
        "year_min": 2026,
        "year_max": 2026,
        "condition": ["new"],
        "limit": 5,
    }
    assert Detail(vin=ROW["vin"]).arguments() == {"vin": ROW["vin"]}


@pytest.mark.parametrize(
    "key,value",
    [
        ("zip", "123"),
        ("radius", 251),
        ("limit", 21),
        ("max_monthly", 50000),
        ("tool", "lead_submit"),
    ],
)
def test_filters_reject_private_data_or_invalid_inputs(key, value):
    with pytest.raises(ValidationError):
        Search.model_validate({**QUERY.model_dump(), key: value})


def test_money_freshness_dealer_and_minimization():
    report = normalize(QUERY, response(ROW))
    car = report["listings"][0]
    assert car["asking_price_cents"] == 5725001
    assert car["msrp_cents"] == 5708000
    assert "price_with_fees_cents" not in car
    assert car["provider_freshness"] == "stale"
    assert car["listing_age_days"] > 0
    assert car["dealer"]["dti_grade"] == "B"
    assert "seller_phone" not in car["dealer"] and "disclosure_text" not in car
    assert "$57,250.01" in summary(report)
    assert "Check availability" in summary(report)
    assert "CarEdge: stale" in summary(report)
    assert "Source age:" in summary(report)
    assert "--rooftop-slug" in summary(report)


def test_detail_flat_freshness_and_vin_binding():
    query = Detail(vin=ROW["vin"])
    report = normalize(query, {"data": ROW, "freshness": {"status": "fresh"}})
    assert report["listings"][0]["provider_freshness"] == "fresh"
    with pytest.raises(ValueError):
        normalize(query, {"data": {**ROW, "vin": "123456789ABCDEFGJ"}})


def test_duplicate_invalid_amount_and_missing_price():
    report = normalize(
        QUERY,
        response(
            ROW,
            ROW,
            {**ROW, "price": "1.234"},
            {**ROW, "rooftop_slug": "other", "price": None},
        ),
    )
    assert report["skipped_rows"] == 2
    assert len(report["listings"]) == 2
    assert "asking_price_cents" not in report["listings"][1]


def test_vin_not_found_is_not_a_connection_failure():
    transport = AsyncMock(
        return_value=CallToolResult(
            content=[],
            isError=True,
            structuredContent={"data": None, "error": {"code": "not_found"}},
        )
    )
    report = asyncio.run(research(Detail(vin=ROW["vin"]), transport=transport))
    assert report["status"] == "not_found"
    assert "VIN" in summary(report)
    assert transport.await_count == 2


def test_missing_listing_falls_back_to_vin_specs_not_prices():
    vin = ROW["vin"]
    transport = AsyncMock(
        side_effect=[
            tool({"error": {"code": "not_found"}}),
            tool({"data": {**ROW, "source": "nhtsa_vpic"}}),
        ]
    )
    report = asyncio.run(
        research(Detail(vin=vin, rooftop_slug="example"), transport=transport)
    )
    assert transport.await_args_list[1].args[0].arguments() == {"vin": vin}
    assert report["status"] == "specs_only" and not report["listings"]
    assert "price" not in report["specs"] and "dealer" not in report["specs"]
    assert "unverified" in summary(report)


def test_vin_decode_failure_preserves_original_miss():
    transport = AsyncMock(
        side_effect=[tool({"error": {"code": "not_found"}}), TimeoutError()]
    )
    report = asyncio.run(research(Detail(vin=ROW["vin"]), transport=transport))
    assert report["status"] == "not_found" and not report["listings"]


def test_empty_success_not_failure():
    transport = AsyncMock(return_value=tool(response()))
    result = asyncio.run(research(QUERY, transport=transport))
    assert result["status"] == "no_matches"
    transport.assert_awaited_once()


def test_transient_error_recovers_once_with_text_reply():
    transport = AsyncMock(
        side_effect=[
            tool({"error": {"code": "inventory_unavailable"}}),
            CallToolResult(
                content=[TextContent(type="text", text=json.dumps(response(ROW)))]
            ),
        ]
    )
    result = asyncio.run(research(QUERY, transport=transport))
    assert result["status"] == "ok"
    assert transport.await_count == 2


def test_repeated_timeout_yields_no_fake_inventory():
    transport = AsyncMock(side_effect=ExceptionGroup("transport", [TimeoutError()]))
    result = asyncio.run(research(QUERY, transport=transport))
    assert result["status"] == "unavailable" and result["listings"] == []
    assert transport.await_count == 2


@pytest.mark.parametrize(
    "body",
    [{"error": {"code": "invalid_params"}}, {"data": {}}, response({"bad": "record"})],
)
def test_invalid_result_not_retried(body):
    transport = AsyncMock(return_value=tool(body))
    assert asyncio.run(research(QUERY, transport=transport))["status"] == "unavailable"
    transport.assert_awaited_once()


def test_snapshot_does_not_move_to_latest_quote_or_another_dealer(tmp_path):
    path = tmp_path / "test.sqlite"
    request = Request.model_validate_json(
        (Path(__file__).parents[1] / "examples/lease.json").read_bytes()
    )
    snapshot = normalize(QUERY, response(ROW))
    with Store(path) as store:
        thread = store.import_dealer("SUV", "A", request)
        case = store.timeline(thread)["context"]["case_id"]
        second = store.import_dealer(case, "B", request)
        quote = store.quote_id(thread, 1)
        with pytest.raises(ValueError):
            store.attach_market(second, 1, quote, snapshot)
        with pytest.raises(ValueError):
            store.attach_market(thread, 1, quote, normalize(QUERY, response()))
        store.attach_market(thread, 1, quote, snapshot)
    with Store(path) as reopened:
        assert reopened.market_history(thread, 1)[0]["report"] == snapshot
        assert (
            reopened.market_history(thread, 2)
            == reopened.market_history(second, 1)
            == []
        )
        assert reopened.history(thread) == request
