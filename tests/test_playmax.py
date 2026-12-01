"""PLAY Max battery values from the solarEvent (regression found on a live HA running 1.4.0)."""
import json

from .test_tap import HUB_ID, product_info, settle, setup

PLAYMAX_ID = "30EDA08FF570"


def _with_playmax():
    info = product_info()
    info["data"]["devices"].append({
        "id": PLAYMAX_ID, "comType": "Wifi", "comTypeInt": 2, "model": 3,
        "productName": "PLAY_MAX", "manufacturerName": "Sunology", "parentId": HUB_ID})
    return info


def _solar_event(**fields):
    """solarEvent as built by fw-sconnect PlayMaxDto::toJson_solarEvent."""
    return {"event": "solarEvent", "data": {
        "id": PLAYMAX_ID, "productName": "PLAY_MAX", "manufacturerName": "Sunology",
        "parentId": HUB_ID, "rssi": -66, "connectionType": 2, **fields}}


def _playmax(ctx):
    return next(d for d in ctx.sunology_devices if d.device_id == PLAYMAX_ID)


async def test_playmax_battery_power_from_solar_event(hass, caplog):
    """The PLAY Max sends its battery power as `batP`, not `batPow` (STOREY): it was
    always None and every solarEvent logged a warning (200+ per hour on a live HA)."""
    _, ctx = await setup(hass)
    ctx.socket.process(json.dumps(_with_playmax()))
    await settle(hass, ctx)

    ctx.socket.process(json.dumps(_solar_event(
        pvP=243.0, miP=210.2, batTmp=21.41, batP=50.5, batPct=34)))
    await settle(hass, ctx)

    device = _playmax(ctx)
    assert device.batP == 50.5
    assert device.batPct == 34
    assert device.batTmp == 21.41
    assert "without the required" not in caplog.text


async def test_missing_fields_keep_the_last_value(hass, caplog):
    """A partial event must not reset known values to None."""
    _, ctx = await setup(hass)
    ctx.socket.process(json.dumps(_with_playmax()))
    await settle(hass, ctx)
    ctx.socket.process(json.dumps(_solar_event(
        pvP=243.0, miP=210.2, batTmp=21.41, batP=50.5, batPct=34)))
    await settle(hass, ctx)

    ctx.socket.process(json.dumps(_solar_event(pvP=100.0)))
    await settle(hass, ctx)

    device = _playmax(ctx)
    assert device.pvP == 100.0
    assert device.miP == 210.2
    assert device.batP == 50.5
    assert device.batPct == 34
    assert "without the required" not in caplog.text


async def test_playmax_charging_threshold_command(hass):
    """batteryOn is mandatory in the PLAY Max batteryCommand and false would force the
    18 hours backup: the threshold goes out with the current state."""
    from unittest.mock import AsyncMock, patch
    from homeassistant.helpers import entity_registry as er

    with patch("custom_components.sunology.SunologySocket.send_transfer_command", new=AsyncMock()) as send:
        _, ctx = await setup(hass)
        info = _with_playmax()
        info["data"]["devices"][-1].update(
            batteryChargingThreshold=210, batteryDischargeLocked=False)
        ctx.socket.process(json.dumps(info))
        await settle(hass, ctx)

        entity_id = er.async_get(hass).async_get_entity_id(
            "number", "sunology", "chargingthreshold_30_ed_a0_8f_f5_70")
        state = hass.states.get(entity_id)
        assert state.state == "210"
        assert (state.attributes["min"], state.attributes["max"]) == (130, 425)

        await hass.services.async_call("number", "set_value",
                                       {"entity_id": entity_id, "value": 300}, blocking=True)
        send.assert_awaited_once_with(PLAYMAX_ID, "batteryCommand", {
            "batteryOn": True, "chargingThreshold": 300})
        assert hass.states.get(entity_id).state == "300"


async def test_playmax_battery_on_switch(hass):
    """Off is the ENERGY_BACKUP mode (no discharge for 18 hours); the threshold sent
    afterwards must carry it, not switch the battery back on."""
    from unittest.mock import AsyncMock, patch
    from homeassistant.helpers import entity_registry as er

    with patch("custom_components.sunology.SunologySocket.send_transfer_command", new=AsyncMock()) as send:
        _, ctx = await setup(hass)
        info = _with_playmax()
        info["data"]["devices"][-1].update(batteryChargingThreshold=210, batteryDischargeLocked=False)
        ctx.socket.process(json.dumps(info))
        await settle(hass, ctx)

        registry = er.async_get(hass)
        switch_id = registry.async_get_entity_id("switch", "sunology", "batteryon_30_ed_a0_8f_f5_70")
        threshold_id = registry.async_get_entity_id("number", "sunology", "chargingthreshold_30_ed_a0_8f_f5_70")
        assert hass.states.get(switch_id).state == "on"

        await hass.services.async_call("switch", "turn_off", {"entity_id": switch_id}, blocking=True)
        send.assert_awaited_with(PLAYMAX_ID, "batteryCommand", {"batteryOn": False})
        assert hass.states.get(switch_id).state == "off"

        await hass.services.async_call("number", "set_value",
                                       {"entity_id": threshold_id, "value": 250}, blocking=True)
        send.assert_awaited_with(PLAYMAX_ID, "batteryCommand", {"batteryOn": False, "chargingThreshold": 250})

        # A productInfo reporting the lock released brings the switch back on.
        info["data"]["devices"][-1].update(batteryDischargeLocked=False)
        ctx.socket.process(json.dumps(info))
        await settle(hass, ctx)
        assert hass.states.get(switch_id).state == "on"
