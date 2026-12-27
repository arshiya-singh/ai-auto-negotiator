"""LM Studio adapter. Only run a model the user already loaded."""

from typing import Any, Protocol

import httpx


class Provider(Protocol):
    def complete(self, request: dict[str, Any]) -> dict[str, Any]: ...


class ModelError(RuntimeError):
    """Actionable local server or model selection failure."""


class LocalModel:
    def __init__(self, client: httpx.Client, model_id: str):
        self.client = client
        self.model_id = model_id
        self.qwen = "qwen3.5" in model_id.lower()
        self.use_qwen_template = self.qwen
        self.supports_thinking = self.qwen
        self.thinking: bool | None = False if self.qwen else None
        self.max_tokens = 2048

    @classmethod
    def connect(cls, client: httpx.Client, requested: str | None = None):
        response = client.get("/api/v1/models")
        response.raise_for_status()
        loaded = {
            instance["id"]: model
            for model in response.json()["models"]
            if model.get("type") != "embedding"
            for instance in model.get("loaded_instances", [])
        }
        if requested is None and len(loaded) == 1:
            requested = next(iter(loaded))
        if not requested or requested not in loaded:
            raise ModelError(
                "Load one LLM in LM Studio, or select a loaded instance with --model. Loaded: "
                + (", ".join(loaded) or "none")
            )
        selected = cls(client, requested)
        metadata = loaded[requested]
        reasoning = (metadata.get("capabilities") or {}).get("reasoning") or {}
        architecture = metadata.get("architecture")
        if architecture == "qwen3_5":
            selected.use_qwen_template = True
        if architecture in ("gemma4", "qwen3_5") and isinstance(reasoning, dict):
            selected.supports_thinking = {"on", "off"}.issubset(
                reasoning.get("allowed_options") or []
            )
        return selected

    def complete(self, request: dict[str, Any]) -> dict[str, Any]:
        options: dict[str, Any] = {
            "temperature": 0,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        if self.thinking is not None:
            if not self.supports_thinking:
                raise ModelError("Thinking control is not supported for this model.")
            options["reasoning_effort"] = "medium" if self.thinking else "none"
            if self.use_qwen_template:
                options["chat_template_kwargs"] = {"enable_thinking": self.thinking}
        response = self.client.post(
            "/v1/chat/completions", json={**request, **options, "model": self.model_id}
        )
        response.raise_for_status()
        return response.json()


class LocalGemma:
    """Connect lazily: code-only routes never need a running LM Studio server."""

    def complete(self, request: dict[str, Any]) -> dict[str, Any]:
        with local_client() as client:
            model = LocalModel.connect(client, "google/gemma-4-e4b")
            model.thinking = False
            return model.complete(request)


def local_client() -> httpx.Client:
    return httpx.Client(
        base_url="http://127.0.0.1:1234",
        timeout=httpx.Timeout(240, connect=3),
        trust_env=False,
        follow_redirects=False,
    )
