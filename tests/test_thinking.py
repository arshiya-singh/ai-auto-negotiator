"""Exercise the comparison without requiring a live model."""

import json
import sys

import httpx
import pytest

from inference import __main__ as cli
from inference.benchmark import PROBES, prompt
from inference.local import LocalModel


@pytest.mark.parametrize("inline", [False, True])
def test_controlled_requests(inline):
    bodies = []

    def capture(request: httpx.Request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={})

    with httpx.Client(
        base_url="http://localhost", transport=httpx.MockTransport(capture)
    ) as client:
        model = LocalModel(client, "qwen/qwen3.5-9b")
        for mode in (False, True):
            model.thinking = mode
            model.complete(prompt(PROBES[-1], prompt_json=inline))
    off, on = bodies
    assert off.pop("reasoning_effort") == "none"
    assert on.pop("reasoning_effort") == "medium"
    assert off.pop("chat_template_kwargs") == {"enable_thinking": False}
    assert on.pop("chat_template_kwargs") == {"enable_thinking": True}
    assert off == on
    assert off["max_tokens"] == 2048 and off["temperature"] == 0
    assert ("response_format" not in off) == inline
    assert prompt(PROBES[3], prompt_json=True) == prompt(PROBES[3])


def test_comparison_retains_failures_and_alternates_order(monkeypatch, capsys):
    def server(request: httpx.Request):
        if request.method == "GET":
            return httpx.Response(
                200, json={"models": [{"loaded_instances": [{"id": "qwen3.5"}]}]}
            )
        thinking = json.loads(request.content)["chat_template_kwargs"][
            "enable_thinking"
        ]
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": ""
                            if thinking
                            else '{"action":"counter","reason":"higher_total"}'
                        },
                    }
                ],
                "usage": {
                    "completion_tokens_details": {
                        "reasoning_tokens": 12 if thinking else 0
                    },
                    "total_tokens": 101,
                },
            },
        )

    monkeypatch.setattr(
        cli,
        "local_client",
        lambda: httpx.Client(
            base_url="http://localhost", transport=httpx.MockTransport(server)
        ),
    )
    monkeypatch.setattr(cli, "PROBES", PROBES[-2:])
    monkeypatch.setattr(sys, "argv", ["inference", "--compare-thinking"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    lines = capsys.readouterr().out.splitlines()
    assert [json.loads(line)["mode"] for line in lines[1:5]] == [
        "off",
        "on",
        "on",
        "off",
    ]
    off = json.loads(lines[5].removeprefix("off: "))
    on = json.loads(lines[6].removeprefix("on: "))
    assert off["passed"] == 1 and off["usable"] == 2
    assert on["empty"] == 2 and on["mean_reasoning_tokens"] == 12


@pytest.mark.parametrize("options", [[], ["on", "off"]])
@pytest.mark.parametrize(
    "architecture,instance",
    [("gemma4", "google/gemma-4-e4b"), ("qwen3_5", "prism-ml/bonsai-27b")],
)
def test_controls_require_advertised_support_and_preserve_default(
    options, architecture, instance
):
    bodies = []

    def server(request: httpx.Request):
        if request.method == "GET":
            model = {
                "architecture": architecture,
                "capabilities": {
                    "reasoning": {"allowed_options": options, "default": "on"}
                },
                "loaded_instances": [{"id": instance}],
            }
            return httpx.Response(200, json={"models": [model]})
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={})

    with httpx.Client(
        base_url="http://localhost", transport=httpx.MockTransport(server)
    ) as client:
        model = LocalModel.connect(client)
        model.complete(prompt(PROBES[0]))
        assert "reasoning_effort" not in bodies[0]
        assert "chat_template_kwargs" not in bodies[0]
        assert model.supports_thinking == bool(options)
        if options:
            for value in (False, True):
                model.thinking = value
                model.complete(prompt(PROBES[0]))
            assert bodies[1].pop("reasoning_effort") == "none"
            assert bodies[2].pop("reasoning_effort") == "medium"
            if architecture == "qwen3_5":
                assert bodies[1].pop("chat_template_kwargs") == {
                    "enable_thinking": False
                }
                assert bodies[2].pop("chat_template_kwargs") == {
                    "enable_thinking": True
                }
            assert bodies[1] == bodies[2] == bodies[0]


def test_missing_usage_is_not_zero():
    result = cli.score(
        [
            {
                "result": "truncated",
                "seconds": 5,
                "reasoning_tokens": None,
                "total_tokens": None,
            }
        ]
    )
    assert result["truncated"] == 1
    assert result["mean_reasoning_tokens"] is None
