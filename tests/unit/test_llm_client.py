import httpx
import pytest

from aura.client.llm import LlmClient, LlmError, LlmSettings
from aura.errors import ConfigurationError

SETTINGS = LlmSettings("https://llm.test/v1", "some-model", "SECRET-KEY")


def make_llm(handler, settings=SETTINGS) -> LlmClient:
    return LlmClient(
        settings, httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


@pytest.mark.anyio
async def test_complete_returns_the_assistant_message_and_sends_auth():
    seen = {}

    def handler(request):
        seen["auth"], seen["url"] = (
            request.headers.get("Authorization"),
            str(request.url),
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"role": "assistant", "content": "hi"}}]}
        )

    reply = await make_llm(handler).complete([{"role": "user", "content": "x"}], [])
    assert reply["content"] == "hi"
    assert seen == {
        "auth": "Bearer SECRET-KEY",
        "url": "https://llm.test/v1/chat/completions",
    }


@pytest.mark.anyio
async def test_no_authorization_header_without_api_key():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    await make_llm(handler, LlmSettings("https://llm.test/v1", "m")).complete([], [])
    assert seen["auth"] is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    "response, text",
    [
        (httpx.Response(429), "rate limit"),
        (httpx.Response(500), "500"),
        (httpx.Response(200, json={}), "format"),
    ],
)
async def test_provider_failures_become_llm_errors(response, text):
    with pytest.raises(LlmError, match=text):
        await make_llm(lambda r: response).complete([], [])


def test_settings_from_env_and_missing_values():
    settings = LlmSettings.from_env(
        {"AURA_LLM_BASE_URL": "http://localhost:11434/v1/", "AURA_LLM_MODEL": "m"}
    )
    assert settings.base_url == "http://localhost:11434/v1" and settings.api_key is None
    assert "SECRET" not in repr(SETTINGS)
    with pytest.raises(ConfigurationError, match="AURA_LLM_MODEL"):
        LlmSettings.from_env({"AURA_LLM_BASE_URL": "x"})
