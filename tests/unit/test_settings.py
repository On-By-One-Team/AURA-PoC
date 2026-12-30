import pytest

from aura.config import Settings
from aura.errors import ConfigurationError


def test_defaults():
    assert Settings.from_env({}) == Settings()


def test_overrides():
    settings = Settings.from_env(
        {
            "AURA_BACKEND": "KNX",
            "AURA_TRANSPORT": "http",
            "AURA_PORT": "9000",
            "AURA_LOG_LEVEL": "debug",
            "AURA_CACHE_TTL_SECONDS": "0",
        }
    )
    assert (
        settings.backend,
        settings.transport,
        settings.port,
        settings.log_level,
        settings.cache_ttl_seconds,
    ) == (
        "knx",
        "http",
        9000,
        "DEBUG",
        0.0,
    )


@pytest.mark.parametrize(
    "env",
    [
        {"AURA_BACKEND": "mongo"},
        {"AURA_TRANSPORT": "carrier-pigeon"},
        {"AURA_PORT": "abc"},
        {"AURA_PORT": "70000"},
        {"AURA_LOG_LEVEL": "LOUD"},
        {"AURA_CACHE_TTL_SECONDS": "-1"},
    ],
)
def test_invalid_settings_are_rejected(env):
    with pytest.raises(ConfigurationError):
        Settings.from_env(env)
