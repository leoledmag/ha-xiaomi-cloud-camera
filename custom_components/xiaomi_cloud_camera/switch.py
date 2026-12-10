"""Switches: propiedades MIoT booleanas de lectura y escritura."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import XiaomiCameraConfigEntry
from .entity import XiaomiPropertyEntity, setup_property_entities


async def async_setup_entry(
    hass: HomeAssistant, entry: XiaomiCameraConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    setup_property_entities(hass, entry.runtime_data, "switch", XiaomiSwitch, async_add_entities)


class XiaomiSwitch(XiaomiPropertyEntity, SwitchEntity):
    @property
    def is_on(self) -> bool | None:
        value = self.value
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.async_write_value(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.async_write_value(False)
