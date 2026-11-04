"""STREAM Meter clamp settings, sent as hubCommand deviceConfig features.

Frame from a live hub: the unused clamps are left out of the features.
"""
import json

import pytest

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from .test_tap import HUB_ID, product_info, settle, setup as tap_setup

METER_ID = "00124BFFFE0A1B2C"
MID = METER_ID.lower()


def _with_meter(features):
    info = product_info()
    info["data"]["devices"].append({
        "id": METER_ID, "comType": "Zigbee", "comTypeInt": 1, "model": 3,
        "features": features, "productName": "STREAM_METER",
        "manufacturerName": "Sunology", "parentId": HUB_ID})
    return info


async def setup(hass, features):
    _, ctx = await tap_setup(hass)
    ctx.socket.process(json.dumps(_with_meter(features)))
    await settle(hass, ctx)
    registry = er.async_get(hass)
    ids = {u: registry.async_get_entity_id("select", "sunology", u) for u in (
        f"clampmode_{MID}", f"clamp_all_{MID}", f"clamp_p1_{MID}", f"clamp_p2_{MID}", f"clamp_p3_{MID}")}
    return ctx, ids


def state(hass, ids, unique_id):
    return hass.states.get(ids[unique_id]).state


async def select(hass, ids, unique_id, option):
    await hass.services.async_call("select", "select_option",
                                   {"entity_id": ids[unique_id], "option": option}, blocking=True)
    # The other clamp entities are refreshed by a scheduled state update.
    await hass.async_block_till_done()


def sent_features(send):
    return send.await_args.args[0]["deviceConfig"]["features"]


ALL_UNUSED = {"electricalData": "UNUSED", "electricalDataP1": "UNUSED",
              "electricalDataP2": "UNUSED", "electricalDataP3": "UNUSED"}


async def test_three_phase_meter_from_live_frame(hass, no_hub_connection):
    _, ids = await setup(hass, {"electricalData": "GRID"})

    assert state(hass, ids, f"clampmode_{MID}") == "three_phase"
    assert state(hass, ids, f"clamp_all_{MID}") == "grid"
    assert state(hass, ids, f"clamp_p1_{MID}") == "unused"


async def test_switch_modes_carries_the_clamp_type(hass, no_hub_connection):
    _, ids = await setup(hass, {"electricalData": "GRID"})

    await select(hass, ids, f"clampmode_{MID}", "single_phase")
    assert no_hub_connection.await_args.args[0]["deviceConfig"]["id"] == METER_ID
    assert sent_features(no_hub_connection) == dict(ALL_UNUSED, electricalDataP1="GRID")
    assert state(hass, ids, f"clampmode_{MID}") == "single_phase"
    assert state(hass, ids, f"clamp_p1_{MID}") == "grid"

    await select(hass, ids, f"clamp_p2_{MID}", "producer")
    assert sent_features(no_hub_connection) == dict(ALL_UNUSED, electricalDataP1="GRID", electricalDataP2="PRODUCER")

    await select(hass, ids, f"clampmode_{MID}", "three_phase")
    assert sent_features(no_hub_connection) == dict(ALL_UNUSED, electricalData="GRID")


async def test_three_phase_by_default_on_the_grid(hass, no_hub_connection):
    _, ids = await setup(hass, {})
    assert state(hass, ids, f"clampmode_{MID}") == "single_phase"

    await select(hass, ids, f"clampmode_{MID}", "three_phase")
    assert sent_features(no_hub_connection) == dict(ALL_UNUSED, electricalData="GRID")


async def test_phase_clamps_locked_in_three_phase(hass, no_hub_connection):
    _, ids = await setup(hass, {"electricalData": "GRID"})

    with pytest.raises(ServiceValidationError) as err:
        await select(hass, ids, f"clamp_p1_{MID}", "load")
    assert err.value.translation_key == "meter_clamp_single_phase_only"
    no_hub_connection.assert_not_awaited()


async def test_global_clamp_locked_in_single_phase(hass, no_hub_connection):
    _, ids = await setup(hass, {"electricalDataP1": "GRID"})

    with pytest.raises(ServiceValidationError) as err:
        await select(hass, ids, f"clamp_all_{MID}", "load")
    assert err.value.translation_key == "meter_clamp_three_phase_only"
    no_hub_connection.assert_not_awaited()


async def test_a_single_grid_clamp(hass, no_hub_connection):
    _, ids = await setup(hass, {"electricalDataP1": "GRID"})

    with pytest.raises(ServiceValidationError) as err:
        await select(hass, ids, f"clamp_p2_{MID}", "grid")
    assert err.value.translation_key == "meter_clamp_single_grid"
    no_hub_connection.assert_not_awaited()


async def test_reversed_types_not_offered(hass, no_hub_connection):
    _, ids = await setup(hass, {"electricalDataP1": "GRID", "electricalDataP2": "LOAD_REV"})

    p1 = hass.states.get(ids[f"clamp_p1_{MID}"])
    assert p1.attributes["options"] == ["unused", "producer", "load", "grid"]
    # Set elsewhere, a reversed type still shows instead of unknown.
    p2 = hass.states.get(ids[f"clamp_p2_{MID}"])
    assert p2.state == "load_rev"
    assert "load_rev" in p2.attributes["options"]
