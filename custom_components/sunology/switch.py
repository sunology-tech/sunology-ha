""" switch for Sunology objects """

import logging
from typing import Any

from homeassistant.const import STATE_ON, STATE_OFF
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.components.switch import SwitchEntity, ENTITY_ID_FORMAT


from .const import FlowWorkingModes, PACKAGE_NAME, DOMAIN as SUNOLOGY_DOMAIN
from .device import (
    SunologyAbstractDevice,
    Gateway,
    PLAYMax,
    KYP
)

_LOGGER = logging.getLogger(PACKAGE_NAME) 


def _format_devid_mac(mac: str):
    """Format a MAC address to a format that can be used as a device ID."""
    to_test = mac
    if len(to_test) == 12:
        # no : included
        return "_".join(to_test.lower()[i : i + 2] for i in range(0, 12, 2))
    if '#' in to_test:
        return to_test.replace('#', '_')
    return mac


async def async_setup_entry(hass, config_entry, async_add_entities): # pylint: disable=W0613
    """Set up Sunology device based off an entry."""
    sunology_context = config_entry.runtime_data
    coordinated_devices = sunology_context.sunology_devices_coordinated

    known_devices_ids: set[str] = set()

    def _check_device() -> None:
        current_devices_ids = set(coordinated_device['device'].device_id for coordinated_device in coordinated_devices)
        new_devices_ids = current_devices_ids - known_devices_ids
        if new_devices_ids:
            known_devices_ids.update(new_devices_ids)
            entities = []
            for coordinated_device_id in new_devices_ids:
                coordinated_device = next((coordinated_device for coordinated_device in coordinated_devices if coordinated_device['device'].device_id == coordinated_device_id), None)
                device = coordinated_device['device']
                coordinator = coordinated_device['coordinator']
                new_entities = []
                if isinstance(device, Gateway):
                    new_entities.append(SunologOpenNetworkSwitchEntity(device, hass))

                if isinstance(device, PLAYMax):
                    new_entities.append(SunologyPlayMaxBatteryOnSwitchEntity(device, hass))

                if isinstance(device, KYP):
                    new_entities.append(SunologyKypAllowFullPowerSwitchEntity(device, hass))

                if device.has_flow_node:
                    new_entities.append(SunologyFlowEnabledSwitchEntity(device, hass))

                if not 'device_entities' in coordinated_device: 
                    coordinated_device['device_entities'] = []
                coordinated_device['device_entities'].extend(new_entities)
                entities.extend(new_entities)
            async_add_entities(entities)
    _check_device()
    return True

class SunologOpenNetworkSwitchEntity(SwitchEntity):
    """Represent an open network option of a device."""

    def __init__(self, device:SunologyAbstractDevice, hass):
        """Set up SunologPvPowerSensor entity."""
        
        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"openNetwork")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._state = STATE_OFF
        self._hass = hass

    @property
    def entity_category(self):
        return None

    @property
    def hass(self):
        return self._hass

    @hass.setter
    def hass(self, hass):
        pass

    @property
    def unique_id(self):
        """Return the unique ID."""
        return f"openNetwork_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def state(self):
        """state property"""
        self._state = STATE_ON if self._device.open_network else STATE_OFF
        return self._state

    @property
    def is_on(self):
        """state property"""
        return self.state
    
    async def async_turn_on(self, **kwargs):
        """Turn the entity on."""
        self._state = STATE_ON
        self._device.open_network = True
        await self._device.set_openNetwork(True)
    
    async def async_turn_off(self, **kwargs):
        """Turn the entity off."""
        self._state = STATE_OFF
        self._device.open_network = False
        await self._device.set_openNetwork(False)

    @property
    def name(self):
        """ pvP name """
        return f"{self._name} open accessories network"

    @property
    def icon(self):
        """icon getter"""
        icon = "mdi:link-variant-off"
        if self.state == STATE_ON :
            icon = "mdi:link-variant"
        return icon

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyPlayMaxBatteryOnSwitchEntity(SwitchEntity):
    """Represent the battery mode of a PLAY Max.

    On: auto mode. Off: ENERGY_BACKUP, the battery stops discharging for 18 hours
    to keep its energy, then goes back to auto mode on its own.
    """

    def __init__(self, device:PLAYMax, hass):
        """Set up SunologyPlayMaxBatteryOnSwitchEntity for a PLAY Max."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"batteryOn")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._hass = hass

    @property
    def entity_category(self):
        return None

    @property
    def hass(self):
        return self._hass

    @hass.setter
    def hass(self, hass):
        pass

    @property
    def unique_id(self):
        """Return the unique ID."""
        return f"batteryOn_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def is_on(self):
        """state property"""
        return self._device.battery_on

    async def async_turn_on(self, **kwargs):
        """Back to auto mode."""
        await self._device.set_battery_on(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        """ENERGY_BACKUP: no discharge for 18 hours."""
        await self._device.set_battery_on(False)
        self.async_write_ha_state()

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} battery"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:battery-sync" if self.is_on else "mdi:battery-lock"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyFlowEnabledSwitchEntity(SwitchEntity):
    """Represent the Expert mode of a device: the flow node hosted by the STREAM Connect.

    On: the hub drives the device. Off: the hub leaves it alone, the user drives it.
    """

    def __init__(self, device:SunologyAbstractDevice, hass):
        """Set up SunologyFlowEnabledSwitchEntity for a device with a flow node."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"flowEnabled")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._hass = hass

    @property
    def entity_category(self):
        return EntityCategory.CONFIG

    @property
    def hass(self):
        return self._hass

    @hass.setter
    def hass(self, hass):
        pass

    @property
    def unique_id(self):
        """Return the unique ID."""
        return f"flowEnabled_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def is_on(self):
        """state property"""
        return self._device.flow_enabled

    async def async_turn_on(self, **kwargs):
        """Hand the device to the hub."""
        await self._device.set_flow_enabled(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        """Leave the device to the user."""
        await self._device.set_flow_enabled(False)
        self.async_write_ha_state()

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} Expert mode"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:robot" if self.is_on else "mdi:robot-off"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyKypAllowFullPowerSwitchEntity(SwitchEntity):
    """Let a KYP use its full power range.

    Off by default: the power is limited to keep the installation safe. Only turn it
    on when the KYP is wired to the electrical panel. Disabled in Home Assistant
    until the user enables it.
    """

    _attr_entity_registry_enabled_default = False

    def __init__(self, device:KYP, hass):
        """Set up SunologyKypAllowFullPowerSwitchEntity for a KYP."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"kypAllowFullPower")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._hass = hass

    @property
    def entity_category(self):
        return EntityCategory.CONFIG

    @property
    def hass(self):
        return self._hass

    @hass.setter
    def hass(self, hass):
        pass

    @property
    def unique_id(self):
        """Return the unique ID."""
        return f"kypAllowFullPower_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def is_on(self):
        """state property"""
        return self._device.allow_full_power

    async def async_turn_on(self, **kwargs):
        """Allow the full power range."""
        await self._device.send_kyp_conf({"allowFullPower": True})
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        """Back to the limited power range."""
        await self._device.send_kyp_conf({"allowFullPower": False})
        self.async_write_ha_state()

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} allow full power"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:flash-alert" if self.is_on else "mdi:flash-outline"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info
