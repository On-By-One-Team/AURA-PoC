"""Application logic: input validation, light lookup, topology cache. No MCP and no HTTP here."""

from aura.backends.base import KnxBackend
from aura.cache import TopologyCache
from aura.errors import AmbiguousMatchError, InvalidInputError, NotFoundError
from aura.models import AccessInfo, LightInfo, LightState, Plant

MAX_TEXT_LENGTH = 100


def _clean_text(value: str, field_name: str) -> str:
    """Strip and validate a text argument BEFORE it can reach the backend."""
    cleaned = value.strip()
    if not cleaned:
        raise InvalidInputError(f"'{field_name}' must not be empty")
    if len(cleaned) > MAX_TEXT_LENGTH:
        raise InvalidInputError(
            f"'{field_name}' is too long (max {MAX_TEXT_LENGTH} characters)"
        )
    return cleaned


def _describe(lights: list[LightInfo]) -> list[str]:
    return [f"{light.name} ({light.room})" for light in lights]


class LightService:
    def __init__(
        self, backend: KnxBackend, cache: TopologyCache, user_key: str = "default"
    ) -> None:
        self._backend = backend
        self._cache = cache
        # PoC: un solo utente MyVimar per processo. Con piu' utenti la chiave va
        # ricavata dalla richiesta autenticata, altrimenti la cache li mescola.
        self._user_key = user_key

    def check_access(self) -> AccessInfo:
        return self._backend.check_access()

    def list_plants(self) -> list[Plant]:
        return self._backend.list_plants()

    def list_lights(self, plant_id: str, room: str = "") -> list[LightState]:
        plant = _clean_text(plant_id, "plant_id")
        lights = self._load_lights(plant)
        if room.strip():
            wanted = _clean_text(room, "room").casefold()
            known_rooms = sorted({light.room for light in lights})
            lights = [light for light in lights if light.room.casefold() == wanted]
            if not lights:
                raise NotFoundError(
                    f"No room '{room}' with lights in plant '{plant}'. Rooms: {known_rooms}"
                )
        return [self._read_state(plant, light) for light in lights]

    def get_light_state(self, plant_id: str, light_name: str) -> LightState:
        plant = _clean_text(plant_id, "plant_id")
        query = _clean_text(light_name, "light_name")
        return self._read_state(
            plant, self._find_light(plant, self._load_lights(plant), query)
        )

    def _load_lights(self, plant_id: str) -> list[LightInfo]:
        return self._cache.get_or_load(
            self._user_key, plant_id, lambda: self._backend.list_lights(plant_id)
        )

    def _read_state(self, plant_id: str, light: LightInfo) -> LightState:
        is_on = self._backend.read_is_on(
            plant_id, light.datapoint_id
        )  # lettura sempre dal vivo
        return LightState(name=light.name, room=light.room, is_on=is_on)

    @staticmethod
    def _find_light(plant_id: str, lights: list[LightInfo], query: str) -> LightInfo:
        wanted = query.casefold()
        exact = [light for light in lights if light.name.casefold() == wanted]
        candidates = exact or [
            light
            for light in lights
            if wanted in f"{light.room} {light.name}".casefold()
        ]
        if not candidates:
            raise NotFoundError(
                f"No light matches '{query}' in plant '{plant_id}'. Lights: {_describe(lights)}"
            )
        if len(candidates) > 1:
            raise AmbiguousMatchError(
                f"'{query}' matches several lights: {_describe(candidates)}. Ask the user which one; do not guess."
            )
        return candidates[0]
