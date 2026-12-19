"""Sensores: propiedades MIoT de solo lectura y estado online de cada cámara."""

from __future__ import annotations

from typing import Any, ClassVar

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import XiaomiCameraConfigEntry
from .entity import UNITS, XiaomiCameraEntity, XiaomiPropertyEntity, setup_property_entities

NUMERIC = {"uint8", "uint16", "uint32", "uint64", "int8", "int16", "int32", "int64", "float"}


async def async_setup_entry(
    hass: HomeAssistant, entry: XiaomiCameraConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    setup_property_entities(hass, coordinator, "sensor", XiaomiSensor, async_add_entities)
    async_add_entities(XiaomiOnlineSensor(coordinator, did) for did in coordinator.cameras)


class XiaomiSensor(XiaomiPropertyEntity, SensorEntity):
    def __init__(self, *args) -> None:
        super().__init__(*args)
        self._labels = self.prop.options
        if self._labels:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = list(self._labels.values())
        elif self.prop.format in NUMERIC:
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_native_unit_of_measurement = UNITS.get(self.prop.unit or "", self.prop.unit)

    @property
    def native_value(self) -> Any:
        value = self.value
        if self._labels:
            return self._labels.get(value)
        return value


class XiaomiOnlineSensor(XiaomiCameraEntity, SensorEntity):
    """Estado de conexión de la cámara con la nube de Xiaomi."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options: ClassVar[list[str]] = ["online", "offline"]
    _attr_translation_key = "cloud_status"

    def __init__(self, coordinator, did: str) -> None:
        super().__init__(coordinator, did)
        self._attr_unique_id = f"{did}-cloud-status"

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> str:
        return "online" if self.cam.device.online else "offline"
