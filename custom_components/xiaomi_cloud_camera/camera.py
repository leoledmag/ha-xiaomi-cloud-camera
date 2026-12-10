"""Entidad cámara.

Fuentes de vídeo (opción ``stream_mode``):

- ``streamer``: complemento "Xiaomi Cloud Streamer" (P2P/relay de Xiaomi, H.264 + AAC).
- ``native``: la propia integración conecta por P2P/relay y entrega el vídeo original
  (H.265 en la mayoría de cámaras, sin audio). No necesita complemento.
- ``cloud``: stream en la nube que Xiaomi ofrece para Google Home / Alexa, si la especificación
  del modelo lo declara (``start-hls-stream`` / ``start-rtsp-stream``). No todas las cuentas ni
  modelos lo permiten: si falla se muestra el motivo en el atributo ``stream_error``.
- ``auto``: el complemento si responde; si no, ``native``; si la cámara no es CS2, ``cloud``.
- ``none``: sin vídeo, solo la miniatura del último evento.

Imagen fija: un fotograma del complemento (cada 5 minutos como mucho, para no tener la cámara
conectada todo el rato) y, si no hay complemento, la miniatura del último evento de la nube.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlsplit

import aiohttp
from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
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
    OLD_STREAMER_URL,
    STREAM_AUTO,
    STREAM_CLOUD,
    STREAM_NATIVE,
    STREAM_NONE,
    STREAM_STREAMER,
    STREAMER_API_PORT,
    STREAMER_CHECK_TTL,
    STREAMER_SNAPSHOT_TTL,
)
from .entity import XiaomiCameraEntity
from .native import async_get_server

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
        if self._streamer_url == OLD_STREAMER_URL:
            self._streamer_url = DEFAULT_STREAMER_URL
        self._streamer_ok = False
        self._streamer_checked = 0.0
        self._frame: bytes | None = None
        self._native_error: str | None = None
        self._frame_ts = 0.0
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
        error = self._stream_error
        if self._stream_origin == STREAM_NATIVE and self._native_error:
            error = self._native_error
        if error:
            attrs["stream_error"] = error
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
        if self._mode in (STREAM_AUTO, STREAM_STREAMER) and await self._streamer_available():
            frame = await self._streamer_frame()
            if frame:
                return frame
        if self._stream_origin == STREAM_NATIVE and self.stream and self.stream.available:
            # Mientras se ve el vídeo integrado, el último fotograma clave del propio stream.
            with contextlib.suppress(Exception):
                image = await self.stream.async_get_image(width, height)
                if image:
                    return image
        return await self._event_image()

    async def _streamer_frame(self) -> bytes | None:
        """Fotograma JPEG desde la API de go2rtc del complemento."""
        if (
            self._frame
            and time.monotonic() - self._frame_ts < STREAMER_SNAPSHOT_TTL.total_seconds()
        ):
            return self._frame
        url = streamer_frame_url(self._streamer_url, self.did)
        if not url:
            return None
        self._frame_ts = time.monotonic()  # también en error: no reintentar en cada petición
        try:
            session = async_get_clientsession(self.hass)
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=40)) as resp:
                if resp.status == 200:
                    self._frame = await resp.read()
                else:
                    _LOGGER.debug("Fotograma de %s: HTTP %s", self.cam.device.model, resp.status)
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.debug("Fotograma de %s: %s", self.cam.device.model, err)
        return self._frame

    async def _event_image(self) -> bytes | None:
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
        if self._mode == STREAM_CLOUD:
            return await self._cloud_stream()
        if self._mode == STREAM_NATIVE:
            return await self._native_source()
        # auto
        if await self._streamer_available():
            return self._streamer_source()
        url = await self._native_source()
        if url:
            return url
        return await self._cloud_stream()

    async def _native_source(self) -> str | None:
        """Vídeo integrado; None si ya se sabe que la cámara no usa CS2."""
        server = await async_get_server(self.hass)
        server.register(self.did, self.coordinator.client)
        self._native_error = server.last_error(self.did)
        if server.unsupported(self.did):
            return None
        self._stream_origin = STREAM_NATIVE
        return server.url(self.did, self._quality)

    def _streamer_source(self) -> str | None:
        if not self._streamer_url:
            return None
        self._stream_origin = "streamer"
        return streamer_source(self._streamer_url, self.did, self.cam.device.model, self._quality)

    async def _streamer_available(self) -> bool:
        """¿Responde el complemento? Se comprueba como mucho cada 30 s."""
        if time.monotonic() - self._streamer_checked < STREAMER_CHECK_TTL.total_seconds():
            return self._streamer_ok
        self._streamer_checked = time.monotonic()
        self._streamer_ok = await port_open(self._streamer_url)
        return self._streamer_ok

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


def streamer_source(template: str, did: str, model: str, quality: str) -> str:
    """URL del complemento: ``{stream}`` es ``<did>`` (SD) o ``<did>_hd`` (HD y auto)."""
    stream = did if quality == "sd" else f"{did}_hd"
    return template.format(stream=stream, did=did, model=model, quality=quality)


def streamer_frame_url(template: str, did: str) -> str | None:
    """URL de un fotograma JPEG en la API de go2rtc, en el mismo host que la URL RTSP."""
    host = urlsplit(template).hostname
    if not host:
        return None
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{STREAMER_API_PORT}/api/frame.jpeg?src={quote(did)}_raw"


async def port_open(url: str, wait: float = 2.0) -> bool:
    """¿Acepta conexiones TCP el host:puerto de la URL?"""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port or 554
    except ValueError:
        return False
    if not host:
        return False
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), wait)
    except (OSError, TimeoutError):
        return False
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()
    return True
