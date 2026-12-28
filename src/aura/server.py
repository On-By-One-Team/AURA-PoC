"""MCP server: thin layer that exposes LightService as MCP Tools (no Resources, by design).

With the stdio transport stdout carries the protocol: never print() here, use logging (stderr).
"""

import functools
import logging
import sys
import time
from collections.abc import Callable
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from aura.backends.base import KnxBackend
from aura.backends.fake import FakeBackend
from aura.cache import TopologyCache
from aura.config import Settings
from aura.errors import AuraError
from aura.light_service import LightService
from aura.models import AccessInfo, LightState, Plant

logger = logging.getLogger("aura.server")

READ_ONLY = ToolAnnotations(read_only_hint=True)

INSTRUCTIONS = (
    "AURA gives access to smart-home plants (Vimar KNX IoT). Hierarchy: plant -> room -> light. "
    "Call list_plants first to get a plant_id. If the account has several plants and the user did not "
    "choose one, ask which. The server keeps no 'active plant': remember the chosen one in the "
    "conversation and pass plant_id explicitly in every call. Never invent plant_ids or light names: "
    "use list_lights if unsure. If a request is ambiguous, ask the user."
)


def _report_errors(func: Callable[..., Any]) -> Callable[..., Any]:
    """Turn application errors into MCP tool errors and log name, outcome and duration of each call."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        status = "ok"
        try:
            return func(*args, **kwargs)
        except AuraError as e:
            status = "error"
            raise ToolError(str(e)) from e
        except Exception:
            # Errore imprevisto: dettagli nel log del server, mai al modello.
            status = "crash"
            logger.exception("Unexpected error in tool %s", func.__name__)
            raise ToolError("Internal server error: see the server log") from None
        finally:
            logger.info(
                "tool=%s status=%s duration_ms=%.0f",
                func.__name__,
                status,
                (time.perf_counter() - started) * 1000,
            )

    return wrapper


def create_server(service: LightService) -> MCPServer:
    """Build the MCP server around a service (dependency injection keeps tests simple)."""
    mcp = MCPServer("aura", instructions=INSTRUCTIONS)

    @mcp.tool(annotations=READ_ONLY)
    @_report_errors
    def check_access() -> AccessInfo:
        """Check that AURA is authenticated towards the KNX backend (use case: access).

        When to use: first call of a conversation, or when another tool reports an access problem.
        Authentication is handled by the server; this tool never returns tokens or credentials.

        Returns: is_authenticated, user (if known) and backend (simulated or real).
        Errors: login expired or backend unreachable (the message says whether to log in again).
        """
        return service.check_access()

    @mcp.tool(annotations=READ_ONLY)
    @_report_errors
    def list_plants() -> list[Plant]:
        """List the plants (homes) associated with the authenticated user.

        When to use: to discover which plants exist and to get the plant_id required by other tools.
        If there are several plants and the user has not chosen, ask which one to use.

        Returns: a list of {plant_id, name}.
        Errors: authentication failure or backend unreachable.
        """
        return service.list_plants()

    @mcp.tool(annotations=READ_ONLY)
    @_report_errors
    def list_lights(plant_id: str, room: str = "") -> list[LightState]:
        """List the lights of a plant with their current state (on/off).

        When to use: to see which lights exist or which are on, or to learn exact light names.
        Names are the ones configured in the plant and may not be in English.

        Args:
            plant_id: plant identifier returned by list_plants.
            room: optional room name; leave empty for all rooms.

        Returns: a list of {name, room, is_on}.
        Errors: unknown plant_id or room (the message lists the valid ones).
        """
        return service.list_lights(plant_id, room)

    @mcp.tool(annotations=READ_ONLY)
    @_report_errors
    def get_light_state(plant_id: str, light_name: str) -> LightState:
        """Read the current state (on/off) of ONE light (use case: read a light).

        When to use: for questions like "is the kitchen light on?". The light is found by name
        (or room); the server never picks one at random.

        Args:
            plant_id: plant identifier returned by list_plants.
            light_name: name, part of the name or room of the light, e.g. "kitchen light".

        Returns: {name, room, is_on}.
        Errors: unknown plant; no light matches (the message lists the available ones);
        several lights match (ambiguous: ask the user which one).
        """
        return service.get_light_state(plant_id, light_name)

    return mcp


def build_backend(settings: Settings) -> KnxBackend:
    if settings.backend == "knx":
        from aura.backends.knx_api import (
            KnxApiBackend,
        )  # import tardivo: serve solo con le API reali

        return KnxApiBackend()
    return FakeBackend()


def main() -> None:
    """Entry point of `aura-server`."""
    settings = Settings.from_env()
    logging.basicConfig(
        level=settings.log_level,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    service = LightService(
        build_backend(settings), TopologyCache(settings.cache_ttl_seconds)
    )
    server = create_server(service)
    logger.info(
        "Starting AURA: backend=%s transport=%s", settings.backend, settings.transport
    )
    if settings.transport == "http":
        server.run(
            "streamable-http", host=settings.host, port=settings.port
        )  # endpoint: /mcp
    else:
        server.run()
