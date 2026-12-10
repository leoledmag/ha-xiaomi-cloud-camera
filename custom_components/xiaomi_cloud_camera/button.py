"""Botones: acciones MIoT sin parámetros (desactivados por defecto)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import XiaomiCameraConfigEntry
from .api import MiotAction
from .entity import XiaomiCameraEntity, icon_for, iter_actions


async def async_setup_entry(
    hass: HomeAssistant, entry: XiaomiCameraConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        XiaomiActionButton(coordinator, did, action) for did, action in iter_actions(coordinator)
    )


class XiaomiActionButton(XiaomiCameraEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator, did: str, action: MiotAction) -> None:
        super().__init__(coordinator, did)
        self.action = action
        self._attr_unique_id = f"{did}-a-{action.siid}-{action.aiid}"
        self._attr_name = action.description
        if icon := icon_for(action.service_name, action.name):
            self._attr_icon = icon

    async def async_press(self) -> None:
        await self.coordinator.async_call_action(self.did, self.action.siid, self.action.aiid)
