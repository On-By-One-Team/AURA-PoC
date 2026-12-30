"""The chat agent with a scripted fake LLM and the real MCP server (in memory)."""

import json

import httpx
import pytest
from mcp import Client

from aura.client.agent import ChatAgent
from aura.client.llm import LlmClient, LlmSettings
from aura.server import create_server


def tool_call(name: str, arguments: str, call_id: str = "call-1") -> dict:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


def assistant(
    content: str | None = None, tool_calls: list[dict] | None = None
) -> httpx.Response:
    message: dict = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return httpx.Response(200, json={"choices": [{"message": message}]})


class ScriptedLlm:
    """Answers with prepared responses and records every request body."""

    def __init__(self, *responses: httpx.Response) -> None:
        self._responses = list(responses)
        self.bodies: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        return self._responses.pop(0)

    def client(self) -> LlmClient:
        http = httpx.AsyncClient(transport=httpx.MockTransport(self))
        return LlmClient(LlmSettings("https://llm.test/v1", "m"), http)


@pytest.mark.anyio
async def test_the_model_asks_for_plants_and_the_agent_runs_the_real_tool(service):
    llm = ScriptedLlm(
        assistant(tool_calls=[tool_call("list_plants", "{}")]),
        assistant("You have two plants."),
    )
    async with Client(create_server(service)) as mcp:
        agent = ChatAgent(mcp, llm.client())
        assert await agent.ask("which plants do I have?") == "You have two plants."
    tool_message = llm.bodies[1]["messages"][-1]
    assert tool_message["role"] == "tool" and "padua-home" in tool_message["content"]
    assert (agent.stats.llm_calls, agent.stats.tool_calls) == (2, 1)
    assert {t["function"]["name"] for t in llm.bodies[0]["tools"]} == {
        "check_access",
        "list_plants",
        "list_lights",
        "get_light_state",
    }
    assert (
        "plant_id" in llm.bodies[0]["messages"][0]["content"]
    )  # le instructions del server arrivano al modello


@pytest.mark.anyio
async def test_tool_errors_reach_the_model_so_it_can_recover(service):
    wrong = tool_call(
        "get_light_state", '{"plant_id": "padua-home", "light_name": "light"}'
    )
    llm = ScriptedLlm(
        assistant(tool_calls=[wrong]), assistant("Which light do you mean?")
    )
    async with Client(create_server(service)) as mcp:
        answer = await ChatAgent(mcp, llm.client()).ask("is the light on?")
    assert answer == "Which light do you mean?"
    assert llm.bodies[1]["messages"][-1]["content"].startswith("ERROR:")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "name, arguments", [("no_such_tool", "{}"), ("list_plants", "{not json")]
)
async def test_unknown_tools_and_broken_arguments_do_not_crash_the_agent(
    service, name, arguments
):
    llm = ScriptedLlm(
        assistant(tool_calls=[tool_call(name, arguments)]), assistant("sorry")
    )
    async with Client(create_server(service)) as mcp:
        assert await ChatAgent(mcp, llm.client()).ask("x") == "sorry"
    assert llm.bodies[1]["messages"][-1]["content"].startswith("ERROR")


@pytest.mark.anyio
async def test_conversation_history_is_kept_between_questions(service):
    llm = ScriptedLlm(assistant("first"), assistant("second"))
    async with Client(create_server(service)) as mcp:
        agent = ChatAgent(mcp, llm.client())
        await agent.ask("one")
        await agent.ask("two")
    assert [m["role"] for m in llm.bodies[1]["messages"]] == [
        "system",
        "user",
        "assistant",
        "user",
    ]


@pytest.mark.anyio
async def test_a_model_stuck_in_tool_calls_is_stopped(service):
    loop = [assistant(tool_calls=[tool_call("list_plants", "{}")]) for _ in range(3)]
    llm = ScriptedLlm(*loop)
    async with Client(create_server(service)) as mcp:
        answer = await ChatAgent(mcp, llm.client(), max_steps=3).ask("x")
    assert "Stopped after 3 steps" in answer
