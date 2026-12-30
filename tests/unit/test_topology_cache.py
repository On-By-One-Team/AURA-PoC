from aura.cache import TopologyCache
from aura.models import LightInfo

LIGHTS = [LightInfo("A", "room", "dp1")]


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def loader_counting(counter: list[int]):
    def load() -> list[LightInfo]:
        counter.append(1)
        return LIGHTS

    return load


def test_second_call_is_served_from_cache():
    calls: list[int] = []
    cache = TopologyCache(60, Clock())
    for _ in range(3):
        cache.get_or_load("u", "p", loader_counting(calls))
    assert len(calls) == 1


def test_entry_expires_after_ttl():
    calls: list[int] = []
    clock = Clock()
    cache = TopologyCache(60, clock)
    cache.get_or_load("u", "p", loader_counting(calls))
    clock.now = 61
    cache.get_or_load("u", "p", loader_counting(calls))
    assert len(calls) == 2


def test_users_never_share_entries():
    calls: list[int] = []
    cache = TopologyCache(60, Clock())
    cache.get_or_load("alice", "p", loader_counting(calls))
    cache.get_or_load("bob", "p", loader_counting(calls))
    assert len(calls) == 2


def test_invalidate_one_plant_or_everything():
    calls: list[int] = []
    cache = TopologyCache(60, Clock())
    for plant in ("p1", "p2"):
        cache.get_or_load("u", plant, loader_counting(calls))
    cache.invalidate("p1")
    cache.get_or_load("u", "p1", loader_counting(calls))
    cache.get_or_load("u", "p2", loader_counting(calls))
    assert len(calls) == 3
    cache.invalidate()
    cache.get_or_load("u", "p2", loader_counting(calls))
    assert len(calls) == 4


def test_ttl_zero_disables_the_cache():
    calls: list[int] = []
    cache = TopologyCache(0, Clock())
    cache.get_or_load("u", "p", loader_counting(calls))
    cache.get_or_load("u", "p", loader_counting(calls))
    assert len(calls) == 2
