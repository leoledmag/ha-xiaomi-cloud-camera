"""Entidad cámara.

Fuentes de vídeo (opción ``stream_mode``):

- ``streamer``: URL del servicio de streaming P2P/relay (fase 2) según la plantilla configurada.
- ``cloud``: stream en la nube que Xiaomi ofrece para Google Home / Alexa, si la especificación
  del modelo lo declara (``start-hls-stream`` / ``start-rtsp-stream``). No todas las cuentas ni
  modelos lo permiten: si falla se muestra el motivo en el atributo ``stream_error``.
- ``auto``: prueba ``cloud`` y, si no hay vídeo, usa ``streamer``.
- ``none``: sin vídeo, solo la miniatura del último evento.

La imagen fija es siempre la miniatura del último evento de movimiento guardado en la nube.
"""

from __future__ import annotations

import contextlib
import logging
import time
from datetime import datetime
from typing import Any

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import XiaomiCameraConfigEntry
from .api import MiotAction, MiotProperty, MiotSpec, XiaomiCloudError
from .const import (
    CONF_QUALITY,
    CONF_STREAM_MODE,
    CONF_STREAMER_URL,
    DEFAULT_QUALITY,
    DEFAULT_STREAMER_URL,
    EVENT_IMAGE_TTL,
    STREAM_AUTO,
    STREAM_CLOUD,
    STREAM_NONE,
    STREAM_STREAMER,
)
from .entity import XiaomiCameraEntity

_LOGGER = logging.getLogger(__name__)

CLOUD_STREAM_SERVICES = [
    ("camera-stream-for-google-home", "start-hls-stream"),
    ("camera-stream-for-amazon-alexa", "start-rtsp-stream"),
]
DEFAULT_STREAM_TTL = 270  # s, si la respuesta no indica caducidad


async def async_setup_entry(
    hass: HomeAssistant, entry: XiaomiCameraConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(XiaomiCamera(coordinator, did) for did in coordinator.cameras)


def parse_action_out(action: MiotAction, result: dict[str, Any]) -> dict[str, Any]:
    """Normaliza ``out`` de una acción MIoT a ``{"piid": valor}``.

    La nube devuelve ``out`` como lista de valores (en el orden de ``action.out_params``)
    o como lista de objetos ``{"piid", "value"}`` según el firmware.
    """
    out = result.get("out") or []
    values: dict[int, Any] = {}
    for idx, item in enumerate(out):
        if isinstance(item, dict) and "piid" in item:
            values[int(item["piid"])] = item.get("value")
        elif idx < len(action.out_params):
            values[action.out_params[idx]] = item
    return values


class XiaomiCamera(XiaomiCameraEntity, Camera):
    _attr_name = None
    _attr_brand = "Xiaomi"

    def __init__(self, coordinator, did: str) -> None:
        XiaomiCameraEntity.__init__(self, coordinator, did)
        Camera.__init__(self)
        self._attr_unique_id = f"{did}-camera"
        self._attr_model = self.cam.device.model
        spec: MiotSpec | None = self.cam.spec
        self._prop_on: MiotProperty | None = spec.property("camera-control", "on") if spec else None
        self._prop_motion: MiotProperty | None = (
            spec.property("motion-detection", "motion-detection") if spec else None
        )
        self._image: bytes | None = None
        self._image_ts = 0.0
        self._last_event: dict[str, Any] | None = None
        self._stream_url: str | None = None
        self._stream_expires = 0.0
        self._stream_origin: str | None = None
        self._stream_error: str | None = None
        options = coordinator.config_entry.options
        self._mode = options.get(CONF_STREAM_MODE, STREAM_AUTO)
        self._quality = options.get(CONF_QUALITY, DEFAULT_QUALITY)
        self._streamer_url = options.get(CONF_STREAMER_URL, DEFAULT_STREAMER_URL)
        if self._mode != STREAM_NONE:
            self._attr_supported_features = CameraEntityFeature.STREAM
        if self._prop_on and self._prop_on.writable:
            self._attr_supported_features |= CameraEntityFeature.ON_OFF

    # ------------------------------------------------------------ Estado

    @property
    def is_on(self) -> bool:
        if self._prop_on is None:
            return True
        value = self.cam.props.get(self._prop_on.key)
        return True if value is None else bool(value)

    @property
    def motion_detection_enabled(self) -> bool:
        if self._prop_motion is None:
            return False
        return bool(self.cam.props.get(self._prop_motion.key))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {"stream_mode": self._mode, "stream_origin": self._stream_origin}
        if self._stream_error:
            attrs["stream_error"] = self._stream_error
        if self._last_event:
            ts = self._last_event.get("createTime")
            if ts:
                attrs["last_event_time"] = datetime.fromtimestamp(ts / 1000).isoformat()
            attrs["last_event_type"] = self._last_event.get("eventType")
        return attrs

    async def async_turn_on(self) -> None:
        if self._prop_on:
            await self.coordinator.async_set_property(self.did, self._prop_on, True)

    async def async_turn_off(self) -> None:
        if self._prop_on:
            await self.coordinator.async_set_property(self.did, self._prop_on, False)

    async def async_enable_motion_detection(self) -> None:
        if self._prop_motion:
            await self.coordinator.async_set_property(self.did, self._prop_motion, True)

    async def async_disable_motion_detection(self) -> None:
        if self._prop_motion:
            await self.coordinator.async_set_property(self.did, self._prop_motion, False)

    # ------------------------------------------------------------ Imagen

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        if self._image and time.monotonic() - self._image_ts < EVENT_IMAGE_TTL.total_seconds():
            return self._image
        client = self.coordinator.client
        try:
            event = await client.get_last_event(self.did, self.cam.device.model)
            self._last_event = event
            if event:
                image = await client.get_event_image(self.did, event)
                if image:
                    self._image = image
        except XiaomiCloudError as err:
            _LOGGER.debug("Sin miniatura de evento para %s: %s", self.cam.device.model, err)
        self._image_ts = time.monotonic()
        return self._image

    # ------------------------------------------------------------ Vídeo

    async def stream_source(self) -> str | None:
        if self._mode == STREAM_NONE:
            return None
        if self._mode == STREAM_STREAMER:
            return self._streamer_source()
        url = await self._cloud_stream()
        if url or self._mode == STREAM_CLOUD:
            return url
        return self._streamer_source()

    def _streamer_source(self) -> str | None:
        if not self._streamer_url:
            return None
        self._stream_origin = "streamer"
        return self._streamer_url.format(
            did=self.did, model=self.cam.device.model, quality=self._quality
        )

    async def _cloud_stream(self) -> str | None:
        if self._stream_url and time.time() < self._stream_expires:
            return self._stream_url
        spec = self.cam.spec
        if not spec:
            return None
        errors = []
        for service_name, action_name in CLOUD_STREAM_SERVICES:
            action = spec.action(service_name, action_name)
            if not action:
                continue
            try:
                url, ttl = await self._start_cloud_stream(spec, service_name, action)
            except XiaomiCloudError as err:
                errors.append(f"{action_name}: {err}")
                continue
            if url:
                self._stream_url = url
                self._stream_expires = time.time() + ttl
                self._stream_origin = f"cloud:{action_name}"
                self._stream_error = None
                return url
            errors.append(f"{action_name}: respuesta sin stream-address")
        self._stream_error = "; ".join(errors) or "el modelo no declara streams en la nube"
        self._stream_url = None
        return None

    async def _start_cloud_stream(
        self, spec: MiotSpec, service_name: str, action: MiotAction
    ) -> tuple[str | None, float]:
        in_params: list[Any] = []
        video_attr = spec.property(service_name, "video-attribute")
        if video_attr and action.in_params and video_attr.value_list:
            in_params = [video_attr.value_list[0]["value"]]
        stop = spec.action(service_name, "stop-stream")
        if stop:
            with contextlib.suppress(XiaomiCloudError):
                await self.coordinator.async_call_action(self.did, stop.siid, stop.aiid)
        result = await self.coordinator.async_call_action(
            self.did, action.siid, action.aiid, in_params
        )
        out = parse_action_out(action, result)
        address = spec.property(service_name, "stream-address")
        expiration = spec.property(service_name, "expiration-time")
        url = out.get(address.piid) if address else None
        ttl = float(DEFAULT_STREAM_TTL)
        if expiration and out.get(expiration.piid):
            ttl = expiration_to_ttl(float(out[expiration.piid]))
        return (str(url) if url else None), ttl


def expiration_to_ttl(value: float, now: float | None = None) -> float:
    """``expiration-time`` puede ser segundos relativos, epoch en s o epoch en ms."""
    now = time.time() if now is None else now
    if value > 1e12:
        value = value / 1000 - now
    elif value > 1e9:
        value = value - now
    return max(30.0, value - 10)
