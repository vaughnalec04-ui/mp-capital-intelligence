"""HTTP adapters behind one structured-generation boundary.

No provider SDK is required. Only trusted process configuration chooses an endpoint.
Requests never follow redirects, and API response bodies are never included in errors.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any
from urllib.parse import quote

import httpx

from .config import LLMConfig

FAILURE_MESSAGES = {
    "disabled": "No model provider is enabled. Local evidence remains available.",
    "not_configured": "The model connection is not fully configured. Local evidence remains available.",
    "timeout": "The model request timed out. Local evidence remains available.",
    "connection_error": "The model service could not be reached. Local evidence remains available.",
    "rate_limited": "The model service is rate-limited. Retry later; local evidence remains available.",
    "authentication_error": "The model credential was not accepted. Check the server configuration.",
    "provider_error": "The model service returned an error. Local evidence remains available.",
    "invalid_response": "The model response could not be validated. Local evidence is shown instead.",
    "refusal": "The model did not return a usable answer. Local evidence remains available.",
    "citation_validation": "The model's evidence references failed validation. Local evidence is shown instead.",
    "busy": "Another model request is running. Local evidence remains available; retry shortly.",
}


class ModelFailure(Exception):
    def __init__(self, code: str):
        self.code = code if code in FAILURE_MESSAGES else "provider_error"
        super().__init__(FAILURE_MESSAGES[self.code])


@dataclass(frozen=True)
class ModelResult:
    data: dict[str, Any]
    usage: dict[str, int]


def _strict_json(text: str) -> dict:
    def reject_constant(_: str):
        raise ValueError("Non-finite value")
    def unique(pairs):
        output = {}
        for key, value in pairs:
            if key in output:
                raise ValueError("Duplicate JSON key")
            output[key] = value
        return output
    if len(text) > 120_000:
        raise ModelFailure("invalid_response")
    try:
        value = json.loads(text, parse_constant=reject_constant, object_pairs_hook=unique)
    except (ValueError, TypeError) as exc:
        raise ModelFailure("invalid_response") from exc
    if not isinstance(value, dict):
        raise ModelFailure("invalid_response")
    return value


class StructuredProvider:
    """One request, one validated JSON result; no autonomous tool calls or retries."""
    def __init__(self, config: LLMConfig, *, transport: httpx.BaseTransport | None = None):
        self.config = config
        self.transport = transport

    def _request(self, system: str, user: str, schema: dict, name: str):
        c = self.config
        headers = {"Content-Type": "application/json"}
        if c.provider in {"openai", "azure"}:
            headers["api-key" if c.provider == "azure" else "Authorization"] = c.api_key if c.provider == "azure" else "Bearer " + c.api_key
            body = {"model": c.model, "instructions": system, "input": user, "store": False,
                    "max_output_tokens": c.max_output_tokens,
                    "text": {"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema}}}
            return c.base_url + "/responses", headers, body
        if c.provider == "openai_compatible":
            if c.api_key:
                headers["Authorization"] = "Bearer " + c.api_key
            body = {"model": c.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "max_tokens": c.max_output_tokens,
                    "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}}
            return c.base_url + "/chat/completions", headers, body
        if c.provider == "anthropic":
            headers.update({"x-api-key": c.api_key, "anthropic-version": "2023-06-01"})
            body = {"model": c.model, "system": system, "max_tokens": c.max_output_tokens,
                    "messages": [{"role": "user", "content": user}],
                    "output_config": {"format": {"type": "json_schema", "schema": schema}}}
            return c.base_url + "/messages", headers, body
        if c.provider == "gemini":
            headers["x-goog-api-key"] = c.api_key
            model = c.model.removeprefix("models/")
            body = {"systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": [{"text": user}]}],
                    "generationConfig": {"maxOutputTokens": c.max_output_tokens,
                                         "responseMimeType": "application/json", "responseJsonSchema": schema}}
            return c.base_url + "/models/" + quote(model, safe="-._") + ":generateContent", headers, body
        raise ModelFailure("not_configured")

    def _extract(self, payload: dict) -> tuple[str, dict]:
        provider = self.config.provider
        if provider in {"openai", "azure"}:
            if payload.get("status") in {"incomplete", "failed", "cancelled"}:
                raise ModelFailure("invalid_response")
            pieces = []
            for item in payload.get("output", []):
                if not isinstance(item, dict):
                    continue
                for block in item.get("content", []):
                    if block.get("type") == "refusal":
                        raise ModelFailure("refusal")
                    if block.get("type") == "output_text":
                        pieces.append(block.get("text", ""))
            text = "".join(pieces) or payload.get("output_text", "")
            return text, payload.get("usage") or {}
        if provider == "anthropic":
            if payload.get("stop_reason") in {"refusal", "max_tokens"}:
                raise ModelFailure("refusal" if payload["stop_reason"] == "refusal" else "invalid_response")
            return "".join(x.get("text", "") for x in payload.get("content", []) if x.get("type") == "text"), payload.get("usage") or {}
        if provider == "gemini":
            candidates = payload.get("candidates", [])
            if not candidates or payload.get("promptFeedback", {}).get("blockReason"):
                raise ModelFailure("refusal")
            candidate = candidates[0]
            if candidate.get("finishReason") not in {None, "STOP"}:
                raise ModelFailure("refusal" if candidate.get("finishReason") in {"SAFETY", "PROHIBITED_CONTENT", "RECITATION"} else "invalid_response")
            return "".join(x.get("text", "") for x in candidate.get("content", {}).get("parts", []) if not x.get("thought")), payload.get("usageMetadata") or {}
        choices = payload.get("choices", [])
        if not choices:
            raise ModelFailure("invalid_response")
        item = choices[0]
        if item.get("finish_reason") not in {None, "stop"} or item.get("message", {}).get("refusal"):
            raise ModelFailure("refusal")
        return item.get("message", {}).get("content", ""), payload.get("usage") or {}

    def complete(self, *, system: str, user: str, schema: dict, name: str = "grounded_answer") -> ModelResult:
        if not self.config.enabled:
            raise ModelFailure("disabled")
        if not self.config.configured:
            raise ModelFailure("not_configured")
        url, headers, body = self._request(system, user, schema, name)
        try:
            with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False,
                              transport=self.transport, trust_env=False) as client:
                response = client.post(url, headers=headers, json=body)
        except httpx.TimeoutException as exc:
            raise ModelFailure("timeout") from exc
        except httpx.HTTPError as exc:
            raise ModelFailure("connection_error") from exc
        if response.status_code == 429:
            raise ModelFailure("rate_limited")
        if response.status_code in {401, 403}:
            raise ModelFailure("authentication_error")
        if not 200 <= response.status_code < 300:
            raise ModelFailure("provider_error")
        if len(response.content) > 1_000_000:
            raise ModelFailure("invalid_response")
        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError
            text, raw_usage = self._extract(payload)
            if not isinstance(text, str):
                raise ValueError
            usage = {k: v for k, v in raw_usage.items() if k in {
                "input_tokens", "output_tokens", "total_tokens", "prompt_tokens", "completion_tokens",
                "promptTokenCount", "candidatesTokenCount", "totalTokenCount"} and isinstance(v, int) and not isinstance(v, bool) and v >= 0}
            return ModelResult(_strict_json(text), usage)
        except ModelFailure:
            raise
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ModelFailure("invalid_response") from exc
