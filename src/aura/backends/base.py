"""Contract every backend must satisfy. The service only knows this interface."""

from typing import Protocol

from aura.models import AccessInfo, LightInfo, Plant


class KnxBackend(Protocol):
    def check_access(self) -> AccessInfo:
        """Verify authentication towards the backend."""
        ...

    def list_plants(self) -> list[Plant]:
        """Plants of the authenticated account."""
        ...

    def list_lights(self, plant_id: str) -> list[LightInfo]:
        """Lights (topology only) of a plant."""
        ...

    def read_is_on(self, plant_id: str, datapoint_id: str) -> bool:
        """Current on/off value of a light datapoint (always a live read)."""
        ...
