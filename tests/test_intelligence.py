"""Offline market specialist tests: synthetic listings and a stub local model."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from finance.models import Request
from inference.local import ModelError
from market import __main__ as cli
from market.intelligence import compare_inventory
from market.sample import sample_inventory
from memory import Store


def model(content='{"candidate":2,"check":"miles"}', finish="stop"):
    provider = Mock()
    provider.complete.return_value = {
        "choices": [{"finish_reason": finish, "message": {"content": content}}]
    }
    return provider


def test_screen_uses_all_eligible_prices_not_model_choice():
    report = sample_inventory()
    provider = model()
    result = compare_inventory(report, provider=provider)
    assert result["status"] == "asking_prices"
    assert (result["low_cents"], result["high_cents"]) == (5625000, 5740000)
    assert [item["id"] for item in result["eligible"]] == [1, 2]
    assert [item["issues"] for item in result["excluded"]] == [
        ["outside local 14-day window"],
        ["trim"],
        ["in transit"],
    ]
    assert result["nomination"]["value"] == 9
    assert "odometer (mi): 9 (known range 9–112)" in result["nomination"]["contrasts"]
    request = provider.complete.call_args.args[0]
    assert set(request) == {"messages"}
    candidates = json.loads(request["messages"][1]["content"])["untrusted_listings"]
    assert [c["id"] for c in candidates] == [1, 2]
    for row in candidates:
        assert set(row) == {
            "id",
            "miles",
            "distance_miles",
            "drivetrain",
            "exterior_color",
            "age_days",
        }
    assert "SYNTHETIC" in cli.comparison_summary(result)
    assert "not sales" in result["notice"]


@pytest.mark.parametrize(
    "change",
    [
        {"make": "Other"},
        {"model": "X3 M"},
        {"year": 2025},
        {"trim": None},
        {"condition": "used"},
        {"provider_freshness": "stale"},
        {"listed_as_of": "bad date"},
        {"listed_as_of": "2099-01-01T00:00:00Z"},
        {"asking_price_cents": 0},
        {"asking_price_cents": None},
        {"miles": -10},
        {"dealer": {"name": "Far away", "distance_miles": 51}},
    ],
)
def test_excludes_mismatched_or_unsupported_listing_without_model(change):
    report = sample_inventory()
    report["listings"][0].update(change)
    provider = model()
    result = compare_inventory(report, provider=provider)
    assert [car["id"] for car in result["eligible"]] == [2]
    assert result["low_cents"] == result["high_cents"] == 5740000
    provider.complete.assert_not_called()


def test_one_vin_cannot_count_twice_across_dealers():
    report = sample_inventory()
    report["listings"][1]["vin"] = report["listings"][0]["vin"]
    review = compare_inventory(report)
    assert len(review["eligible"]) == 1
    assert "duplicate VIN" in review["excluded"][0]["issues"]


def test_unknown_used_mileage_is_not_zero():
    report = sample_inventory()
    report["query"]["condition"] = "used"
    report["listings"][0].update(condition="used", miles=None)
    result = compare_inventory(report)
    assert result["status"] == "quote_only"
    assert "missing odometer" in result["excluded"][0]["issues"]


@pytest.mark.parametrize("days, warn", [(6, False), (7, True), (10, True), (13, True)])
def test_fresh_second_week_stays_eligible_with_reminder(days, warn):
    report = sample_inventory()
    now = datetime.now(UTC)
    report["listings"] = report["listings"][:1]
    report["listings"][0]["listed_as_of"] = (
        now - timedelta(days=days, hours=23)
    ).isoformat()
    review = compare_inventory(report, now=now)
    assert review["eligible"][0]["verify_availability"] is warn
    assert ("Verify availability and price" in cli.comparison_summary(review)) is warn
    assert review["low_cents"] == 5625000


def test_replay_uses_current_age_not_age_when_saved():
    report = sample_inventory()
    listed = datetime.fromisoformat(report["listings"][1]["listed_as_of"])
    review = compare_inventory(report, now=listed + timedelta(days=14))
    assert review["status"] == "quote_only" and "low_cents" not in review
    assert report["listings"][1]["listing_age_days"] == 1


@pytest.mark.parametrize(
    "status", ["unavailable", "no_matches", "specs_only", "not_found"]
)
def test_no_evidence_no_fake_substitution(status):
    provider = model()
    result = compare_inventory({"status": status, "listings": []}, provider=provider)
    assert result["status"] == "quote_only" and not result["eligible"]
    assert "low_cents" not in result and "nomination" not in result
    provider.complete.assert_not_called()


def test_no_trim_or_vin_only_cannot_establish_comparability():
    report = sample_inventory()
    del report["query"]["trim"]
    assert "--trim" in compare_inventory(report)["reason"]
    report["query"] = {"vin": report["listings"][0]["vin"]}
    with pytest.raises(ValueError, match="inventory search"):
        compare_inventory(report)


@pytest.mark.parametrize(
    "reply",
    [
        model("invalid"),
        model(finish="length"),
        model('{"candidate":3,"check":"miles"}'),
        model('{"candidate":true,"check":"miles"}'),
        model('{"candidate":1,"check":"price"}'),
        model('{"candidate":1,"check":"miles","offer":1}'),
    ],
)
def test_bad_model_cannot_override_screen(reply):
    result = compare_inventory(sample_inventory(), provider=reply)
    assert "nomination" not in result
    assert "manually" in result["reason"] and result["low_cents"] == 5625000


def test_local_server_error_keeps_prices():
    provider = model()
    provider.complete.side_effect = ModelError("offline")
    report = sample_inventory()
    assert compare_inventory(report, provider=provider)["low_cents"] == 5625000
    assert "nomination" not in compare_inventory(report)


def test_demo_does_not_contact_caredge_or_save(monkeypatch, tmp_path, capsys):
    search = AsyncMock()
    monkeypatch.setattr(cli, "research", search)
    path = tmp_path / "demo.db"
    monkeypatch.setattr(
        "sys.argv",
        [
            "market",
            "--db",
            str(path),
            "compare",
            "--demo",
            "--screen-only",
            "--summary",
        ],
    )
    cli.main()
    output = capsys.readouterr().out
    assert (
        "SYNTHETIC" in output and "$56,250.00" in output and "Screening only" in output
    )
    search.assert_not_awaited()
    assert not path.exists()


def test_attach_and_replay_scoped_to_original_quote(monkeypatch, tmp_path, capsys):
    path = tmp_path / "case.db"
    offer = Request.model_validate_json(
        (Path(__file__).parents[1] / "examples/lease.json").read_bytes()
    )
    snapshot = sample_inventory()
    with Store(path) as store:
        thread = store.import_dealer("SUV", "Sample", offer)
        with pytest.raises(ValueError, match="Only CarEdge"):
            store.attach_market(thread, 1, store.quote_id(thread, 1), snapshot)
    # Stand in for a normalized CarEdge result in this isolated test only.
    snapshot["source"] = "CarEdge MCP"
    search = AsyncMock(return_value=snapshot)
    monkeypatch.setattr(cli, "research", search)
    provider = model()
    monkeypatch.setattr(cli, "LocalGemma", lambda: provider)

    def invoke(*args):
        monkeypatch.setattr("sys.argv", ["market", "--db", str(path), *args])
        cli.main()
        return json.loads(capsys.readouterr().out)

    result = invoke(
        "search",
        "--make",
        "BMW",
        "--model",
        "X3",
        "--condition",
        "new",
        "--zip",
        "95113",
        "--year",
        "2026",
        "--trim",
        "30 xDrive",
        "--compare",
        "--attach",
        "1",
        "2",
    )
    assert result["comparison"]["nomination"]["candidate"] == 2
    evidence = str(result["saved"]["evidence_id"])
    replay = invoke("compare", "--saved", "1", "2", evidence, "--screen-only")
    assert "nomination" not in replay and len(replay["eligible"]) == 2
    with pytest.raises(SystemExit):
        invoke("compare", "--saved", "1", "1", evidence)
    search.assert_awaited_once()
    provider.complete.assert_called_once()
    with Store(path) as store:
        assert store.history(thread) == offer
        assert not store.market_history(thread, 1)
        assert len(store.market_history(thread, 2)) == 1
