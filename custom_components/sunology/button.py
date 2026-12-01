""" button for Sunology objects """

import logging

from homeassistant.const import EntityCategory
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.components.button import ButtonEntity, ButtonDeviceClass, ENTITY_ID_FORMAT


from .const import PACKAGE_NAME
from .device import Gateway, StoreyMaster, KYP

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
                new_entities = []
                if isinstance(device, Gateway):
                    new_entities.append(SunologyOpenNetworkButtonEntity(device, hass))

                if isinstance(device, StoreyMaster):
                    new_entities.append(SunologyStoreyRebootButtonEntity(device, hass))

                if isinstance(device, KYP):
                    new_entities.append(SunologyKypRebootButtonEntity(device, hass))

                if not 'device_entities' in coordinated_device:
                    coordinated_device['device_entities'] = []
                coordinated_device['device_entities'].extend(new_entities)
                entities.extend(new_entities)
            async_add_entities(entities)
    _check_device()
    return True

class SunologyOpenNetworkButtonEntity(ButtonEntity):
    """Open the accessories network of the STREAM Connect to pair a new device.

    The hub cannot close it on demand: it closes by itself after a few minutes.
    So this is a button, not a switch.
    """

    def __init__(self, device:Gateway, hass):
        """Set up SunologyOpenNetworkButtonEntity for a STREAM Connect."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"openNetwork")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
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
        return f"openNetworkButton_{_format_devid_mac(self._device.device_id)}".lower()

    async def async_press(self) -> None:
        """Open the accessories network."""
        await self._device.set_openNetwork(True)

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} open accessories network"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:link-variant-plus"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyStoreyRebootButtonEntity(ButtonEntity):
    """Reboot the master PCB of a Storey."""

    def __init__(self, device:StoreyMaster, hass):
        """Set up SunologyStoreyRebootButtonEntity for a Storey."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"storeyReboot")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._attr_device_class = ButtonDeviceClass.RESTART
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
        return f"storeyReboot_{_format_devid_mac(self._device.device_id)}".lower()

    async def async_press(self) -> None:
        """Reboot the Storey."""
        await self._device.send_battery_command({"reboot": True})

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} reboot"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyKypRebootButtonEntity(ButtonEntity):
    """Reboot a KYP."""

    def __init__(self, device:KYP, hass):
        """Set up SunologyKypRebootButtonEntity for a KYP."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"kypReboot")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._attr_device_class = ButtonDeviceClass.RESTART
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
        return f"kypReboot_{_format_devid_mac(self._device.device_id)}".lower()

    async def async_press(self) -> None:
        """Reboot the KYP."""
        await self._device.send_kyp_conf({"reboot": True})

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} reboot"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info
