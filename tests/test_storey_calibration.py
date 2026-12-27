"""Calibration state of the Storey and its packs (batteryEvent inCalibration)."""
import json

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, EntityCategory
from homeassistant.helpers import entity_registry as er

from .test_storey_command import SID, STOREY_ID, battery_event, storey_info
from .test_tap import settle, setup as tap_setup

MASTER = f"incalibration_{SID}"
PACK_1 = f"incalibration_{STOREY_ID}_1".lower()
PACK_2 = f"incalibration_{STOREY_ID}_2".lower()


def calibration_event(master=None, packs=None):
    """A batteryEvent; None leaves inCalibration out, as a firmware without it would."""
    event = battery_event(-200)
    data = event["data"]
    if master is not None:
        data["battery"]["inCalibration"] = master
    data["packCount"] = 2
    data["packs"] = [
        dict({"packIndex": index, "batPct": 80, "batPow": -100, "targetPow": -100},
             **({} if value is None else {"inCalibration": value}))
        for index, value in (packs or {1: None, 2: None}).items()
    ]
    return event


async def setup(hass):
    _, ctx = await tap_setup(hass)
    packs = [{"packIndex": i, "capacity": 2200, "maxCons": 500, "maxProd": 500} for i in (1, 2)]
    ctx.socket.process(json.dumps(storey_info(pack_count=2, packs=packs)))
    await settle(hass, ctx)
    return ctx


def state(hass, unique_id):
    entity_id = er.async_get(hass).async_get_entity_id("binary_sensor", "sunology", unique_id)
    assert entity_id is not None, unique_id
    return hass.states.get(entity_id).state


async def push(hass, ctx, event):
    ctx.socket.process(json.dumps(event))
    await settle(hass, ctx)


async def test_entities_are_diagnostic(hass):
    await setup(hass)
    registry = er.async_get(hass)
    for unique_id in (MASTER, PACK_1, PACK_2):
        entity_id = registry.async_get_entity_id("binary_sensor", "sunology", unique_id)
        assert registry.async_get(entity_id).entity_category is EntityCategory.DIAGNOSTIC


async def test_each_pack_follows_its_own_flag(hass):
    ctx = await setup(hass)

    await push(hass, ctx, calibration_event(master=True, packs={1: False, 2: True}))
    assert state(hass, MASTER) == STATE_ON
    assert state(hass, PACK_1) == STATE_OFF
    assert state(hass, PACK_2) == STATE_ON

    await push(hass, ctx, calibration_event(master=False, packs={1: False, 2: False}))
    assert state(hass, MASTER) == STATE_OFF
    assert state(hass, PACK_1) == STATE_OFF
    assert state(hass, PACK_2) == STATE_OFF


async def test_unavailable_until_reported(hass):
    ctx = await setup(hass)
    await push(hass, ctx, calibration_event())
    for unique_id in (MASTER, PACK_1, PACK_2):
        assert state(hass, unique_id) == STATE_UNAVAILABLE
