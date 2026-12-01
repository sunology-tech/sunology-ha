"""Accessories network of the STREAM Connect (1.5.0).

The hub cannot close the network on demand ({"openNetwork": false} opens it too):
it closes by itself after a few minutes. So the switch became a button that only
opens it, and a binary sensor shows zbPairingActivated.
"""
import json

from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sunology.const import CONF_GATEWAY_HOST, CONF_GATEWAY_PORT, DOMAIN

from .test_tap import HUB_ID, product_info, settle, setup

HUB_SUFFIX = "28_37_2f_e8_23_c8"


async def test_button_opens_the_network(hass, no_hub_connection):
    await setup(hass)
    assert hass.states.get(f"switch.opennetwork_{HUB_SUFFIX}") is None

    await hass.services.async_call(
        "button", "press", {"entity_id": f"button.opennetwork_{HUB_SUFFIX}"}, blocking=True)
    no_hub_connection.assert_awaited_with({"openNetwork": True})


async def test_binary_sensor_follows_the_hub(hass):
    _, ctx = await setup(hass)
    entity_id = f"binary_sensor.opennetwork_{HUB_SUFFIX}"
    assert hass.states.get(entity_id).state == STATE_OFF

    info = product_info()
    info["data"]["zbPairingActivated"] = True
    ctx.socket.process(json.dumps(info))
    await settle(hass, ctx)
    assert hass.states.get(entity_id).state == STATE_ON

    info["data"]["zbPairingActivated"] = False
    ctx.socket.process(json.dumps(info))
    await settle(hass, ctx)
    assert hass.states.get(entity_id).state == STATE_OFF


async def test_deprecated_entities_are_removed(hass):
    """The 1.4.x openNetwork switch and cellsTmp sensors leave the registry at setup."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_GATEWAY_HOST: "192.168.1.20",
                                                 CONF_GATEWAY_PORT: 20199})
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    switch = registry.async_get_or_create(
        "switch", DOMAIN, f"opennetwork_{HUB_SUFFIX}", config_entry=entry)
    cells = registry.async_get_or_create(
        "sensor", DOMAIN, "cellstmp_10_51_db_aa_a0_b0", config_entry=entry)
    kept = registry.async_get_or_create(
        "sensor", DOMAIN, "battmp_10_51_db_aa_a0_b0", config_entry=entry)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert registry.async_get(switch.entity_id) is None
    assert registry.async_get(cells.entity_id) is None
    assert registry.async_get(kept.entity_id) is not None
