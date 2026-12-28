"""Small TTL cache for plant topology (rooms and lights), as suggested by Vimar.

It is an optimisation, not server state: light STATES are never cached.
"""

import threading
import time
from collections.abc import Callable

from aura.models import LightInfo


class TopologyCache:
    def __init__(
        self, ttl_seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, str], tuple[float, list[LightInfo]]] = {}

    def get_or_load(
        self, user_key: str, plant_id: str, loader: Callable[[], list[LightInfo]]
    ) -> list[LightInfo]:
        """Return the cached topology of (user, plant), calling `loader` on a miss or expiry."""
        key = (
            user_key,
            plant_id,
        )  # la chiave include l'utente: mai condividere dati tra utenti
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
        if entry is not None and now < entry[0]:
            return entry[1]
        value = loader()
        if self._ttl > 0:  # ttl 0 = cache disattivata
            with self._lock:
                self._entries[key] = (now + self._ttl, value)
        return value

    def invalidate(self, plant_id: str | None = None) -> None:
        """Drop one plant (for every user) or everything. To call on a 'structure changed' notification."""
        with self._lock:
            if plant_id is None:
                self._entries.clear()
            else:
                for key in [k for k in self._entries if k[1] == plant_id]:
                    del self._entries[key]
