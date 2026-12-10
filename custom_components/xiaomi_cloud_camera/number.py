"""Numbers: propiedades MIoT numéricas con rango."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import XiaomiCameraConfigEntry
from .entity import UNITS, XiaomiPropertyEntity, setup_property_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: XiaomiCameraConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    setup_property_entities(hass, entry.runtime_data, "number", XiaomiNumber, async_add_entities)


class XiaomiNumber(XiaomiPropertyEntity, NumberEntity):
    def __init__(self, *args) -> None:
        super().__init__(*args)
        low, high, step = ([*list(self.prop.value_range or []), 0, 100, 1])[:3]
        self._attr_native_min_value = float(low)
        self._attr_native_max_value = float(high)
        self._attr_native_step = float(step or 1)
        self._attr_native_unit_of_measurement = UNITS.get(self.prop.unit or "", self.prop.unit)
        self._attr_mode = NumberMode.BOX if (high - low) / (step or 1) > 100 else NumberMode.SLIDER

    @property
    def native_value(self) -> float | None:
        value = self.value
        try:
            return None if value is None else float(value)
        except (TypeError, ValueError):
            return None

    async def async_set_native_value(self, value: float) -> None:
        await self.async_write_value(value)
