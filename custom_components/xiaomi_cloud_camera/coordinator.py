"""Coordinador: lista de cámaras, especificaciones MIoT y sondeo de propiedades."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    MiotProperty,
    MiotSpec,
    MiotSpecClient,
    XiaomiAuthError,
    XiaomiCloudClient,
    XiaomiCloudError,
    XiaomiDevice,
)
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEVICE_LIST_EVERY,
    DOMAIN,
    SPEC_CACHE_TTL,
)

_LOGGER = logging.getLogger(__name__)

SPEC_STORE_VERSION = 1


@dataclass
class CameraData:
    device: XiaomiDevice
    spec: MiotSpec | None
    props: dict[str, Any] = field(default_factory=dict)


class XiaomiCameraCoordinator(DataUpdateCoordinator[dict[str, CameraData]]):
    """Un coordinador por cuenta. Pocas peticiones: lista de dispositivos + 1 lote de props."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: XiaomiCloudClient,
        spec_client: MiotSpecClient,
    ) -> None:
        interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self._spec_client = spec_client
        self._spec_store: Store[dict[str, Any]] = Store(hass, SPEC_STORE_VERSION, f"{DOMAIN}.specs")
        self._spec_cache: dict[str, Any] | None = None
        self._polls = 0
        self.cameras: dict[str, CameraData] = {}

    # ------------------------------------------------------------ Specs

    async def _load_spec(self, device: XiaomiDevice) -> MiotSpec | None:
        if self._spec_cache is None:
            self._spec_cache = await self._spec_store.async_load() or {}
        cache = self._spec_cache
        urn = device.spec_type or cache.get(f"urn:{device.model}")
        entry = cache.get(urn) if urn else None
        if entry and time.time() - entry.get("ts", 0) < SPEC_CACHE_TTL.total_seconds():
            return MiotSpec.from_dict(entry["spec"])
        try:
            if not urn:
                urn = await self._spec_client.find_urn(device.model)
                if not urn:
                    _LOGGER.warning("No hay especificación MIoT publicada para %s", device.model)
                    return None
                cache[f"urn:{device.model}"] = urn
            spec_dict = await self._spec_client.get_spec_dict(urn)
        except XiaomiCloudError as err:
            if entry:  # caché caducada, pero mejor que nada
                return MiotSpec.from_dict(entry["spec"])
            _LOGGER.warning("No se pudo descargar la especificación de %s: %s", device.model, err)
            return None
        cache[urn] = {"ts": time.time(), "spec": spec_dict}
        await self._spec_store.async_save(cache)
        return MiotSpec.from_dict(spec_dict)

    # ---------------------------------------------------------- Sondeo

    async def _async_setup(self) -> None:
        try:
            cameras = await self.client.get_cameras()
        except XiaomiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except XiaomiCloudError as err:
            raise UpdateFailed(f"No se pudo obtener la lista de dispositivos: {err}") from err
        for device in cameras:
            spec = await self._load_spec(device)
            self.cameras[device.did] = CameraData(device=device, spec=spec)
        _LOGGER.debug("Cámaras encontradas: %s", [c.device.model for c in self.cameras.values()])

    async def _async_update_data(self) -> dict[str, CameraData]:
        try:
            if self._polls % DEVICE_LIST_EVERY == 0:
                await self._refresh_devices()
            self._polls += 1
            await self._refresh_properties()
        except XiaomiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except XiaomiCloudError as err:
            raise UpdateFailed(str(err)) from err
        return self.cameras

    async def _refresh_devices(self) -> None:
        for device in await self.client.get_cameras():
            cam = self.cameras.get(device.did)
            if cam is None:
                # Cámara nueva: se añadirá al recargar la integración.
                _LOGGER.info("Nueva cámara detectada (%s); recarga la integración", device.model)
                continue
            cam.device = device

    async def _refresh_properties(self) -> None:
        params: list[dict[str, Any]] = []
        for did, cam in self.cameras.items():
            if not cam.spec or not cam.device.online:
                continue
            params.extend(
                {"did": did, "siid": p.siid, "piid": p.piid} for p in cam.spec.readable_properties()
            )
        if not params:
            return
        for item in await self.client.get_properties(params):
            cam = self.cameras.get(str(item.get("did")))
            if cam is None or item.get("code", 0) != 0:
                continue
            cam.props[f"{item['siid']}.{item['piid']}"] = item.get("value")

    # -------------------------------------------------------- Escritura

    async def async_set_property(self, did: str, prop: MiotProperty, value: Any) -> None:
        value = prop.coerce(value)
        try:
            await self.client.set_property(did, prop.siid, prop.piid, value)
        except XiaomiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        self.cameras[did].props[prop.key] = value
        self.async_set_updated_data(self.cameras)

    async def async_call_action(
        self, did: str, siid: int, aiid: int, in_params: list[Any] | None = None
    ) -> dict[str, Any]:
        try:
            return await self.client.call_action(did, siid, aiid, in_params)
        except XiaomiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
