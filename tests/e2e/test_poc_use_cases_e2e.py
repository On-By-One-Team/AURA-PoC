"""End to end: a real server process over HTTP and an MCP client, the three PoC use cases."""

import os
import socket
import subprocess
import sys
import time

import pytest
from mcp import Client


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
async def server_url():
    port = _free_port()
    env = {
        **os.environ,
        "AURA_TRANSPORT": "http",
        "AURA_PORT": str(port),
        "AURA_BACKEND": "fake",
        "AURA_LOG_LEVEL": "WARNING",
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "aura"], env=env, stderr=subprocess.DEVNULL
    )
    url = f"http://127.0.0.1:{port}/mcp"
    try:
        deadline = time.monotonic() + 20
        while True:
            try:
                async with Client(url) as client:
                    await client.list_tools()
                break
            except Exception:  # il server non e' ancora pronto: riprova
                if time.monotonic() > deadline or process.poll() is not None:
                    raise
                time.sleep(0.3)
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.mark.anyio
async def test_use_case_1_access(server_url):
    async with Client(server_url) as client:
        result = await client.call_tool("check_access", {})
    assert result.structured_content["is_authenticated"] is True


@pytest.mark.anyio
async def test_use_case_2_plants_of_the_account(server_url):
    async with Client(server_url) as client:
        result = await client.call_tool("list_plants", {})
    assert [p["plant_id"] for p in result.structured_content["result"]] == [
        "padua-home",
        "sea-house",
    ]


@pytest.mark.anyio
async def test_use_case_3_light_state_and_explicit_errors(server_url):
    async with Client(server_url) as client:
        ok = await client.call_tool(
            "get_light_state", {"plant_id": "padua-home", "light_name": "kitchen light"}
        )
        ambiguous = await client.call_tool(
            "get_light_state", {"plant_id": "padua-home", "light_name": "light"}
        )
    assert ok.structured_content["is_on"] is True
    assert ambiguous.is_error
