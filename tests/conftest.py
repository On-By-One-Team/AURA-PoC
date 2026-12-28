import pytest

from aura.backends.fake import FakeBackend
from aura.cache import TopologyCache
from aura.light_service import LightService


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def backend() -> FakeBackend:
    return FakeBackend()


@pytest.fixture
def service(backend: FakeBackend) -> LightService:
    return LightService(backend, TopologyCache(ttl_seconds=60))
