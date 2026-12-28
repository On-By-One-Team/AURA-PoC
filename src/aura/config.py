"""Server settings, read from AURA_* environment variables (see config.env.example)."""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self

from aura.errors import ConfigurationError

VALID_BACKENDS = ("fake", "knx")
VALID_TRANSPORTS = ("stdio", "http")


@dataclass(frozen=True)
class Settings:
    backend: str = "fake"
    transport: str = "stdio"
    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"
    cache_ttl_seconds: float = 300.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Self:
        source = os.environ if env is None else env
        defaults = cls()
        backend = source.get("AURA_BACKEND", defaults.backend).lower()
        transport = source.get("AURA_TRANSPORT", defaults.transport).lower()
        log_level = source.get("AURA_LOG_LEVEL", defaults.log_level).upper()
        if backend not in VALID_BACKENDS:
            raise ConfigurationError(
                f"AURA_BACKEND must be one of {VALID_BACKENDS}, got '{backend}'"
            )
        if transport not in VALID_TRANSPORTS:
            raise ConfigurationError(
                f"AURA_TRANSPORT must be one of {VALID_TRANSPORTS}, got '{transport}'"
            )
        if not isinstance(logging.getLevelName(log_level), int):
            raise ConfigurationError(
                f"AURA_LOG_LEVEL is not a valid logging level: '{log_level}'"
            )
        try:
            port = int(source.get("AURA_PORT", defaults.port))
            ttl = float(
                source.get("AURA_CACHE_TTL_SECONDS", defaults.cache_ttl_seconds)
            )
        except ValueError as e:
            raise ConfigurationError(
                "AURA_PORT must be an integer and AURA_CACHE_TTL_SECONDS a number"
            ) from e
        if not 1 <= port <= 65535:
            raise ConfigurationError(f"AURA_PORT out of range: {port}")
        if ttl < 0:
            raise ConfigurationError("AURA_CACHE_TTL_SECONDS must not be negative")
        return cls(
            backend,
            transport,
            source.get("AURA_HOST", defaults.host),
            port,
            log_level,
            ttl,
        )
