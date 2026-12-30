"""Chat agent: connects an LLM to the AURA MCP server through an MCP client.

The LLM chooses which tool to call; AURA validates and executes. Statistics (LLM calls, tool
calls, latency) are collected because Vimar asked to note the real limits of the integration.
"""

import json
import logging
import time
from dataclasses import dataclass
from typing import Any

from mcp import Client
from mcp.types import TextContent

from aura.client.llm import LlmClient

logger = logging.getLogger("aura.client")

MAX_STEPS = 8
BASE_PROMPT = (
    "You are a smart-home assistant. Use the provided tools to read the plant: never invent plants, "
    "rooms or lights. Reply in the language of the user, briefly."
)


@dataclass
class ChatStats:
    llm_calls: int = 0
    tool_calls: int = 0
    llm_seconds: float = 0.0
    tool_seconds: float = 0.0


class ChatAgent:
    def __init__(
        self, mcp_client: Client, llm: LlmClient, max_steps: int = MAX_STEPS
    ) -> None:
        self._mcp = mcp_client
        self._llm = llm
        self._max_steps = max_steps
        self._tools: list[dict[str, Any]] | None = None
        self._messages: list[dict[str, Any]] = []
        self.stats = ChatStats()

    async def ask(self, user_text: str) -> str:
        """Answer one user message, running as many tool calls as the model needs."""
        await self._prepare()
        self._messages.append({"role": "user", "content": user_text})
        for _ in range(self._max_steps):
            started = time.perf_counter()
            reply = await self._llm.complete(self._messages, self._tools or [])
            self.stats.llm_calls += 1
            self.stats.llm_seconds += time.perf_counter() - started
            self._messages.append(reply)
            tool_calls = reply.get("tool_calls") or []
            if not tool_calls:
                return reply.get("content") or ""
            for call in tool_calls:
                self._messages.append(await self._run_tool_call(call))
        return f"Stopped after {self._max_steps} steps without a final answer."

    async def _prepare(self) -> None:
        if self._tools is not None:
            return
        listed = (await self._mcp.list_tools()).tools
        # Formato "function calling" comune a tutti i provider compatibili OpenAI.
        self._tools = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description or "",
                    "parameters": t.input_schema,
                },
            }
            for t in listed
        ]
        system = BASE_PROMPT + (
            "\n\n" + self._mcp.instructions if self._mcp.instructions else ""
        )
        self._messages.append({"role": "system", "content": system})

    async def _run_tool_call(self, call: dict[str, Any]) -> dict[str, Any]:
        name = call.get("function", {}).get("name", "")
        started = time.perf_counter()
        try:
            arguments = json.loads(call["function"].get("arguments") or "{}")
            result = await self._mcp.call_tool(name, arguments)
            first = result.content[0] if result.content else None
            first_text = first.text if isinstance(first, TextContent) else ""
            if result.is_error:
                content = "ERROR: " + (first_text or "unknown error")
            elif result.structured_content is not None:
                content = json.dumps(result.structured_content, ensure_ascii=False)
            else:
                content = first_text

        except Exception as e:  # confine: ogni problema diventa un messaggio che il modello puo' leggere
            content = f"ERROR: tool call failed ({type(e).__name__}): {e}"
        elapsed = time.perf_counter() - started
        self.stats.tool_calls += 1
        self.stats.tool_seconds += elapsed
        logger.info(
            "tool_call=%s duration_ms=%.0f error=%s",
            name,
            elapsed * 1000,
            content.startswith("ERROR"),
        )
        return {"role": "tool", "tool_call_id": call.get("id", ""), "content": content}
