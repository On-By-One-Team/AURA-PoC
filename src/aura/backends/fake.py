"""In-memory simulator of a KNX backend. It is NOT the real data format of the Vimar API."""

from aura.errors import NotFoundError
from aura.models import AccessInfo, LightInfo, Plant

# Impianti finti: servono a dimostrare i casi d'uso senza credenziali Vimar.
_PLANTS = {
    "padua-home": Plant(plant_id="padua-home", name="Padua Home"),
    "sea-house": Plant(plant_id="sea-house", name="Sea House"),
}
_LIGHTS = {
    "padua-home": [
        LightInfo("Living room light", "living room", "padua-SFE-0001"),
        LightInfo("Kitchen light", "kitchen", "padua-SFE-0002"),
        LightInfo("Bedroom light", "bedroom", "padua-SFE-0003"),
    ],
    # Stesso nome in un altro impianto: mostra che il plant_id e' indispensabile.
    "sea-house": [LightInfo("Living room light", "living room", "sea-SFE-0001")],
}
_INITIAL_STATE = {
    "padua-SFE-0001": False,
    "padua-SFE-0002": True,
    "padua-SFE-0003": False,
    "sea-SFE-0001": False,
}


class FakeBackend:
    def __init__(self) -> None:
        self._state = dict(_INITIAL_STATE)

    def check_access(self) -> AccessInfo:
        return AccessInfo(
            is_authenticated=True, user="demo-user", backend="FAKE (simulated data)"
        )

    def list_plants(self) -> list[Plant]:
        return list(_PLANTS.values())

    def list_lights(self, plant_id: str) -> list[LightInfo]:
        if plant_id not in _LIGHTS:
            raise NotFoundError(
                f"Unknown plant_id '{plant_id}'. Known plants: {list(_PLANTS)}"
            )
        return list(_LIGHTS[plant_id])

    def read_is_on(self, plant_id: str, datapoint_id: str) -> bool:
        if plant_id not in _LIGHTS or datapoint_id not in self._state:
            raise NotFoundError(
                f"Unknown datapoint '{datapoint_id}' in plant '{plant_id}'"
            )
        return self._state[datapoint_id]

    def force_state(self, datapoint_id: str, is_on: bool) -> None:
        """Test helper: simulates someone using the physical switch."""
        self._state[datapoint_id] = is_on
