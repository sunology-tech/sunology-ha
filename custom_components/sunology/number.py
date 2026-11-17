""" number for Sunology objects """

import logging

from homeassistant.const import PERCENTAGE, UnitOfPower
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.components.number import NumberEntity, NumberMode, NumberDeviceClass, ENTITY_ID_FORMAT


from .const import (
    STOREY_SET_POWER_DEFAULT,
    STOREY_MIN_SOC_MIN,
    STOREY_MIN_SOC_MAX,
    KYP_SET_POWER_DEFAULT,
    KYP_MIN_SOC_MIN,
    KYP_MIN_SOC_MAX,
    PLAYMAX_CHARGING_THRESHOLD_MIN,
    PLAYMAX_CHARGING_THRESHOLD_MAX,
    StoreyWorkingModes,
    PACKAGE_NAME,
    DOMAIN
)
from .device import StoreyMaster, PLAYMax, KYP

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
                if isinstance(device, StoreyMaster):
                    new_entities.append(SunologyStoreySetPowerNumberEntity(device, hass))
                    new_entities.append(SunologyStoreyMinSocNumberEntity(device, hass))

                if isinstance(device, PLAYMax):
                    new_entities.append(SunologyPlayMaxChargingThresholdNumberEntity(device, hass))

                if isinstance(device, KYP):
                    new_entities.append(SunologyKypSetPowerNumberEntity(device, hass))
                    new_entities.append(SunologyKypMinSocNumberEntity(device, hass))

                if not 'device_entities' in coordinated_device:
                    coordinated_device['device_entities'] = []
                coordinated_device['device_entities'].extend(new_entities)
                entities.extend(new_entities)
            async_add_entities(entities)
    _check_device()
    return True

class SunologyStoreySetPowerNumberEntity(NumberEntity):
    """Represent the target power of a Storey.

    Same sign as the battery power and target power sensors: positive when the
    Storey discharges. The firmware counts the other way (positive charges), so
    the value is negated on the way out. The Storey only applies it in
    CUSTOM_REMOTE: in any other mode the command is refused, not sent.
    """

    def __init__(self, device:StoreyMaster, hass):
        """Set up SunologyStoreySetPowerNumberEntity for a Storey."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"storeySetPower")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._attr_native_unit_of_measurement = UnitOfPower.WATT
        self._attr_device_class = NumberDeviceClass.POWER
        self._attr_mode = NumberMode.BOX
        self._attr_native_step = 1
        self._hass = hass

    @property
    def native_min_value(self):
        """Full charge power reported by the Storey (maxCons), negative here"""
        return -(self._device.maxInput or STOREY_SET_POWER_DEFAULT)

    @property
    def native_max_value(self):
        """Full discharge power reported by the Storey (maxProd)"""
        return self._device.maxOutput or STOREY_SET_POWER_DEFAULT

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
        return f"storeySetPower_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def available(self) -> bool:
        """Greyed out unless the Storey is in the Home Assistant working mode"""
        return self._device.working_mode == StoreyWorkingModes.CUSTOM_REMOTE

    @property
    def native_value(self):
        """Target power the Storey applies (targetPow), so a setPower shows up once taken"""
        return (self._device.targetPow * -1) if self._device.targetPow is not None else None

    async def async_set_native_value(self, value: float) -> None:
        """Send the target power."""
        if self._device.working_mode != StoreyWorkingModes.CUSTOM_REMOTE:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="storey_not_custom_remote",
            )
        await self._device.send_battery_command({"setPower": int(value) * -1})

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} set power"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:battery-charging-medium"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyStoreyMinSocNumberEntity(NumberEntity):
    """Represent the backup SoC a Storey always keeps."""

    def __init__(self, device:StoreyMaster, hass):
        """Set up SunologyStoreyMinSocNumberEntity for a Storey."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"storeyMinSoc")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._attr_native_unit_of_measurement = PERCENTAGE
        self._attr_native_min_value = STOREY_MIN_SOC_MIN
        self._attr_native_max_value = STOREY_MIN_SOC_MAX
        self._attr_native_step = 1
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
        return f"storeyMinSoc_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def native_value(self):
        """Minimal SoC reported by the Storey"""
        return self._device.min_soc

    async def async_set_native_value(self, value: float) -> None:
        """Send the minimal SoC."""
        await self._device.send_battery_command({"minSoc": int(value)})
        self.async_write_ha_state()

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} minimum SoC"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:battery-lock"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyPlayMaxChargingThresholdNumberEntity(NumberEntity):
    """Represent the PV power from which a PLAY Max charges its battery."""

    def __init__(self, device:PLAYMax, hass):
        """Set up SunologyPlayMaxChargingThresholdNumberEntity for a PLAY Max."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"chargingThreshold")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._attr_native_unit_of_measurement = UnitOfPower.WATT
        self._attr_device_class = NumberDeviceClass.POWER
        self._attr_native_min_value = PLAYMAX_CHARGING_THRESHOLD_MIN
        self._attr_native_max_value = PLAYMAX_CHARGING_THRESHOLD_MAX
        self._attr_native_step = 1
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
        return f"chargingThreshold_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def native_value(self):
        """Charging threshold reported by the PLAY Max"""
        return self._device.charging_threshold

    async def async_set_native_value(self, value: float) -> None:
        """Send the charging threshold."""
        await self._device.set_charging_threshold(int(value))
        self.async_write_ha_state()

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} battery charging threshold"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:solar-power-variant"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyKypSetPowerNumberEntity(NumberEntity):
    """Represent the target power of a KYP, for remote control.

    Same sign as the battery power and target power sensors: positive when the
    KYP discharges, negated on the way out like the Storey. Sent once, never stored
    by the hub. Refused while Expert mode is on: the hub Flow would override it.
    """

    def __init__(self, device:KYP, hass):
        """Set up SunologyKypSetPowerNumberEntity for a KYP."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"kypSetPower")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._attr_native_unit_of_measurement = UnitOfPower.WATT
        self._attr_device_class = NumberDeviceClass.POWER
        self._attr_mode = NumberMode.BOX
        self._attr_native_step = 1
        self._hass = hass

    @property
    def native_min_value(self):
        """Full charge power reported by the KYP (maxCons), negative here"""
        return -(self._device.maxInput or KYP_SET_POWER_DEFAULT)

    @property
    def native_max_value(self):
        """Full discharge power reported by the KYP (maxProd)"""
        return self._device.maxOutput or KYP_SET_POWER_DEFAULT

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
        return f"kypSetPower_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def available(self) -> bool:
        """Greyed out while Expert mode is on: the hub Flow drives the KYP"""
        return not self._device.flow_enabled

    @property
    def native_value(self):
        """Target power the KYP applies (targetPow), so a setPower shows up once taken"""
        return (self._device.targetPow * -1) if self._device.targetPow is not None else None

    async def async_set_native_value(self, value: float) -> None:
        """Send the target power."""
        if self._device.flow_enabled:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="kyp_flow_enabled",
            )
        await self._device.send_kyp_conf({"setPower": int(value) * -1})

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} set power"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:battery-charging-medium"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyKypMinSocNumberEntity(NumberEntity):
    """Represent the backup SoC a KYP always keeps."""

    def __init__(self, device:KYP, hass):
        """Set up SunologyKypMinSocNumberEntity for a KYP."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"kypMinSoc")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._attr_native_unit_of_measurement = PERCENTAGE
        self._attr_native_min_value = KYP_MIN_SOC_MIN
        self._attr_native_max_value = KYP_MIN_SOC_MAX
        self._attr_native_step = 1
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
        return f"kypMinSoc_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def native_value(self):
        """Minimal SoC reported by the KYP"""
        return self._device.min_soc

    async def async_set_native_value(self, value: float) -> None:
        """Send the minimal SoC."""
        await self._device.send_kyp_conf({"minSoc": int(value)})
        self.async_write_ha_state()

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} minimum SoC"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:battery-lock"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info
