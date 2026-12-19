"""Selects: propiedades MIoT con lista de valores."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import XiaomiCameraConfigEntry
from .entity import XiaomiPropertyEntity, setup_property_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: XiaomiCameraConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    setup_property_entities(hass, entry.runtime_data, "select", XiaomiSelect, async_add_entities)


class XiaomiSelect(XiaomiPropertyEntity, SelectEntity):
    def __init__(self, *args) -> None:
        super().__init__(*args)
        self._labels = self.prop.options
        self._attr_options = list(self._labels.values())

    @property
    def current_option(self) -> str | None:
        return self._labels.get(self.value)  # type: ignore[arg-type]

    async def async_select_option(self, option: str) -> None:
        value = next(v for v, label in self._labels.items() if label == option)
        await self.async_write_value(value)
