"""Entry point of `aura-chat`: talk to your plant through a (possibly free) LLM and the AURA server."""

import argparse
import asyncio
import logging
import sys

from mcp import Client

from aura.client.agent import ChatAgent
from aura.client.llm import LlmClient, LlmSettings
from aura.errors import AuraError

DEFAULT_MCP_URL = "http://127.0.0.1:8000/mcp"


def _print_stats(agent: ChatAgent) -> None:
    s = agent.stats
    print(
        f"[stats] llm_calls={s.llm_calls} ({s.llm_seconds:.1f}s)  tool_calls={s.tool_calls} ({s.tool_seconds:.2f}s)"
    )


async def _run(url: str, question: str | None) -> None:
    llm = LlmClient(LlmSettings.from_env())
    async with Client(url) as mcp:
        agent = ChatAgent(mcp, llm)
        if question:
            print(await agent.ask(question))
            _print_stats(agent)
            return
        print("AURA chat. Empty line or Ctrl+D to quit.")
        while True:
            try:
                text = (await asyncio.to_thread(input, "you> ")).strip()
            except EOFError:
                break
            if not text:
                break
            print(await agent.ask(text))
            _print_stats(agent)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Chat with an AURA MCP server using an OpenAI-compatible LLM."
    )
    parser.add_argument(
        "--url", default=DEFAULT_MCP_URL, help="MCP server URL (streamable HTTP)"
    )
    parser.add_argument("--ask", help="ask a single question and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    try:
        asyncio.run(_run(args.url, args.ask))
    except AuraError as e:
        raise SystemExit(f"Error: {e}") from e
