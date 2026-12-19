"""Binary sensors: propiedades MIoT booleanas de solo lectura."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import XiaomiCameraConfigEntry
from .entity import XiaomiPropertyEntity, setup_property_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: XiaomiCameraConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    setup_property_entities(
        hass, entry.runtime_data, "binary_sensor", XiaomiBinarySensor, async_add_entities
    )


class XiaomiBinarySensor(XiaomiPropertyEntity, BinarySensorEntity):
    @property
    def is_on(self) -> bool | None:
        value = self.value
        return None if value is None else bool(value)
