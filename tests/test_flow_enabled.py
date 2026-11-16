"""Expert mode: the flow node enabled flag hosted by the STREAM Connect, per device."""
import json

from .test_tap import HUB_ID, TAP_ID, entities_of, settle, state, setup as tap_setup
from .test_kyp import KYP_ID, kyp_info
from .test_storey_command import STOREY_ID, storey_info


async def turn(hass, entity_id, on):
    await hass.services.async_call("switch", "turn_on" if on else "turn_off",
                                   {"entity_id": entity_id}, blocking=True)


async def test_expert_mode_follows_the_flow_node(hass, no_hub_connection):
    await tap_setup(hass)
    _, ents = entities_of(hass, TAP_ID)
    unique_id = f"flowenabled_{TAP_ID.lower()}"
    assert state(hass, ents, unique_id).state == "on"

    await turn(hass, ents[unique_id].entity_id, False)

    no_hub_connection.assert_awaited_with({"deviceConfig": {
        "id": TAP_ID, "features": {"flowNode": {"enabled": False}}}})
    # Kept until the hub reports it again.
    assert state(hass, ents, unique_id).state == "off"


async def test_expert_mode_on_kyp(hass, no_hub_connection):
    _, ctx = await tap_setup(hass)
    ctx.socket.process(json.dumps(kyp_info(features={"flowNode": {"enabled": False}})))
    await settle(hass, ctx)
    _, ents = entities_of(hass, KYP_ID)
    unique_id = f"flowenabled_{KYP_ID.lower()}"
    assert state(hass, ents, unique_id).state == "off"

    await turn(hass, ents[unique_id].entity_id, True)

    no_hub_connection.assert_awaited_with({"deviceConfig": {
        "id": KYP_ID, "features": {"flowNode": {"enabled": True}}}})


async def test_no_expert_mode_without_flow_node(hass):
    """The hub itself and devices it does not drive get no switch; neither do Storey packs."""
    _, ctx = await tap_setup(hass)
    info = storey_info(features={"flowNode": {"enabled": True}},
                       packs=[{"packIndex": 1, "capacity": 2200}])
    ctx.socket.process(json.dumps(info))
    await settle(hass, ctx)

    _, hub_ents = entities_of(hass, HUB_ID)
    assert not any(uid.startswith("flowenabled_") for uid in hub_ents)
    _, storey_ents = entities_of(hass, STOREY_ID)
    assert any(uid.startswith("flowenabled_") for uid in storey_ents)
    _, pack_ents = entities_of(hass, f"{STOREY_ID}#1")
    assert not any(uid.startswith("flowenabled_") for uid in pack_ents)
