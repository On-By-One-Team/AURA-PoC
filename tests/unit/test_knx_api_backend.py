import httpx
import pytest

from aura.backends.knx_api import KnxApiBackend
from aura.errors import AuthenticationError, BackendError, NotFoundError


def make_backend(handler, token_provider=lambda: "TOK") -> KnxApiBackend:
    return KnxApiBackend(
        "https://knx.test/v2/",
        token_provider,
        httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_access_check_sends_bearer_token_and_jsonapi_accept():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["Authorization"]
        seen["accept"] = request.headers["Accept"]
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"data": []})

    access = make_backend(handler).check_access()
    assert access.is_authenticated is True and access.backend == "KNX API (real)"
    assert seen == {
        "auth": "Bearer TOK",
        "accept": "application/vnd.api+json",
        "url": "https://knx.test/v2/locations",
    }


def test_token_provider_is_called_before_every_request():
    tokens = iter(["T1", "T2"])
    headers = []

    def handler(request):
        headers.append(request.headers["Authorization"])
        return httpx.Response(200, json={"data": []})

    backend = make_backend(handler, lambda: next(tokens))
    backend.check_access()
    backend.check_access()
    assert headers == ["Bearer T1", "Bearer T2"]


def test_401_asks_for_a_new_login():
    with pytest.raises(AuthenticationError, match="Log in again"):
        make_backend(lambda r: httpx.Response(401)).check_access()


def test_other_http_errors_become_backend_errors():
    with pytest.raises(BackendError, match="500"):
        make_backend(lambda r: httpx.Response(500)).check_access()


def test_network_failure_becomes_backend_error():
    def boom(request):
        raise httpx.ConnectError("down")

    with pytest.raises(BackendError, match="unreachable"):
        make_backend(boom).check_access()


def test_missing_base_url(monkeypatch):
    monkeypatch.delenv("AURA_KNX_BASE_URL", raising=False)
    with pytest.raises(BackendError, match="AURA_KNX_BASE_URL"):
        KnxApiBackend(token_provider=lambda: "x")


def test_list_plants_lights_and_read_is_on():
    def handler(request):
        path = request.url.path
        if path == "/v2/locations":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "site-1",
                            "attributes": {"title": "Appartamento Neri"},
                            "meta": {"@type": ["loc:Site"]},
                        },
                        {
                            "id": "loc-2",
                            "attributes": {"title": "Soggiorno"},
                            "meta": {"@type": ["loc:Location"]},
                        },
                    ]
                },
            )
        if path == "/v2/functions":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "fct-P1-100",
                            "attributes": {"title": "Luce 1"},
                            "meta": {"vimar:sfType": "SF_Light"},
                        },
                        {
                            "id": "fct-P1-200",
                            "attributes": {"title": "Tapparelle"},
                            "meta": {"vimar:sfType": "SF_Shutter"},
                        },
                    ]
                },
            )
        if path == "/v2/functions/fct-P1-100/location":
            return httpx.Response(
                200,
                json={"data": {"id": "loc-2", "attributes": {"title": "Soggiorno"}}},
            )
        if path == "/v2/datapoints":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "dp-P1-100-SFE_State_OnOff",
                            "attributes": {"title": "SFE_State_OnOff", "value": "Off"},
                        },
                        {
                            "id": "dp-P1-100-SFE_Cmd_OnOff",
                            "attributes": {"title": "SFE_Cmd_OnOff"},
                        },
                    ]
                },
            )
        if path == "/v2/datapoints/dp-P1-100-SFE_State_OnOff":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "id": "dp-P1-100-SFE_State_OnOff",
                        "attributes": {"value": "On"},
                    }
                },
            )
        return httpx.Response(404)

    backend = make_backend(handler)
    plants = backend.list_plants()
    assert (
        len(plants) == 1
        and plants[0].plant_id == "site-1"
        and plants[0].name == "Appartamento Neri"
    )

    lights = backend.list_lights("site-1")
    assert len(lights) == 1
    assert lights[0].name == "Luce 1"
    assert lights[0].room == "Soggiorno"
    assert lights[0].datapoint_id == "dp-P1-100-SFE_State_OnOff"

    assert backend.read_is_on("site-1", "dp-P1-100-SFE_State_OnOff") is True


def test_unknown_plant_raises_not_found():
    backend = make_backend(
        lambda r: httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "site-1",
                        "attributes": {"title": "Casa"},
                        "meta": {"@type": ["loc:Site"]},
                    }
                ]
            },
        )
    )
    with pytest.raises(NotFoundError, match="Unknown plant"):
        backend.list_lights("wrong-id")
