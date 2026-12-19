"""Texts: propiedades MIoT de tipo string de lectura y escritura (p. ej. horarios)."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import XiaomiCameraConfigEntry
from .entity import XiaomiPropertyEntity, setup_property_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: XiaomiCameraConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    setup_property_entities(hass, entry.runtime_data, "text", XiaomiText, async_add_entities)


class XiaomiText(XiaomiPropertyEntity, TextEntity):
    _attr_native_max = 255

    @property
    def native_value(self) -> str | None:
        value = self.value
        return None if value is None else str(value)

    async def async_set_value(self, value: str) -> None:
        await self.async_write_value(value)
