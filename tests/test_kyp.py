"""KYP battery, an MQTT device announced by the hub.

The contract nests the battery values in `battery` (BatteryEvent_KYP); the hub
firmware sends them flat for now. Both must work.
"""
import json

from homeassistant.helpers import entity_registry as er

from .test_tap import HUB_ID, entities_of, settle, setup as tap_setup

KYP_ID = "0000ABCDEF012"
KID = KYP_ID.lower()


def kyp_info(**extra):
    # As the hub sends it today: no workingMode / minSoc / battery, limits in the flow node.
    return {"event": "productInfo", "data": dict({
        "id": KYP_ID, "parentId": HUB_ID, "productName": "KYP", "manufacturerName": "Sunology",
        "comType": "MQTT", "fwVersion": "0.00", "hwVersion": "1.0.0", "rssi": -60,
        "features": {"flowNode": {"enabled": True, "type": "BATTERY", "maxCons": 2000, "maxProd": 2000}},
    }, **extra)}


def contract_event(**extra):
    return {"event": "batteryEvent", "data": dict({
        "id": KYP_ID, "parentId": HUB_ID, "productName": "KYP", "rssi": -85,
        "status": "DISCHARGING", "acVoltage": 236.5, "acFreq": 49.94,
        "workingMode": "AUTO", "minSoc": 10,
        "battery": {"batPct": 89, "batPow": -200, "targetPow": -200,
                    "energyCons": 1074790, "energyProd": 412877},
        "alarms": [0, 0, 3, 0, 0, 0, 0, 0], "time": 1792652578000,
    }, **extra)}


def flat_event():
    return {"event": "batteryEvent", "data": {
        "id": KYP_ID, "parentId": HUB_ID, "productName": "KYP", "rssi": 30,
        "batPct": 42, "batP": 150, "batState": 0, "minSoc": 15, "targetPow": 150,
        "acFreq": 50.01, "acVoltage": 231, "alarms": [0] * 8, "time": 1793886060000,
    }}


async def setup(hass):
    entry, ctx = await tap_setup(hass)
    ctx.socket.process(json.dumps(kyp_info()))
    await settle(hass, ctx)
    device, ents = entities_of(hass, KYP_ID)
    return ctx, device, ents


def state(hass, ents, key):
    return hass.states.get(ents[f"{key}_{KID}"].entity_id)


async def test_kyp_is_a_known_device(hass):
    _, device, ents = await setup(hass)

    assert device.model == "KYP"
    for key in ("batp", "batpct", "targetp", "energyprod", "energycons", "status",
                "acvoltage", "frequency", "working_mode", "active_alarms", "rssi",
                "kypsetpower", "kypminsoc", "kypreboot"):
        assert f"{key}_{KID}" in ents, key
    # Temperatures are not measured by the KYP yet.
    assert f"battmp_{KID}" not in ents


async def test_kyp_contract_battery_event(hass):
    ctx, _, ents = await setup(hass)

    ctx.socket.process(json.dumps(contract_event()))
    await settle(hass, ctx)

    assert state(hass, ents, "batpct").state == "89"
    # The KYP counts positive on charge; Home Assistant shows positive on discharge.
    assert state(hass, ents, "batp").state == "200"
    assert state(hass, ents, "targetp").state == "200"
    assert state(hass, ents, "energyprod").state == "412877"
    assert state(hass, ents, "status").state == "DISCHARGING"
    assert state(hass, ents, "acvoltage").state == "236.5"
    assert state(hass, ents, "frequency").state == "49.94"
    assert state(hass, ents, "working_mode").state == "AUTO"
    assert state(hass, ents, "kypminsoc").state == "10"
    assert state(hass, ents, "active_alarms").state == "1"
    assert state(hass, ents, "rssi").state == "-85"


async def test_kyp_flat_battery_event(hass):
    ctx, _, ents = await setup(hass)

    ctx.socket.process(json.dumps(flat_event()))
    await settle(hass, ctx)

    assert state(hass, ents, "batpct").state == "42"
    # Charging 150 W: negative in Home Assistant, power and target alike.
    assert state(hass, ents, "batp").state == "-150"
    assert state(hass, ents, "targetp").state == "-150"
    assert state(hass, ents, "kypminsoc").state == "15"
    assert state(hass, ents, "active_alarms").state == "0"
    assert state(hass, ents, "status").state == "unknown"


async def test_kyp_unknown_status_is_dropped(hass):
    ctx, _, ents = await setup(hass)

    ctx.socket.process(json.dumps(contract_event(status="SOMETHING_NEW")))
    await settle(hass, ctx)

    assert state(hass, ents, "status").state == "unknown"
    assert state(hass, ents, "batpct").state == "89"


def sent_kyp_conf(hub_command):
    return hub_command.await_args.args[0]["deviceConfig"]


async def setup_manual(hass, **features):
    """A KYP out of the hub Flow (Expert mode off), so it takes a setPower."""
    entry, ctx = await tap_setup(hass)
    ctx.socket.process(json.dumps(kyp_info(features=dict({
        "flowNode": {"enabled": False, "maxCons": 2000, "maxProd": 2000}}, **features))))
    await settle(hass, ctx)
    _, ents = entities_of(hass, KYP_ID)
    return ctx, ents


async def test_kyp_conf_is_read_from_the_features(hass):
    _, ents = await setup_manual(hass, kypConf={"minSoc": 20, "allowFullPower": True})

    assert state(hass, ents, "kypminsoc").state == "20"
    # Safety setting: off in the UI until the user enables the entity.
    entreg = er.async_get(hass)
    full_power = entreg.async_get(entreg.async_get_entity_id("switch", "sunology", f"kypallowfullpower_{KID}"))
    assert full_power.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    power = state(hass, ents, "kypsetpower")
    assert power.attributes["min"] == -2000
    assert power.attributes["max"] == 2000


async def test_kyp_min_soc_and_reboot(hass, no_hub_connection):
    _, ents = await setup_manual(hass)

    await hass.services.async_call("number", "set_value", {
        "entity_id": ents[f"kypminsoc_{KID}"].entity_id, "value": 30}, blocking=True)
    assert sent_kyp_conf(no_hub_connection) == {"id": KYP_ID, "features": {"kypConf": {"minSoc": 30}}}
    assert state(hass, ents, "kypminsoc").state == "30"

    await hass.services.async_call("button", "press", {
        "entity_id": ents[f"kypreboot_{KID}"].entity_id}, blocking=True)
    assert sent_kyp_conf(no_hub_connection) == {"id": KYP_ID, "features": {"kypConf": {"reboot": True}}}


async def test_kyp_set_power_is_negated(hass, no_hub_connection):
    _, ents = await setup_manual(hass)

    # Discharge 500 W in Home Assistant: -500 for the battery, like the Storey.
    await hass.services.async_call("number", "set_value", {
        "entity_id": ents[f"kypsetpower_{KID}"].entity_id, "value": 500}, blocking=True)
    assert sent_kyp_conf(no_hub_connection) == {"id": KYP_ID, "features": {"kypConf": {"setPower": -500}}}


async def test_kyp_set_power_greyed_in_expert_mode(hass, no_hub_connection):
    _, _, ents = await setup(hass)
    power_id = ents[f"kypsetpower_{KID}"].entity_id
    expert_id = ents[f"flowenabled_{KID}"].entity_id
    assert hass.states.get(power_id).state == "unavailable"
    no_hub_connection.reset_mock()

    await hass.services.async_call("number", "set_value", {
        "entity_id": power_id, "value": 500}, blocking=True)
    no_hub_connection.assert_not_awaited()

    await hass.services.async_call("switch", "turn_off", {"entity_id": expert_id}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(power_id).state != "unavailable"

    await hass.services.async_call("switch", "turn_on", {"entity_id": expert_id}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(power_id).state == "unavailable"
