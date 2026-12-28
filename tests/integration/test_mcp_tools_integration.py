"""The real MCP server and an MCP client talking in memory, with the fake backend."""

import pytest
from mcp import Client

from aura.server import create_server

PLANT = "padua-home"


async def call(service, name, **arguments):
    async with Client(create_server(service)) as client:
        return await client.call_tool(name, arguments)


@pytest.mark.anyio
async def test_the_expected_tools_are_exposed_and_no_resources(service):
    async with Client(create_server(service)) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert names == {
            "check_access",
            "list_plants",
            "list_lights",
            "get_light_state",
        }
        assert (await client.list_resources()).resources == []


@pytest.mark.anyio
async def test_every_tool_description_documents_use_returns_and_errors(service):
    async with Client(create_server(service)) as client:
        for tool in (await client.list_tools()).tools:
            assert (
                tool.description
                and "Returns" in tool.description
                and "Errors" in tool.description
            ), tool.name


@pytest.mark.anyio
async def test_case_1_access_never_exposes_credentials(service):
    result = await call(service, "check_access")
    assert result.structured_content["is_authenticated"] is True
    assert not {"token", "access_token", "client_secret"} & set(
        result.structured_content
    )


@pytest.mark.anyio
async def test_case_2_plants_are_listed_with_their_ids(service):
    result = await call(service, "list_plants")
    assert result.structured_content["result"] == [
        {"plant_id": "padua-home", "name": "Padua Home"},
        {"plant_id": "sea-house", "name": "Sea House"},
    ]


@pytest.mark.anyio
async def test_case_3_light_state_is_structured(service):
    result = await call(
        service, "get_light_state", plant_id=PLANT, light_name="kitchen light"
    )
    assert result.structured_content == {
        "name": "Kitchen light",
        "room": "kitchen",
        "is_on": True,
    }


@pytest.mark.anyio
async def test_list_lights_with_and_without_room(service):
    everything = await call(service, "list_lights", plant_id=PLANT)
    assert len(everything.structured_content["result"]) == 3
    kitchen = await call(service, "list_lights", plant_id=PLANT, room="kitchen")
    assert [light["name"] for light in kitchen.structured_content["result"]] == [
        "Kitchen light"
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "arguments, expected_text",
    [
        ({"plant_id": PLANT, "light_name": "light"}, "several lights"),
        ({"plant_id": PLANT, "light_name": "garage"}, "No light matches"),
        ({"plant_id": "nope", "light_name": "kitchen"}, "Unknown plant_id"),
        ({"plant_id": PLANT, "light_name": " "}, "must not be empty"),
    ],
)
async def test_errors_are_explicit_tool_errors(service, arguments, expected_text):
    result = await call(service, "get_light_state", **arguments)
    assert result.is_error and expected_text in result.content[0].text


@pytest.mark.anyio
async def test_missing_required_argument_is_an_error(service):
    result = await call(service, "get_light_state", plant_id=PLANT)
    assert result.is_error


@pytest.mark.anyio
async def test_unexpected_failure_is_hidden_from_the_model(service, monkeypatch):
    def explode():
        raise RuntimeError("database password is hunter2")

    monkeypatch.setattr(service, "list_plants", explode)
    result = await call(service, "list_plants")
    assert (
        result.is_error
        and "hunter2" not in result.content[0].text
        and "server log" in result.content[0].text
    )
