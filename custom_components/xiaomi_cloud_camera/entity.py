"""Entidades base."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.const import (
    PERCENTAGE,
    UnitOfInformation,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity import Entity, EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import MiotAction, MiotProperty
from .const import DOMAIN
from .coordinator import CameraData, XiaomiCameraCoordinator

UNITS = {
    "percentage": PERCENTAGE,
    "celsius": UnitOfTemperature.CELSIUS,
    "seconds": UnitOfTime.SECONDS,
    "minutes": UnitOfTime.MINUTES,
    "hours": UnitOfTime.HOURS,
    "days": UnitOfTime.DAYS,
    "arcdegrees": "°",
    "kB": UnitOfInformation.KILOBYTES,
    "MB": UnitOfInformation.MEGABYTES,
}

#: Servicios cuyas entidades son de diagnóstico / configuración.
DIAGNOSTIC_SERVICES = {"memory-card-management"}
CONFIG_SERVICES = {"camera-control", "motion-detection", "indicator-light", "other-functions"}
#: Servicios de fabricante: entidades desactivadas por defecto.
VENDOR_SERVICES = {"other-functions"}


def device_info(cam: CameraData) -> DeviceInfo:
    dev = cam.device
    info = DeviceInfo(
        identifiers={(DOMAIN, dev.did)},
        name=dev.name,
        manufacturer="Xiaomi",
        model=dev.model,
        sw_version=dev.firmware,
    )
    if dev.mac:
        info["connections"] = {(CONNECTION_NETWORK_MAC, dev.mac.lower())}
    return info


class XiaomiCameraEntity(CoordinatorEntity[XiaomiCameraCoordinator]):
    """Entidad ligada a una cámara."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: XiaomiCameraCoordinator, did: str) -> None:
        super().__init__(coordinator)
        self.did = did
        self._attr_device_info = device_info(self.cam)

    @property
    def cam(self) -> CameraData:
        return self.coordinator.cameras[self.did]

    @property
    def available(self) -> bool:
        return super().available and self.cam.device.online


class XiaomiPropertyEntity(XiaomiCameraEntity):
    """Entidad basada en una propiedad MIoT."""

    def __init__(self, coordinator: XiaomiCameraCoordinator, did: str, prop: MiotProperty) -> None:
        super().__init__(coordinator, did)
        self.prop = prop
        self._attr_unique_id = f"{did}-p-{prop.siid}-{prop.piid}"
        self._attr_name = prop.description
        if prop.service_name in DIAGNOSTIC_SERVICES:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        elif prop.service_name in CONFIG_SERVICES and prop.writable:
            self._attr_entity_category = EntityCategory.CONFIG
        if prop.service_name in VENDOR_SERVICES:
            self._attr_entity_registry_enabled_default = False

    @property
    def value(self) -> Any:
        return self.cam.props.get(self.prop.key)

    async def async_write_value(self, value: Any) -> None:
        await self.coordinator.async_set_property(self.did, self.prop, value)


def setup_property_entities(
    hass: HomeAssistant,
    coordinator: XiaomiCameraCoordinator,
    platform: str,
    factory: Callable[[XiaomiCameraCoordinator, str, MiotProperty], Entity],
    async_add_entities: AddEntitiesCallback,
) -> None:
    entities: list[Entity] = []
    for did, cam in coordinator.cameras.items():
        if not cam.spec:
            continue
        for prop in cam.spec.entity_properties():
            if prop.platform == platform:
                entities.append(factory(coordinator, did, prop))
    async_add_entities(entities)


def iter_actions(coordinator: XiaomiCameraCoordinator) -> Iterable[tuple[str, MiotAction]]:
    for did, cam in coordinator.cameras.items():
        if cam.spec:
            for action in cam.spec.entity_actions():
                yield did, action
