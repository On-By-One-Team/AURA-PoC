"""Client for the KNX IoT 3rd Party API (real Vimar backend).

Base URL and credentials come from AURA_* environment variables (see config.env.example).
"""

import os
from collections.abc import Callable
from typing import Any

import httpx

from aura.errors import AuthenticationError, BackendError, NotFoundError
from aura.models import AccessInfo, LightInfo, Plant
from aura.oauth import OAuthConfig, TokenManager

HTTP_TIMEOUT_SECONDS = 10.0


def build_token_provider() -> Callable[[], str]:
    """A fixed token (quick tests only: it lasts 5 minutes) or the full OAuth2 flow with refresh."""
    static_token = os.environ.get("AURA_KNX_ACCESS_TOKEN")
    if static_token:
        return lambda: static_token
    return TokenManager(OAuthConfig.from_env()).get_access_token


class KnxApiBackend:
    def __init__(
        self,
        base_url: str | None = None,
        token_provider: Callable[[], str] | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        url = base_url or os.environ.get("AURA_KNX_BASE_URL")
        if not url:
            raise BackendError("Missing AURA_KNX_BASE_URL")
        self._base_url = url.rstrip("/")
        self._get_token = token_provider or build_token_provider()
        self._client = client or httpx.Client(timeout=HTTP_TIMEOUT_SECONDS)

    def _get(self, path: str) -> dict[str, Any]:
        token = self._get_token()  # rinnovato qui se scaduto, prima di ogni chiamata
        try:
            response = self._client.get(
                f"{self._base_url}{path}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.api+json",
                },
            )
        except httpx.HTTPError as e:
            raise BackendError(f"KNX backend unreachable: {type(e).__name__}") from e
        if response.status_code == 401:
            raise AuthenticationError(
                "Token rejected (401): expired or wrong scope. Log in again"
            )
        if response.status_code == 404:
            raise NotFoundError(f"Resource not found on KNX backend: {path}")
        if response.status_code >= 400:
            raise BackendError(f"KNX backend answered {response.status_code} on {path}")
        data = response.json()
        if not isinstance(data, dict):
            raise BackendError(f"Unexpected JSON payload on {path}")
        return data

    def _get_collection(self, path: str) -> list[dict[str, Any]]:
        payload = self._get(path)
        items = payload.get("data")
        if not isinstance(items, list):
            raise BackendError(f"Missing 'data' list in response from {path}")
        return items

    def check_access(self) -> AccessInfo:
        self._get("/locations")
        return AccessInfo(is_authenticated=True, user=None, backend="KNX API (real)")

    def list_plants(self) -> list[Plant]:
        locations = self._get_collection("/locations")
        sites = [
            loc
            for loc in locations
            if "loc:Site" in (loc.get("meta") or {}).get("@type", [])
        ]
        if not sites and locations:
            sites = [locations[0]]
        return [
            Plant(
                plant_id=str(site["id"]),
                name=str((site.get("attributes") or {}).get("title") or site["id"]),
            )
            for site in sites
        ]

    def _validate_plant(self, plant_id: str) -> str:
        plants = self.list_plants()
        for plant in plants:
            if plant.plant_id == plant_id:
                return plant.name
        valid = [f"{p.name} ({p.plant_id})" for p in plants]
        raise NotFoundError(f"Unknown plant '{plant_id}'. Plants: {valid}")

    def _resolve_function_room(self, fct_id: str, site_name: str) -> str:
        try:
            payload = self._get(f"/functions/{fct_id}/location")
        except (NotFoundError, BackendError):
            return site_name
        data = payload.get("data")
        if isinstance(data, list):
            data = data[0] if data else None
        if isinstance(data, dict):
            title = (data.get("attributes") or {}).get("title")
            if title:
                return str(title)
        return site_name

    def list_lights(self, plant_id: str) -> list[LightInfo]:
        site_name = self._validate_plant(plant_id)
        functions = self._get_collection("/functions")
        datapoints = self._get_collection("/datapoints")

        # Map function stem (<plant>-<func_num>) -> readable SFE_State_OnOff datapoint id
        state_dp_by_stem: dict[str, str] = {}
        for dp in datapoints:
            dp_id = str(dp.get("id", ""))
            attrs = dp.get("attributes") or {}
            if (
                attrs.get("title") == "SFE_State_OnOff"
                and dp_id.startswith("dp-")
                and dp_id.endswith("-SFE_State_OnOff")
            ):
                stem = dp_id[len("dp-") : -len("-SFE_State_OnOff")]
                state_dp_by_stem[stem] = dp_id

        lights: list[LightInfo] = []
        for fct in functions:
            meta = fct.get("meta") or {}
            if meta.get("vimar:sfType") != "SF_Light":
                continue
            fct_id = str(fct.get("id", ""))
            stem = fct_id.removeprefix("fct-")
            maybe_dp_id = state_dp_by_stem.get(stem)
            if maybe_dp_id is None:
                continue
            dp_id = maybe_dp_id
            name = str((fct.get("attributes") or {}).get("title") or fct_id)
            room = self._resolve_function_room(fct_id, site_name)
            lights.append(LightInfo(name=name, room=room, datapoint_id=dp_id))

        return lights

    def read_is_on(self, plant_id: str, datapoint_id: str) -> bool:
        payload = self._get(f"/datapoints/{datapoint_id}")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise BackendError(f"Unexpected datapoint payload for {datapoint_id}")
        raw_value = (data.get("attributes") or {}).get("value")
        if isinstance(raw_value, bool):
            return raw_value
        if isinstance(raw_value, str):
            norm = raw_value.strip().casefold()
            if norm in {"on", "true", "1"}:
                return True
            if norm in {"off", "false", "0"}:
                return False
        raise BackendError(
            f"Unrecognized boolean value {raw_value!r} on {datapoint_id}"
        )
