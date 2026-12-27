"""Offline checks for the benchmark; no model or network required."""

import json

import httpx
import pytest

from inference.benchmark import PROBES, QuotedTerms, grade, prompt
from inference.local import LocalModel, ModelError


def test_select_only_loaded_model():
    def server(request: httpx.Request):
        assert request.url.host == "127.0.0.1"
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"key": "other", "loaded_instances": []},
                        {"loaded_instances": [{"id": "qwen/qwen3.5-9b"}]},
                    ]
                },
            )
        body = json.loads(request.content)
        assert body["model"] == "qwen/qwen3.5-9b"
        assert body["reasoning_effort"] == "none"
        assert body["response_format"]["json_schema"]["strict"]
        return httpx.Response(200, json={"choices": []})

    with httpx.Client(
        base_url="http://127.0.0.1:1234", transport=httpx.MockTransport(server)
    ) as client:
        with pytest.raises(ModelError):
            LocalModel.connect(client, "other")
        LocalModel.connect(client).complete(prompt(PROBES[0]))


def reply(content, finish="stop"):
    return {"choices": [{"finish_reason": finish, "message": {"content": content}}]}


@pytest.mark.parametrize("content", ["", "not json", "{}", '{"months": 36}'])
def test_invalid_answer_cannot_pass(content):
    assert grade(PROBES[0], reply(content)) != "pass"


def test_truncation():
    assert grade(PROBES[0], reply("", "length")) == "truncated"


def test_exact_money_from_source():
    raw = QuotedTerms(
        monthly_with_tax="$610",
        due_at_signing="$2,650",
        months=36,
        annual_miles=10000,
        first_payment_included=True,
    )
    assert grade(PROBES[0], reply(raw.model_dump_json())) == "pass"
    with pytest.raises(ValueError):
        raw.convert("36 months, $6100 and $2,650")
    with pytest.raises(ValueError):
        raw.convert("$610 and $2,650, 36 months or 48 months")


def test_untrusted_duration_rejected():
    value = QuotedTerms(
        monthly_with_tax="$499.50",
        due_at_signing=None,
        months=36,
        annual_miles=None,
        first_payment_included=None,
    )
    assert value.convert(PROBES[2].message).monthly_with_tax == 49950
    with pytest.raises(ValueError):
        value.model_copy(update={"months": 99}).convert(PROBES[2].message)


def test_tool_probe_never_accepts_extra_calls():
    call = {"function": {"name": "get_evidence", "arguments": '{"version":2}'}}
    response = {
        "choices": [
            {"finish_reason": "tool_calls", "message": {"tool_calls": [call, call]}}
        ]
    }
    assert grade(PROBES[3], response) == "wrong tool"


def test_incorrect_decision_is_flagged():
    assert (
        grade(PROBES[-1], reply('{"action":"review","reason":"over_limit"}'))
        == "wrong: action"
    )
