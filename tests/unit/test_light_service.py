import pytest

from aura.backends.fake import FakeBackend
from aura.cache import TopologyCache
from aura.errors import AmbiguousMatchError, InvalidInputError, NotFoundError
from aura.light_service import MAX_TEXT_LENGTH, LightService
from aura.models import LightState


class CountingBackend(FakeBackend):
    """Fake backend that counts how many backend calls were made."""

    def __init__(self) -> None:
        super().__init__()
        self.topology_calls = 0
        self.read_calls = 0

    def list_lights(self, plant_id):
        self.topology_calls += 1
        return super().list_lights(plant_id)

    def read_is_on(self, plant_id, datapoint_id):
        self.read_calls += 1
        return super().read_is_on(plant_id, datapoint_id)


def test_get_light_state_by_exact_name(service):
    assert service.get_light_state("padua-home", "Kitchen light") == LightState(
        name="Kitchen light", room="kitchen", is_on=True
    )


def test_light_is_found_case_insensitively_and_by_room_only(service):
    assert service.get_light_state("padua-home", "  KITCHEN ").name == "Kitchen light"


def test_ambiguous_query_is_an_explicit_error_and_never_guesses(service):
    with pytest.raises(AmbiguousMatchError) as error:
        service.get_light_state("padua-home", "light")
    message = str(error.value)
    assert "Kitchen light (kitchen)" in message and "Bedroom light (bedroom)" in message


def test_unknown_light_lists_the_available_ones(service):
    with pytest.raises(NotFoundError, match="Kitchen light"):
        service.get_light_state("padua-home", "garage")


def test_same_light_name_in_two_plants_is_scoped_by_plant_id(service, backend):
    backend.force_state("sea-SFE-0001", True)
    assert service.get_light_state("sea-house", "living room light").is_on is True
    assert service.get_light_state("padua-home", "living room light").is_on is False


def test_unknown_plant(service):
    with pytest.raises(NotFoundError, match="padua-home"):
        service.get_light_state("nope", "kitchen")


@pytest.mark.parametrize(
    "plant_id, light_name",
    [("", "kitchen"), ("padua-home", ""), ("padua-home", "   "), (" ", " ")],
)
def test_empty_arguments_are_rejected_before_touching_the_backend(plant_id, light_name):
    backend = CountingBackend()
    service = LightService(backend, TopologyCache(60))
    with pytest.raises(InvalidInputError):
        service.get_light_state(plant_id, light_name)
    assert backend.topology_calls == 0 and backend.read_calls == 0


def test_too_long_argument_is_rejected():
    service = LightService(FakeBackend(), TopologyCache(60))
    with pytest.raises(InvalidInputError, match="too long"):
        service.get_light_state("padua-home", "x" * (MAX_TEXT_LENGTH + 1))


def test_list_lights_all_and_by_room(service):
    assert [light.name for light in service.list_lights("padua-home")] == [
        "Living room light",
        "Kitchen light",
        "Bedroom light",
    ]
    assert [
        light.name for light in service.list_lights("padua-home", room="Kitchen")
    ] == ["Kitchen light"]


def test_unknown_room_lists_known_rooms(service):
    with pytest.raises(NotFoundError, match="kitchen"):
        service.list_lights("padua-home", room="garage")


def test_topology_is_cached_but_state_is_always_live(backend):
    counting = CountingBackend()
    service = LightService(counting, TopologyCache(60))
    assert service.get_light_state("padua-home", "kitchen").is_on is True
    counting.force_state(
        "padua-SFE-0002", False
    )  # qualcuno spegne l'interruttore fisico
    assert service.get_light_state("padua-home", "kitchen").is_on is False
    assert counting.topology_calls == 1
    assert counting.read_calls == 2


def test_check_access_and_list_plants(service):
    assert service.check_access().is_authenticated is True
    assert [plant.plant_id for plant in service.list_plants()] == [
        "padua-home",
        "sea-house",
    ]
