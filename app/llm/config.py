"""Server-side model configuration. Secrets never enter the browser payload."""
from __future__ import annotations

from dataclasses import dataclass, field
import os
import re
from typing import Mapping
from urllib.parse import urlsplit

PROVIDERS = ("disabled", "openai", "anthropic", "gemini", "azure", "openai_compatible")
DEFAULT_URLS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
}
KEY_VARIABLES = {
    "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY", "azure": "AZURE_OPENAI_API_KEY",
}


@dataclass(frozen=True)
class LLMConfig:
    provider: str = "disabled"
    model: str = ""
    base_url: str = ""
    api_key: str = field(default="", repr=False)
    timeout_seconds: float = 30.0
    max_output_tokens: int = 2500
    max_context_characters: int = 32000
    max_passages: int = 12
    allow_local_http: bool = False
    configuration_issues: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "LLMConfig":
        env = os.environ if environ is None else environ
        provider = env.get("MP_LLM_PROVIDER", "disabled").strip().lower()
        provider = {"none": "disabled", "azure_openai": "azure", "compatible": "openai_compatible"}.get(provider, provider)
        issues: list[str] = []

        def number(name: str, default: float, lower: float, upper: float, integer: bool = False):
            try:
                value = int(env.get(name, str(int(default)))) if integer else float(env.get(name, str(default)))
                if not lower <= value <= upper:
                    raise ValueError
                return value
            except (TypeError, ValueError, OverflowError):
                issues.append(f"{name} is outside its supported range.")
                return int(default) if integer else default

        timeout = number("MP_LLM_TIMEOUT_SECONDS", 30, 2, 90)
        tokens = number("MP_LLM_MAX_OUTPUT_TOKENS", 2500, 256, 8192, True)
        context = number("MP_LLM_MAX_CONTEXT_CHARACTERS", 32000, 4000, 64000, True)
        passages = number("MP_LLM_MAX_PASSAGES", 12, 2, 24, True)
        model = env.get("MP_LLM_MODEL", "").strip()
        url = env.get("MP_LLM_BASE_URL", "").strip().rstrip("/") or DEFAULT_URLS.get(provider, "")
        if provider == "azure" and not url:
            endpoint = env.get("AZURE_OPENAI_ENDPOINT", "").strip().rstrip("/")
            if endpoint:
                url = endpoint if endpoint.endswith("/openai/v1") else endpoint + "/openai/v1"
        key = env.get("MP_LLM_API_KEY", "").strip() or env.get(KEY_VARIABLES.get(provider, "_MP_UNUSED_KEY"), "").strip()
        local_http = env.get("MP_LLM_ALLOW_LOCAL_HTTP", "").strip().lower() in {"1", "true", "yes"}
        if provider not in PROVIDERS:
            issues.append("MP_LLM_PROVIDER is not supported.")
        if provider != "disabled":
            if not model or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,159}", model):
                issues.append("Set MP_LLM_MODEL to an available model or deployment name.")
            if not key and not (provider == "openai_compatible" and local_http):
                issues.append("A server-side API credential is required for the selected provider.")
            try:
                parts = urlsplit(url)
                valid_http = (local_http and parts.scheme == "http" and parts.hostname in {"127.0.0.1", "localhost", "::1"})
                if (not url or not parts.hostname or (parts.scheme != "https" and not valid_http)
                        or parts.username or parts.password or parts.query or parts.fragment):
                    raise ValueError
                if parts.port is not None and not 1 <= parts.port <= 65535:
                    raise ValueError
            except ValueError:
                issues.append("MP_LLM_BASE_URL must be an HTTPS API base without credentials, query or fragment.")
        return cls(provider, model, url, key, timeout, tokens, context, passages, local_http, tuple(issues))

    @property
    def enabled(self) -> bool:
        return self.provider != "disabled"

    @property
    def configured(self) -> bool:
        return (self.enabled and self.provider in PROVIDERS and not self.configuration_issues
                and bool(self.model and self.base_url)
                and bool(self.api_key or (self.provider == "openai_compatible" and self.allow_local_http)))

