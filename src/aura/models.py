"""Data shapes. Pydantic models are tool outputs (the SDK turns them into a JSON schema for the model)."""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict


class _FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class AccessInfo(_FrozenModel):
    """Outcome of the access check. It never contains tokens or credentials."""

    is_authenticated: bool
    user: str | None
    backend: str


class Plant(_FrozenModel):
    """A plant (installation of a home) of the authenticated account."""

    plant_id: str
    name: str


class LightState(_FrozenModel):
    name: str
    room: str
    is_on: bool


@dataclass(frozen=True)
class LightInfo:
    """Light topology, without its state: stable data, so it can be cached."""

    name: str
    room: str
    datapoint_id: str
