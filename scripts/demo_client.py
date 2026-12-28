"""PoC demo: an MCP client connects to the running server and shows the three use cases.

Terminal 1:  AURA_TRANSPORT=http uv run aura-server
Terminal 2:  uv run scripts/demo_client.py
There is no LLM here: the sequence is written by hand, a model would choose it by itself.
"""

import asyncio
import json
import sys

from mcp import Client
from mcp.types import TextContent

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/mcp"


async def call(client: Client, title: str, tool_name: str, **arguments: str) -> None:
    print(f"\n=== {title}\n>>> {tool_name}({arguments})")
    result = await client.call_tool(tool_name, arguments)
    if result.is_error:
        first = result.content[0] if result.content else None
        text = first.text if isinstance(first, TextContent) else ""
        print("ERROR (handled):", text)
    else:
        print(json.dumps(result.structured_content, ensure_ascii=False, indent=2))


async def main() -> None:
    async with Client(URL) as client:
        print("Connected. Protocol:", client.protocol_version)
        # Discovery: il client scopre i tool senza conoscerli in anticipo.
        print("Discovered tools:", [t.name for t in (await client.list_tools()).tools])

        await call(client, "Use case 1: access", "check_access")
        await call(client, "Use case 2: plants of the account", "list_plants")
        await call(
            client,
            "Use case 3: state of one light",
            "get_light_state",
            plant_id="padua-home",
            light_name="kitchen light",
        )
        await call(
            client,
            "Use case 3, error: ambiguous light",
            "get_light_state",
            plant_id="padua-home",
            light_name="light",
        )
        await call(
            client,
            "Use case 3, error: unknown light",
            "get_light_state",
            plant_id="padua-home",
            light_name="garage",
        )


if __name__ == "__main__":
    asyncio.run(main())
