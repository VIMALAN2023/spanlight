"""Environment-driven settings shared by every Spanlight service."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
GEMINI_DEFAULT_MODEL = "gemini-3.5-flash-lite"


def _provider() -> str:
    return os.getenv("SPANLIGHT_LLM_PROVIDER", "simulated").strip().lower()


def _base_url() -> str | None:
    url = os.getenv("SPANLIGHT_LLM_BASE_URL")
    if not url and _provider() == "gemini":
        return GEMINI_BASE_URL
    return url


def _model_override() -> str | None:
    model = os.getenv("SPANLIGHT_LLM_MODEL")
    if not model and _provider() == "gemini":
        # The per-agent defaults in apps.py name OpenAI/Anthropic models, which Gemini can't serve.
        return GEMINI_DEFAULT_MODEL
    return model


@dataclass(frozen=True)
class Settings:
    # LLM provider:
    #   "simulated" (default) needs no key.
    #   "gemini" calls Google Gemini; base URL and model default to Gemini's.
    #   "openai" calls any OpenAI-compatible endpoint (OpenAI, Ollama, vLLM, LiteLLM...).
    llm_provider: str = field(default_factory=_provider)
    llm_base_url: str | None = field(default_factory=_base_url)
    llm_api_key: str | None = field(default_factory=lambda: os.getenv("SPANLIGHT_LLM_API_KEY"))
    # When set, every agent uses this model instead of the per-agent defaults in apps.py.
    llm_model_override: str | None = field(default_factory=_model_override)

    # Record prompt/answer previews on spans. Turn off where content must not leave the service.
    capture_content: bool = field(default_factory=lambda: _bool("SPANLIGHT_CAPTURE_CONTENT", True))
    content_max_chars: int = field(default_factory=lambda: int(os.getenv("SPANLIGHT_CONTENT_MAX_CHARS", "600")))

    tools_url: str = field(default_factory=lambda: os.getenv("SPANLIGHT_TOOLS_URL", "http://localhost:8100/mcp"))

    clickhouse_host: str = field(default_factory=lambda: os.getenv("SPANLIGHT_CLICKHOUSE_HOST", "localhost"))
    clickhouse_port: int = field(default_factory=lambda: int(os.getenv("SPANLIGHT_CLICKHOUSE_PORT", "8123")))
    clickhouse_user: str = field(default_factory=lambda: os.getenv("SPANLIGHT_CLICKHOUSE_USER", "default"))
    clickhouse_password: str = field(default_factory=lambda: os.getenv("SPANLIGHT_CLICKHOUSE_PASSWORD", ""))
    clickhouse_database: str = field(default_factory=lambda: os.getenv("SPANLIGHT_CLICKHOUSE_DB", "otel"))

    environment: str = field(default_factory=lambda: os.getenv("SPANLIGHT_ENV", "demo"))

    @property
    def uses_real_llm(self) -> bool:
        """True when a real model (Gemini or any OpenAI-compatible endpoint) is configured."""
        return self.llm_provider in {"gemini", "openai"}

    @property
    def default_model(self) -> str:
        """Model for the judge and the copilot summary when none is set explicitly."""
        return self.llm_model_override or "gpt-4.1-mini"


def get_settings() -> Settings:
    return Settings()
