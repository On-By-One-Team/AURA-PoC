"""Minimal client for OpenAI-compatible chat APIs (Ollama, Gemini, Groq, OpenRouter, ...).

AURA itself stays independent of any provider: only this optional test client talks to an LLM.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Self

import httpx

from aura.errors import AuraError, ConfigurationError

LLM_TIMEOUT_SECONDS = 90.0


class LlmError(AuraError):
    """The LLM provider failed or answered with an unexpected format."""


@dataclass(frozen=True)
class LlmSettings:
    base_url: str
    model: str
    api_key: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Self:
        source = os.environ if env is None else env
        missing = [
            v for v in ("AURA_LLM_BASE_URL", "AURA_LLM_MODEL") if not source.get(v)
        ]
        if missing:
            raise ConfigurationError(
                f"Missing environment variables: {', '.join(missing)}"
            )
        return cls(
            source["AURA_LLM_BASE_URL"].rstrip("/"),
            source["AURA_LLM_MODEL"],
            source.get("AURA_LLM_API_KEY") or None,
        )


class LlmClient:
    def __init__(
        self, settings: LlmSettings, client: httpx.AsyncClient | None = None
    ) -> None:
        self._settings = settings
        self._client = client or httpx.AsyncClient(timeout=LLM_TIMEOUT_SECONDS)

    async def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Send the conversation and return the assistant message (text and/or tool_calls)."""
        headers = {"Content-Type": "application/json"}
        if self._settings.api_key:
            headers["Authorization"] = f"Bearer {self._settings.api_key}"
        payload = {
            "model": self._settings.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
        }
        try:
            response = await self._client.post(
                f"{self._settings.base_url}/chat/completions",
                json=payload,
                headers=headers,
            )
        except httpx.HTTPError as e:
            raise LlmError(f"LLM endpoint unreachable: {type(e).__name__}") from e
        if response.status_code == 429:
            raise LlmError(
                "LLM rate limit reached (typical of free tiers): wait a bit and retry"
            )
        if response.status_code != 200:
            raise LlmError(f"LLM endpoint answered {response.status_code}")
        try:
            return response.json()["choices"][0]["message"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise LlmError("Unexpected LLM response format") from e
