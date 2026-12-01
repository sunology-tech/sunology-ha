"""Storey commands from Home Assistant, relayed by the hub as transferCommand.

Frames follow the LAN WebSocket API:
transferCommand {id, data: {event: "batteryCommand", data: BatteryCommandStorey}}.
"""
import json
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.exceptions import ServiceValidationError

from .test_tap import HUB_ID, entities_of, settle, setup as tap_setup

STOREY_ID = "D4F98D2D2380"


def storey_info(pack_count=1, **extra):
    return {"event": "productInfo", "data": dict({
        "id": STOREY_ID, "parentId": HUB_ID, "productName": "STOREY",
        "manufacturerName": "Sunology", "fwVersion": "ST2026W30.1",
        "workingMode": "HUB_REMOTE", "minSoc": 10, "packCount": pack_count,
        "battery": {"capacity": 2200 * pack_count,
                    "maxCons": 500 * pack_count, "maxProd": 500 * pack_count},
    }, **extra)}


def battery_event(target_pow):
    return {"event": "batteryEvent", "data": {
        "id": STOREY_ID, "parentId": HUB_ID, "productName": "STOREY", "packCount": 1,
        "time": 1688043930,
        "battery": {"batTmp": 21, "batPct": 80, "batPow": target_pow, "targetPow": target_pow,
                    "energyCons": 0, "energyProd": 0},
    }}


@pytest.fixture
def transfer():
    with patch(
        "custom_components.sunology.SunologySocket.send_transfer_command", new=AsyncMock()
    ) as send:
        yield send


async def setup(hass, **extra):
    entry, ctx = await tap_setup(hass)
    ctx.socket.process(json.dumps(storey_info(**extra)))
    await settle(hass, ctx)
    _, ents = entities_of(hass, STOREY_ID)
    return ctx, ents


def eid(ents, unique_id):
    return ents[unique_id].entity_id


SID = "d4_f9_8d_2d_23_80"


async def test_storey_command_entities(hass, transfer):
    _, ents = await setup(hass)

    mode = hass.states.get(eid(ents, f"storeyworkingmode_{SID}"))
    assert mode.state == "hub_remote"
    assert set(mode.attributes["options"]) == {"undefined", "cloud_schedule", "hub_remote", "custom_remote"}

    min_soc = hass.states.get(eid(ents, f"storeyminsoc_{SID}"))
    assert min_soc.state == "10"
    assert min_soc.attributes["min"] == 5

    power = hass.states.get(eid(ents, f"storeysetpower_{SID}"))
    # Greyed out: the Storey is not in the Home Assistant working mode.
    assert power.state == "unavailable"
    # One pack: -500 W (charge) to 500 W (discharge), from the battery limits.
    assert power.attributes["min"] == -500
    assert power.attributes["max"] == 500

    assert f"storeyreboot_{SID}" in ents


async def test_set_power_bounds_follow_the_pack_count(hass, transfer):
    ctx, ents = await setup(hass)
    ctx.socket.process(json.dumps(storey_info(pack_count=4)))
    await settle(hass, ctx)

    power = hass.states.get(eid(ents, f"storeysetpower_{SID}"))
    assert power.attributes["min"] == -2000
    assert power.attributes["max"] == 2000


async def test_set_power_default_bounds_without_battery_limits(hass, transfer):
    _, ents = await setup(hass, battery={"capacity": 2200})

    power = hass.states.get(eid(ents, f"storeysetpower_{SID}"))
    assert power.attributes["min"] == -500
    assert power.attributes["max"] == 500


async def test_storey_commands_are_transferred(hass, transfer):
    ctx, ents = await setup(hass)

    await hass.services.async_call("select", "select_option", {
        "entity_id": eid(ents, f"storeyworkingmode_{SID}"), "option": "custom_remote"}, blocking=True)
    transfer.assert_awaited_with(STOREY_ID, "batteryCommand", {"workingMode": "CUSTOM_REMOTE"})
    assert hass.states.get(eid(ents, f"storeyworkingmode_{SID}")).state == "custom_remote"

    await hass.services.async_call("number", "set_value", {
        "entity_id": eid(ents, f"storeyminsoc_{SID}"), "value": 25}, blocking=True)
    transfer.assert_awaited_with(STOREY_ID, "batteryCommand", {"minSoc": 25})
    assert hass.states.get(eid(ents, f"storeyminsoc_{SID}")).state == "25"

    # Positive discharges, as on the battery power sensors: the firmware gets it negated.
    await hass.services.async_call("number", "set_value", {
        "entity_id": eid(ents, f"storeysetpower_{SID}"), "value": 300}, blocking=True)
    transfer.assert_awaited_with(STOREY_ID, "batteryCommand", {"setPower": -300})

    # The value shown is the targetPow the Storey reports back.
    ctx.socket.process(json.dumps(battery_event(-300)))
    await settle(hass, ctx)
    assert hass.states.get(eid(ents, f"storeysetpower_{SID}")).state == "300"

    await hass.services.async_call("button", "press", {
        "entity_id": eid(ents, f"storeyreboot_{SID}")}, blocking=True)
    transfer.assert_awaited_with(STOREY_ID, "batteryCommand", {"reboot": True})


async def test_set_power_greyed_outside_custom_remote(hass, transfer):
    _, ents = await setup(hass)
    power_id = eid(ents, f"storeysetpower_{SID}")
    mode_id = eid(ents, f"storeyworkingmode_{SID}")

    await hass.services.async_call("number", "set_value", {
        "entity_id": power_id, "value": 300}, blocking=True)
    transfer.assert_not_awaited()

    await hass.services.async_call("select", "select_option", {
        "entity_id": mode_id, "option": "custom_remote"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(power_id).state != "unavailable"

    await hass.services.async_call("select", "select_option", {
        "entity_id": mode_id, "option": "hub_remote"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(power_id).state == "unavailable"


async def test_min_soc_below_5_is_refused(hass, transfer):
    _, ents = await setup(hass)

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("number", "set_value", {
            "entity_id": eid(ents, f"storeyminsoc_{SID}"), "value": 2}, blocking=True)
    transfer.assert_not_awaited()


async def test_storey_state_follows_product_info(hass, transfer):
    ctx, ents = await setup(hass)

    ctx.socket.process(json.dumps(storey_info(workingMode="CUSTOM_REMOTE", minSoc=40)))
    await settle(hass, ctx)

    assert hass.states.get(eid(ents, f"storeyworkingmode_{SID}")).state == "custom_remote"
    assert hass.states.get(eid(ents, f"storeyminsoc_{SID}")).state == "40"


async def test_transfer_command_frame():
    from custom_components.sunology.socket import SunologySocket

    socket = SunologySocket()
    socket._connected = True
    socket._socket = AsyncMock()
    await socket.send_transfer_command(STOREY_ID, "batteryCommand", {"setPower": -500})
    assert json.loads(socket._socket.send.await_args.args[0]) == {
        "event": "transferCommand",
        "data": {"id": STOREY_ID, "data": {"event": "batteryCommand", "data": {"setPower": -500}}},
    }
