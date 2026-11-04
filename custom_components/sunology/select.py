""" select for Sunology objects """

import logging
from typing import Any

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.components.select import SelectEntity, ENTITY_ID_FORMAT


from .const import (
    FlowWorkingModes,
    StoreyWorkingModes,
    ElectricalDataFeature,
    SmartMeterPhase,
    PACKAGE_NAME,
    DOMAIN as SUNOLOGY_DOMAIN
)
from .device import (
    SunologyAbstractDevice,
    Gateway,
    OnOffDevice,
    StoreyMaster,
    SmartMeter_3P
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
                    new_entities.append(SunologyFlowWorkingModeSelectEntity(device, hass))
                
                if isinstance(device, OnOffDevice):
                    new_entities.append(SunologyFlowNodeModeSelectEntity(device, hass))

                if isinstance(device, StoreyMaster):
                    new_entities.append(SunologyStoreyWorkingModeSelectEntity(device, hass))

                if isinstance(device, SmartMeter_3P):
                    new_entities.append(SunologyMeterClampModeSelectEntity(device, hass))
                    for phase in SmartMeterPhase:
                        new_entities.append(SunologyMeterClampSelectEntity(device, phase, hass))

                if not 'device_entities' in coordinated_device: 
                    coordinated_device['device_entities'] = []
                coordinated_device['device_entities'].extend(new_entities)
                entities.extend(new_entities)
            async_add_entities(entities)
    _check_device()
    return True

class SunologyFlowWorkingModeSelectEntity(SelectEntity):
    """Represent a flow working mode of a Gateway device."""

    def __init__(self, device:SunologyAbstractDevice, hass):
        """Set up SunologyFlowWorkingModeSelectEntity for Gateway device."""
        
        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"flowWorkingMode")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._state = None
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
        return f"flowWorkingMode_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def current_option(self):
        """state property"""
        return self.state

    @property
    def state(self):
        """state property"""
        self._state = self._device.flow_working_mode
        return self._state

    @property
    def options(self):
        """options list property"""
        return [e.name for e in FlowWorkingModes]
    

    async def async_select_option(self, option: str) -> None:
        """Change the selected option."""
        self._state = self._device.flow_working_mode = option
        await self._device._set_flowWorkingMode(option)

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} flow working mode"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:finance"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyFlowNodeModeSelectEntity(SelectEntity):
    """Represent a flow node mode of an on/off device."""

    def __init__(self, device:SunologyAbstractDevice, hass):
        """Set up SunologyFlowNodeModeSelectEntity for an on/off device."""
        
        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"flowNodeMode")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._state = None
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
        return f"flowNodeMode_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def current_option(self):
        """state property"""
        return self.state

    @property
    def state(self):
        """state property"""
        self._state = self._device.flowNodeConfig.mode
        return self._state

    @property
    def options(self):
        """options list property"""
        return self._device.supported_flow_node_modes


    async def async_select_option(self, option: str) -> None:
        """Change the selected option."""
        self._state = option
        await self._device._set_flowNodeMode(option)

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} flow node mode"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:lock-clock"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyStoreyWorkingModeSelectEntity(SelectEntity):
    """Represent the working mode of a Storey.

    Options are the firmware modes in lower case (HA translation keys must be),
    shown with their user names: CLOUD_SCHEDULE is Suncast, HUB_REMOTE Expert,
    CUSTOM_REMOTE Home Assistant.
    """

    _attr_translation_key = "storey_working_mode"

    def __init__(self, device:StoreyMaster, hass):
        """Set up SunologyStoreyWorkingModeSelectEntity for a Storey."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"storeyWorkingMode")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._state = None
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
        return f"storeyWorkingMode_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def current_option(self):
        """state property"""
        return self.state

    @property
    def state(self):
        """state property"""
        self._state = self._device.working_mode.lower() if self._device.working_mode is not None else None
        return self._state

    @property
    def options(self):
        """options list property"""
        options = [e.name.lower() for e in StoreyWorkingModes]
        # A mode set elsewhere (app, firmware) must still show up, not as unknown.
        if self.state is not None and self.state not in options:
            options.append(self.state)
        return options

    async def async_select_option(self, option: str) -> None:
        """Change the selected option."""
        await self._device.send_battery_command({"workingMode": option.upper()})
        self.async_write_ha_state()

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} working mode"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:battery-sync"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

# Feature key of each STREAM Meter clamp, the global one first.
_CLAMP_KEYS = {
    SmartMeterPhase.ALL: 'electricalData',
    SmartMeterPhase.PHASE_1: 'electricalDataP1',
    SmartMeterPhase.PHASE_2: 'electricalDataP2',
    SmartMeterPhase.PHASE_3: 'electricalDataP3',
}
_GRID_TYPES = (ElectricalDataFeature.GRID, ElectricalDataFeature.GRID_REV)
# The reversed types are not supported: not offered.
_CLAMP_TYPES = [
    ElectricalDataFeature.UNUSED,
    ElectricalDataFeature.PRODUCER,
    ElectricalDataFeature.LOAD,
    ElectricalDataFeature.GRID,
]
_THREE_PHASE = "three_phase"
_SINGLE_PHASE = "single_phase"


def _clamp_error(translation_key: str):
    return ServiceValidationError(translation_domain=SUNOLOGY_DOMAIN, translation_key=translation_key)


class SunologyMeterClampModeSelectEntity(SelectEntity):
    """Represent the clamp mode of a STREAM Meter.

    Three-phase: the global clamp setting is used, P1 to P3 are UNUSED.
    Single-phase: the global setting is UNUSED, each clamp has its own.
    """

    _attr_translation_key = "meter_clamp_mode"

    def __init__(self, device:SmartMeter_3P, hass):
        """Set up SunologyMeterClampModeSelectEntity for a STREAM Meter."""

        self._device = device
        self._name = device.name
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"clampMode")}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
        self._attr_device_info = device.device_info # For automatic device registration
        self._attr_options = [_THREE_PHASE, _SINGLE_PHASE]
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
        return f"clampMode_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def current_option(self):
        """state property"""
        return _THREE_PHASE if self._device.three_phase else _SINGLE_PHASE

    async def async_select_option(self, option: str) -> None:
        """Change the clamp mode, carrying the clamp type over."""
        if option == self.current_option:
            return
        clamps = self._device.clamps
        unused = ElectricalDataFeature.UNUSED
        if option == _THREE_PHASE:
            # First clamp in use gives the type of the whole meter, the grid by default.
            used = [clamps[key] for key in list(_CLAMP_KEYS.values())[1:] if clamps[key] != unused]
            new_clamps = {key: unused for key in _CLAMP_KEYS.values()}
            new_clamps['electricalData'] = used[0] if used else ElectricalDataFeature.GRID
        else:
            new_clamps = {key: unused for key in _CLAMP_KEYS.values()}
            new_clamps['electricalDataP1'] = clamps['electricalData']
        await self._device.set_clamps(new_clamps)
        self.async_write_ha_state()

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} clamp mode"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:sine-wave"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info

class SunologyMeterClampSelectEntity(SelectEntity):
    """Represent what one STREAM Meter clamp measures.

    The global clamp is only set in three-phase mode, P1 to P3 only in single-phase
    mode, and a single clamp of the meter can measure the grid.
    """

    _attr_translation_key = "meter_clamp_type"

    def __init__(self, device:SmartMeter_3P, phase:SmartMeterPhase, hass):
        """Set up SunologyMeterClampSelectEntity for one clamp of a STREAM Meter."""

        self._device = device
        self._name = device.name
        self._phase = phase
        self._key = _CLAMP_KEYS[phase]
        self.entity_id = f"{ENTITY_ID_FORMAT.format(f"clamp")}_{self._phase}_{_format_devid_mac(device.device_id)}".lower()# pylint: disable=C0301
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
        return f"clamp_{self._phase}_{_format_devid_mac(self._device.device_id)}".lower()

    @property
    def current_option(self):
        """state property"""
        value = self._device.clamps[self._key]
        return value.lower() if value is not None else None

    @property
    def options(self):
        """options list property"""
        options = [e.name.lower() for e in _CLAMP_TYPES]
        # A type set elsewhere must still show up, not as unknown.
        if self.current_option is not None and self.current_option not in options:
            options.append(self.current_option)
        return options

    async def async_select_option(self, option: str) -> None:
        """Change what the clamp measures."""
        value = ElectricalDataFeature(option.upper())
        clamps = self._device.clamps
        if self._phase == SmartMeterPhase.ALL:
            if not self._device.three_phase and value != ElectricalDataFeature.UNUSED:
                raise _clamp_error("meter_clamp_three_phase_only")
        elif self._device.three_phase:
            raise _clamp_error("meter_clamp_single_phase_only")
        if value in _GRID_TYPES and any(
            clamps[key] in _GRID_TYPES for key in _CLAMP_KEYS.values() if key != self._key
        ):
            raise _clamp_error("meter_clamp_single_grid")
        await self._device.set_clamps({**clamps, self._key: value})
        self.async_write_ha_state()

    @property
    def name(self):
        """Return the name of the entity."""
        return f"{self._name} {self._phase} clamp"

    @property
    def icon(self):
        """icon getter"""
        return "mdi:current-ac"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info."""
        return self._device.device_info
