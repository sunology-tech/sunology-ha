"""Sunology custom component"""
from collections import defaultdict

import asyncio
import logging
from typing import Any, Mapping
from datetime import timedelta
from zeroconf import AddressResolver, IPVersion, Zeroconf
from zeroconf.asyncio import AsyncZeroconf
import math
import time

from homeassistant import config_entries
from homeassistant.core import callback
import homeassistant.helpers.config_validation as cv
import homeassistant.helpers.event as ha_event
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_when_setup
from homeassistant.const import Platform
from homeassistant.components import zeroconf
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)

import threading
type SunologyConfigEntry = ConfigEntry[SunologyContext]

from .socket import SunologySocket
from .device import (
    PLAYMax,
    PLAY,
    Gateway,
    StoreyMaster,
    StoreyPack,
    KYP,
    SunologyAbstractDevice,
    SolarEventInterface,
    BatteryEventInterface,
    SmartMeter_3P,
    OnOffDevice,
    SmartOutlet,
    LegrandContactor,
    LinkyTransmitter,
    CITY,
    HOMEInverter
)

from .const import (
    CONF_GATEWAY_HOST,
    CONF_GATEWAY_PORT,
    MIN_UNTIL_REFRESH,
    CONF_IGNORED_DEVICES,
    RECONNECT_BACKOFF_BASE,
    RECONNECT_BACKOFF_MAX,
    DOMAIN,
    PACKAGE_NAME,
    KYP_CONF_FEATURE,
    FlowWorkingModes
)

_LOGGER = logging.getLogger(PACKAGE_NAME)

PLATFORMS = [Platform.SENSOR, Platform.SWITCH, Platform.SELECT, Platform.BINARY_SENSOR, Platform.NUMBER, Platform.BUTTON]

# Entities the integration no longer provides, as (platform, unique_id prefix).
# Removed from the registry at setup so they do not stay as "no longer provided".
REMOVED_ENTITIES = [
    # cellsTmp is deprecated: the firmware sends the same value as batTmp (1.5.0).
    (Platform.SENSOR, "cellstmp_"),
    # The hub cannot close the accessories network: the switch became a button (1.5.0).
    (Platform.SWITCH, "opennetwork_"),
]


def _remove_deprecated_entities(hass, entry: ConfigEntry):
    """Remove from the entity registry the entities listed in REMOVED_ENTITIES."""
    entity_registry = er.async_get(hass)
    for entity_entry in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        for platform, prefix in REMOVED_ENTITIES:
            if entity_entry.domain == platform and entity_entry.unique_id.startswith(prefix):
                _LOGGER.info("Remove deprecated entity %s", entity_entry.entity_id)
                entity_registry.async_remove(entity_entry.entity_id)
                break


async def async_setup_entry(hass, entry: SunologyConfigEntry):
    """Set up Sunology entry."""
    gateway_host = entry.data[CONF_GATEWAY_HOST] if CONF_GATEWAY_HOST in entry.data.keys() else None
    gateway_port = entry.data[CONF_GATEWAY_PORT] if CONF_GATEWAY_PORT in entry.data.keys() else None
    context = SunologyContext(
        hass,
        entry,
        gateway_host,
        gateway_port
    )

    _LOGGER.info("Context-setup and start the thread")
    _LOGGER.info("Thread started")
    entry.runtime_data = context

    _remove_deprecated_entities(hass, entry)

    # We add device to the context
    await context.init_context(hass)

    await hass.config_entries.async_forward_entry_setups(entry,PLATFORMS)
    return True


async def async_unload_entry(hass, entry: SunologyConfigEntry):
    """Unload an Sunology config entry."""
    context = entry.runtime_data
    # Stop reconnecting first: closing the socket below ends the receive loop,
    # which reports a disconnection that must not schedule a new connection.
    context.unload()
    await context.socket.disconnect()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(hass, config_entry: SunologyConfigEntry, device_entry) -> bool:
    """Let the user delete a device (#10).

    The hub keeps listing a paired accessory even when it is unplugged or replaced, so
    "still reported by the hub" says nothing about whether the device still exists.
    Everything can be deleted except the STREAM Connect itself, whose removal is the
    removal of the integration. A deleted id is ignored until it is paired again.
    """
    context = config_entry.runtime_data
    sunology_ids = {identifier[1] for identifier in device_entry.identifiers if identifier[0] == DOMAIN}
    if not sunology_ids:
        return True
    for device in context.sunology_devices:
        if device.device_id in sunology_ids and isinstance(device, Gateway):
            _LOGGER.warning("The STREAM Connect cannot be deleted alone, remove the integration instead")
            return False
    context.forget_devices(sunology_ids)
    return True


def _get_device(device_registry, device_id, config_entry_id):
    """Registry device of this entry for a Sunology id.

    HA 2026.9 made identifiers non unique across config entries and deprecated the
    bare async_get_device(identifiers=...) lookup in favour of a per-entry one.
    """
    identifier = (DOMAIN, device_id)
    if hasattr(device_registry, "async_get_device_by_identifier"):
        return device_registry.async_get_device_by_identifier(identifier, config_entry_id)
    return device_registry.async_get_device(identifiers={identifier})


def _update_entities(coordinated_device):
    """Push the device state to its entities still attached to a platform.

    A platform reload (new device discovered) recreates every entity; the old
    objects are detached (platform None) and must not be written to, which is what
    HA reports as "does not have a platform" (#24 / #25).
    """
    entities = coordinated_device.get('device_entities', [])
    live = [entity for entity in entities if entity.platform is not None and entity.hass is not None]
    if len(live) != len(entities):
        coordinated_device['device_entities'] = live
    for entity in live:
        _LOGGER.debug('Update entity %s', entity.entity_id)
        entity.schedule_update_ha_state(force_refresh=False)


class SunologyContext:
    """Hold the current Sunology context."""

    def __init__(self, hass, entry, gateway_host, gateway_port):
        """Initialize an Sunology context."""
        self._hass = hass
        self._entry = entry
        self._gateway_host = gateway_host
        self._gateway_port = gateway_port

        self._sunology_devices = []
        self._sunology_devices_coordinated = []
        self._socket = None
        self._thread_started = False
        self._socket_thread = None
        self._connection_atempt = 0
        self._previous_refresh = math.floor(time.time()/60)
        self._coroutines_future = []
        # Single connection driver: at most one connect attempt alive at a time,
        # whoever asks for it (disconnect callback or periodic refresh).
        self._connect_future = None
        self._unloading = False

    @property
    def hass(self):
        """ hass """
        return self._hass

    @property
    def gateway_host(self):
        """ current gateway_host """
        return self._gateway_host
    
    @property
    def gateway_port(self):
        """ current gateway_port """
        return self._gateway_port

    @property
    def sunology_devices(self):
        """ Sunology devices list """
        return self._sunology_devices

    @sunology_devices.setter
    def sunology_devices(self, devices):
        """ Sunology devices list """
        self._sunology_devices = devices
    
    def unload(self):
        """ Stop every pending task and never reconnect again. """
        self._unloading = True
        for future in self._coroutines_future:
            future.cancel()
        self._coroutines_future = []
        if self._connect_future is not None:
            self._connect_future.cancel()
            self._connect_future = None

    def _reconnect_delay(self) -> float:
        """Backoff before the next attempt: immediate first, then doubling, capped."""
        if self._connection_atempt == 0:
            return 0
        return min(RECONNECT_BACKOFF_BASE * 2 ** (self._connection_atempt - 1), RECONNECT_BACKOFF_MAX)

    def _schedule_connect(self):
        """Schedule a connection attempt unless one is pending or the entry is unloading."""
        if self._unloading:
            _LOGGER.debug("Entry unloading, no reconnection")
            return
        if self._connect_future is not None and not self._connect_future.done():
            _LOGGER.debug("Connection attempt already pending")
            return
        delay = self._reconnect_delay()
        _LOGGER.info("Sunology socket connection in %ss (attempt %s)", delay, self._connection_atempt)
        self._connection_atempt += 1
        self._connect_future = asyncio.run_coroutine_threadsafe(
            self._async_connect(self.socket, self.gateway_host, self.gateway_port, None, delay),
            self._hass.loop,
        )


    async def _async_connect(self, socket, host, port, token, delay=0):
        """connect to Sunology socket"""
        if delay:
            await asyncio.sleep(delay)
        _LOGGER.info("Sunology socket connection")
        host_ip = host
        if host.endswith('.local') or host.endswith('.local.'):
            _LOGGER.debug(f"Resolve {host}")
            zc = await zeroconf.async_get_instance(self._hass)
            await zc.async_wait_for_start()
            resolver = AddressResolver(host)
            for i in range(15):
                _LOGGER.info(f"Try {i} to resolve {host}")
                if await resolver.async_request(zc, 3000):
                    host_ip_obj = resolver.ip_addresses_by_version(IPVersion.All)
                    host_ip = str(host_ip_obj[0])
                    _LOGGER.info(f"{host} IP addresses: {host_ip}")
                    break
                else:
                    _LOGGER.info(f"Name {host} not resolved")
                    await asyncio.sleep(5)
        _LOGGER.info(f"Trying to connect with {host_ip}")
        await socket.connect(host_ip, port, None)
        

    def connect_socket(self):
        """subscribe to Sunology socket"""
        _LOGGER.info("Sunology socket creation")
        socket = SunologySocket()
        socket.subscribe_on_productInfo(self.on_productInfo_callback)
        socket.subscribe_on_solarEvent(self.on_solarEvent_callback)
        socket.subscribe_on_batteryEvent(self.on_batteryEvent_callback)
        socket.subscribe_on_gridEvent(self.on_gridEvent_callback)
        socket.subscribe_on_onOffEvent(self.on_onOffEvent_callback)
        socket.subscribe_on_justPaired(self.on_justPaired_callback)

        socket.subscribe_on_connect(self.on_connect_callback)
        socket.subscribe_on_disconnect(self.on_disconnect_callback)

        self._socket = socket
        self._schedule_connect()

    async def get_device(self, device_id):
        """ here we return last device by id"""
        for device in self._sunology_devices:
            if device.unique_id == device_id:
                return device
        return {}


    async def init_context(self, hass):
        """Used to refresh the device list"""
        _LOGGER.info("Init_context")
        update_interval = timedelta(minutes=MIN_UNTIL_REFRESH)

        if not self._thread_started:
            _LOGGER.info("Start the thread")
            # We refresh the tracker list each hours
            self._thread_started = True
            self.connect_socket()

        for device in self._sunology_devices:
            coordinator = DataUpdateCoordinator[Mapping[str, Any]](
                hass,
                _LOGGER,
                name=device.name,
                update_method=self.refresh_devices,
                update_interval=update_interval
            )

            coordinated_device = {
                "device": device,
                "coordinator": coordinator
            }
            self._sunology_devices_coordinated.append(coordinated_device)
        
    
    def add_devices_to_coordinator(self, devices):
        for device in devices:
            self.add_device_to_coordinator(device)
        
    
    def add_device_to_coordinator(self, device: SunologyAbstractDevice):
        _LOGGER.debug("Device added to coordinator %s, %s", device.model_name, device.device_id)
        update_interval = timedelta(minutes=MIN_UNTIL_REFRESH)
        coordinator = DataUpdateCoordinator[Mapping[str, Any]](
            self._hass,
            _LOGGER,
            name=device.name,
            update_method=self.refresh_devices,
            update_interval=update_interval
        )

        coordinated_device = {
            "device": device,
            "coordinator": coordinator
        }
        self._sunology_devices_coordinated.append(coordinated_device)
        return coordinator
    
    def remove_devices_from_coordinator(self, device: SunologyAbstractDevice):
        # Rebuild instead of removing while iterating, which skipped the next item.
        self._sunology_devices_coordinated = [
            coordinated_device for coordinated_device in self._sunology_devices_coordinated
            if coordinated_device['device'].unique_id != device.unique_id
        ]

    @property
    def ignored_devices(self) -> set:
        """Sunology ids the user deleted, see CONF_IGNORED_DEVICES."""
        return set(self._entry.options.get(CONF_IGNORED_DEVICES, []))

    def _set_ignored_devices(self, ids: set):
        self._hass.config_entries.async_update_entry(
            self._entry, options={**self._entry.options, CONF_IGNORED_DEVICES: sorted(ids)}
        )

    def forget_devices(self, device_ids: set):
        """Drop deleted devices (and Storey packs of a deleted Storey) and ignore them."""
        def deleted(device):
            return device.device_id in device_ids or device.device_id.split("#")[0] in device_ids
        for device in [d for d in self._sunology_devices if deleted(d)]:
            _LOGGER.info("Device %s deleted by the user, ignored until paired again", device.device_id)
            self._sunology_devices.remove(device)
            self.remove_devices_from_coordinator(device)
        self._set_ignored_devices(self.ignored_devices | set(device_ids))

    def on_justPaired_callback(self, product_data):
        """A device joined the hub: un-ignore it if the user had deleted it, then add it."""
        if product_data.get('id') in self.ignored_devices:
            _LOGGER.info("Device %s paired again, no longer ignored", product_data['id'])
            self._set_ignored_devices(self.ignored_devices - {product_data['id']})
        self.on_productInfo_callback(product_data)

    async def refresh_devices(self):
        """ here we return last device by id"""
        _LOGGER.debug("Call refresh devices")
        epoch_min = math.floor(time.time()/60)
        if not self.socket.is_connected:
            _LOGGER.info("Socket not connected detected, atempt: %s", self._connection_atempt)
            self._schedule_connect()

        if epoch_min != self._previous_refresh:
            self._previous_refresh =  epoch_min
            if any(
                device_coordinated['device'].device_entry_id is None
                for device_coordinated in self._sunology_devices_coordinated
            ):
                self._register_devices()

    @callback
    def _register_devices(self):
        """Register the devices parents first, so each child links to its parent by id."""
        device_registry = dr.async_get(self.hass)
        pending = list(self._sunology_devices)
        while pending:
            deferred = []
            for device in pending:
                via_device_id = None
                if device.parent_id is not None:
                    parent = _get_device(device_registry, device.parent_id, self._entry.entry_id)
                    if parent is None and any(
                        other.device_id == device.parent_id for other in pending if other is not device
                    ):
                        # The parent is known but not registered yet: next pass
                        deferred.append(device)
                        continue
                    via_device_id = parent.id if parent is not None else None
                device.register(device_registry, self._entry, via_device_id)
            if len(deferred) == len(pending):
                # Parent loop, should not happen: register without link rather than never
                for device in deferred:
                    device.register(device_registry, self._entry, None)
                break
            pending = deferred
    
    async def _reload_platforms(self, epoch_min = math.floor(time.time()/60)):
        _LOGGER.info("Call reload platforms")
        self._previous_refresh =  epoch_min
        if self._entry.state == ConfigEntryState.LOADED:
            self._register_devices()
            await self.hass.config_entries.async_unload_platforms(self._entry, PLATFORMS)
            # Entities are recreated by the setup below: forget the detached ones.
            for coordinated_device in self._sunology_devices_coordinated:
                coordinated_device['device_entities'] = []
            await self.hass.config_entries.async_forward_entry_setups(self._entry, PLATFORMS)

    @property
    def sunology_devices_coordinated(self):
        """Return coordoned device"""
        return self._sunology_devices_coordinated


    @property
    def socket(self):
        """ hold the Sunology socket """
        return self._socket

    @socket.setter
    def socket(self, socket):
        """set the Sunology socket"""
        self._socket = socket

    async def send_openNetwork(self, value: bool):
        """Send open network command """
        await self.socket.send_hub_command({"openNetwork": value})

    async def send_setFlowWorkingMode(self, value: FlowWorkingModes):
        """Send set_flowWorkingMode command """
        await self.socket.send_hub_command({"flowConfig": {"flowWorkingMode": value }})
    
    async def send_setFlowNodeMode(self, device_id: str, mode: str):
        """Send set_flowNodeMode command for a device"""
        await self.socket.send_hub_command({
            "deviceConfig": {
                "id": device_id,
                "features": {
                    "flowNode": {
                        "mode": mode
                    }
                }
            }
        })

    async def send_setFlowNodeEnabled(self, device_id: str, enabled: bool):
        """Include (True) or exclude (False) a device from the hub Flow"""
        await self.socket.send_hub_command({
            "deviceConfig": {
                "id": device_id,
                "features": {
                    "flowNode": {
                        "enabled": enabled
                    }
                }
            }
        })
        # Expert mode greys out or frees the KYP set power.
        self._update_device_entities(device_id)

    async def send_deviceFeatures(self, device_id: str, features: dict):
        """Send deviceConfig features command for a device"""
        await self.socket.send_hub_command({
            "deviceConfig": {
                "id": device_id,
                "features": features
            }
        })
        # One change moves several entities of the device (clamp mode and clamps).
        self._update_device_entities(device_id)

    async def send_batteryCommand(self, device_id: str, body: dict):
        """Send a batteryCommand to a WebSocket battery, relayed by the hub"""
        await self.socket.send_transfer_command(device_id, "batteryCommand", body)
        # The Storey working mode greys out or frees its set power.
        self._update_device_entities(device_id)

    def _update_device_entities(self, device_id: str):
        """Refresh every entity of a device after a command (written once the
        device kept what was sent)."""
        for coordinated_device in self._sunology_devices_coordinated:
            if coordinated_device['device'].device_id == device_id:
                _update_entities(coordinated_device)


    def process_new_device(self, product_data):
        new_devices = []
        found = False
        if product_data.get('id') in self.ignored_devices:
            _LOGGER.debug("Device %s deleted by the user, ignored", product_data['id'])
            return new_devices
        for coordinated_device in self._sunology_devices_coordinated:
            _LOGGER.debug("Check if device %s is already known %s", product_data['id'], coordinated_device['device'].device_id)
            if 'device' in coordinated_device.keys():
                device = coordinated_device['device']
                if device.device_id == product_data['id']:
                    found = True
                    device.update_product(product_data)
                    _update_entities(coordinated_device)

                    if product_data['productName'] == "STREAM_CONNECT" and "devices" in product_data.keys():
                        for sub_device in product_data['devices']:
                            new_devices.extend(self.process_new_device(sub_device))
                    elif product_data['productName'] == "STOREY":
                        new_packs = []
                        for sub_device in self._sunology_devices:
                            if isinstance(sub_device, StoreyPack) and sub_device.device_id.split("#")[0] == device.device_id:
                                pack_index = int(sub_device.device_id.split("#")[1])
                                if 'packCount' in product_data.keys() and pack_index > product_data['packCount']:
                                    _LOGGER.info("Removed pack %s from storey %s", sub_device.device_id, device.device_id)
                                    self._sunology_devices.remove(sub_device)
                                    self.remove_devices_from_coordinator(sub_device)
                        if 'packs' in product_data.keys():
                            for pack in product_data['packs']:
                                pack_found = False
                                for sub_device in self._sunology_devices:
                                    pack_found = True
                                    sub_device.update_product(product_data)
                                    break
                                if not pack_found:
                                    st_pack = StoreyPack(product_data, pack['packIndex'])
                                    st_pack.capacity = pack['capacity']
                                    st_pack.maxInput = pack['maxCons'] if 'maxCons' in pack.keys() else 0
                                    st_pack.maxOutput = pack['maxProd'] if 'maxProd' in pack.keys() else 0
                                    new_packs.append(st_pack)
                            self._sunology_devices.extend(new_packs)
                            self.add_devices_to_coordinator(new_packs)
                    break
        if found == False and 'productName' in product_data.keys():
            _LOGGER.info("Device not found in coordoned device list %s , %s", product_data['id'], [x['device'].device_id for x in self._sunology_devices_coordinated])
            match product_data['productName']:
                case "PLAY_MAX":
                    device_id = product_data['id']
                    async def send_batteryCommand_callback(body: dict, captured_id=device_id):
                        await self.send_batteryCommand(captured_id, body)
                    new_devices.append(PLAYMax(product_data, send_batteryCommand_callback))
                case "PLAY" | "PLAY2":
                    new_devices.append(PLAY(product_data))
                case "CITY":
                    new_devices.append(CITY(product_data))
                case "HOME_PV":
                    new_devices.append(HOMEInverter(product_data))
                case "STREAM_CONNECT":
                    new_devices.append(Gateway(product_data, self.send_openNetwork, self.send_setFlowWorkingMode))
                    if "devices" in product_data.keys():
                        for hub_device in product_data['devices']:
                            new_devices.extend(self.process_new_device(hub_device))
                case "STREAM_OUTLET":
                    # Create a callback that captures the device_id for flow node mode changes
                    device_id = product_data['id']
                    async def set_flowNodeMode_callback(mode: str, captured_id=device_id):
                        await self.send_setFlowNodeMode(captured_id, mode)
                    new_devices.append(SmartOutlet(product_data, set_flowNodeMode_callback))
                case "LEGRAND_CONTACTOR":
                    # Sunology TAP, the Legrand day/night contactor
                    device_id = product_data['id']
                    async def set_flowNodeMode_callback(mode: str, captured_id=device_id):
                        await self.send_setFlowNodeMode(captured_id, mode)
                    new_devices.append(LegrandContactor(product_data, set_flowNodeMode_callback))
                case "STOREY":
                    device_id = product_data['id']
                    async def send_batteryCommand_callback(body: dict, captured_id=device_id):
                        await self.send_batteryCommand(captured_id, body)
                    master = StoreyMaster(product_data, send_batteryCommand_callback)
                    products_valid=True
                    if 'battery' not in product_data.keys():
                        _LOGGER.warning("No battery data found for Storey %s", product_data['id'])
                        #raise HomeAssistantError(f"No battery data found for Storey {product_data['id']}")
                        products_valid=False
                    else:
                        master.capacity = product_data['battery']['capacity']
                        master.maxInput = product_data['battery']['maxCons'] if 'maxCons' in product_data['battery'].keys() else 0
                        master.maxOutput = product_data['battery']['maxProd'] if 'maxProd' in product_data['battery'].keys() else 0
                    if 'packs' in product_data.keys():
                        for pack in product_data['packs']:
                            st_pack = StoreyPack(product_data, pack['packIndex'])
                            st_pack.capacity = pack['capacity']
                            st_pack.maxInput = pack['maxCons'] if 'maxCons' in pack.keys() else 0
                            st_pack.maxOutput = pack['maxProd'] if 'maxProd' in pack.keys() else 0
                            new_devices.append(st_pack)
                    if products_valid:
                        new_devices.append(master)
                case "STREAM_METER":
                    device_id = product_data['id']
                    async def set_clamps_callback(clamps: dict, captured_id=device_id):
                        await self.send_deviceFeatures(captured_id, clamps)
                    new_devices.append(SmartMeter_3P(product_data, set_clamps_callback))
                case "ERL_GEN2":
                    new_devices.append(LinkyTransmitter(product_data))
                case "KYP":
                    device_id = product_data['id']
                    async def send_kyp_conf_callback(body: dict, captured_id=device_id):
                        await self.send_deviceFeatures(captured_id, {KYP_CONF_FEATURE: body})
                    new_devices.append(KYP(product_data, send_kyp_conf_callback))
                case _:
                    _LOGGER.warning("Unmanaged device receive on device_event")
                    new_devices.append(SunologyAbstractDevice(product_data))
        elif 'productName' not in product_data.keys():
            _LOGGER.warning("No productName found for device %s", product_data)
        return new_devices
    
    @callback
    def on_productInfo_callback(self, product_data):
        """on device callback"""
        _LOGGER.info("On device received '%s'", product_data['productName'])
        new_devices = self.process_new_device(product_data)
        for device in new_devices:
            _LOGGER.info("New devices found %s", device)
            async def set_flow_enabled_callback(enabled: bool, captured_id=device.device_id):
                await self.send_setFlowNodeEnabled(captured_id, enabled)
            device.set_flow_enabled_callback = set_flow_enabled_callback
            self._sunology_devices.append(device)
            self.add_device_to_coordinator(device)
        if len(new_devices) > 0:
            self._coroutines_future.append(asyncio.run_coroutine_threadsafe(
                self._reload_platforms(), self._hass.loop
            ))


    @callback
    def on_solarEvent_callback(self, data):
        """on solarEvent callback"""
        _LOGGER.info("On solarEvent received %s", data['id'])
        for coordinated_device in self._sunology_devices_coordinated:
            device = coordinated_device['device']
            coordinator = coordinated_device['coordinator']
            if device.device_id == data['id']:
                if isinstance(device, SolarEventInterface):
                    device.solar_event_update(data)
                else:
                    _LOGGER.info("Solar event receive on non solar device")
                
                if isinstance(device, BatteryEventInterface):
                    device.battery_event_update(data)
                

                event_data = {
                    "device_id": device.unique_id,
                    "device_name": device.name,
                }
                _update_entities(coordinated_device)
                break
    
    @callback
    def on_batteryEvent_callback(self, data):
        """on batteryEvent callback"""
        _LOGGER.info("On batteryEvent received %s", data['id'])
        for coordinated_device in self._sunology_devices_coordinated:
            device = coordinated_device['device']
            coordinator = coordinated_device['coordinator']
            if device.device_id == data['id']:
                if isinstance(device, StoreyMaster):
                    if 'status' in data.keys():
                        device.status = data['status']
                    if 'acVoltage' in  data.keys():
                        device.acVoltage = data['acVoltage']
                    if 'battery' in data.keys():
                        device.battery_event_update(data['battery'])
                    _update_entities(coordinated_device)
                    if 'packs' in data.keys():
                        for pack in data['packs']:
                            for sub_coordinated_device in self._sunology_devices_coordinated:
                                sub_device = sub_coordinated_device['device']
                                if sub_device.device_id == f"{data['id']}#{pack['packIndex'] }":
                                    sub_device.battery_event_update(pack)
                                    _update_entities(sub_coordinated_device)
                                    break
                elif isinstance(device, KYP):
                    device.update_battery_event(data)
                    _update_entities(coordinated_device)
                else:
                    _LOGGER.info("Battery event receive on non battery device")
                break

    @callback
    def on_gridEvent_callback(self, data):
        """on gridEvent callback"""
        _LOGGER.info("On gridEvent received %s", data['id'])
        for coordinated_device in self._sunology_devices_coordinated:
            device = coordinated_device['device']
            coordinator = coordinated_device['coordinator']
            if device.device_id == data['id']:
                if isinstance(device, (SmartMeter_3P, LinkyTransmitter)):
                    device.update_gridevent(data)
                    _update_entities(coordinated_device)
                else:
                    _LOGGER.info("Grid event receive on non grid meter device")
                event_data = {
                    "device_id": device.unique_id,
                    "device_name": device.name
                }
                break
    
    @callback
    def on_onOffEvent_callback(self, data):
        """on gridEvent callback"""
        _LOGGER.info("On onOffEvent received %s, %s", data['id'], data)
        for coordinated_device in self._sunology_devices_coordinated:
            device = coordinated_device['device']
            coordinator = coordinated_device['coordinator']
            if device.device_id == data['id']:
                if isinstance(device, (OnOffDevice)):
                    device.update_onOff_event(data)
                    _update_entities(coordinated_device)
                else:
                    _LOGGER.info("OnOff event receive on non on/off device")
                event_data = {
                    "device_id": device.unique_id,
                    "device_name": device.name,
                }
                break
    @callback
    def on_connect_callback(self):
        """on gridEvent callback"""
        _LOGGER.info("On connect received")
        self._connection_atempt=0
    
    @callback
    def on_disconnect_callback(self):
        """on gridEvent callback"""
        _LOGGER.info("On disconnect received %s", self._connection_atempt)
        # Called from the finally block of the very connection task that is ending:
        # it no longer counts as a pending attempt.
        self._connect_future = None
        self._schedule_connect()
