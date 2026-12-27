""" binary sensor for Sunology objects """

import logging
from typing import Any

from homeassistant.const import EntityCategory
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorDeviceClass,
    ENTITY_ID_FORMAT,
)


from .const import PACKAGE_NAME, DOMAIN as SUNOLOGY_DOMAIN
from .device import (
    SunologyAbstractDevice,
    OnOffDevice,
    Gateway,
    StoreyMaster,
    StoreyPack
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
                if isinstance(device, OnOffDevice):
                    new_entities.append(SunologyRelayStateBinarySensorEntity(device, hass))

                if isinstance(device, Gateway):
                    new_entities.append(SunologyOpenNetworkBinarySensorEntity(device, hass))

                if isinstance(device, (StoreyMaster, StoreyPack)):
                    new_entities.append(SunologyInCalibrationBinarySensorEntity(device, hass))

                if not 'device_entities' in coordinated_device:
                    coordinated_device['device_entities'] = []
                coordinated_device['device_entities'].extend(new_entities)
                entities.extend(new_entities)
            async_add_entities(entities)
    _check_device()
    return True

class SunologyRelayStateBinarySensorEntity(BinarySensorEntity):
    """Represent the relay state of an on/off device."""

    def __init__(self, device:SunologyAbstractDevice, hass):
        """Set up SunologyRelayStateBinarySensorEntity entity."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"relayState")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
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
        return f"relayState_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def device_class(self):
        """device class getter"""
        return BinarySensorDeviceClass.POWER

    @property
    def is_on(self):
        """state property"""
        return self._device.state

    @property
    def available(self):
        """Only available once the device has reported an on/off event."""
        return self._device.state is not None

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} relay state"

    @property
    def icon(self):
        """icon getter"""
        if self.is_on:
            return "mdi:electric-switch-closed"
        return "mdi:electric-switch"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyOpenNetworkBinarySensorEntity(BinarySensorEntity):
    """Show whether the accessories network of the STREAM Connect is open for pairing.

    It is opened with the open accessories network button and closes by itself.
    """

    def __init__(self, device:Gateway, hass):
        """Set up SunologyOpenNetworkBinarySensorEntity for a STREAM Connect."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"openNetwork")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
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
        return f"openNetworkState_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def is_on(self):
        """state property"""
        return self._device.open_network

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} accessories network open"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:link-variant" if self.is_on else "mdi:link-variant-off"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyInCalibrationBinarySensorEntity(BinarySensorEntity):
    """Show whether a Storey, or one of its packs, is calibrating.

    While it calibrates, a pack may get another power setpoint than the other packs.
    """

    def __init__(self, device:StoreyMaster | StoreyPack, hass):
        """Set up SunologyInCalibrationBinarySensorEntity for a Storey master or pack."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"inCalibration")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._hass = hass

    @property
    def entity_category(self):
        return EntityCategory.DIAGNOSTIC

    @property
    def hass(self):
        return self._hass

    @hass.setter
    def hass(self, hass):
        pass

    @property
    def unique_id(self):
        """Return the unique ID."""
        return f"inCalibration_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def is_on(self):
        """state property"""
        return self._device.in_calibration

    @property
    def available(self):
        """Only available once the battery has reported inCalibration."""
        return self._device.in_calibration is not None

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} in calibration"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:battery-sync" if self.is_on else "mdi:battery-check"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info
