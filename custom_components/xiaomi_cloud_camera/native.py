"""Vídeo integrado (sin complemento): la integración conecta con la cámara por CS2 y sirve el
vídeo original (H.265 o H.264, sin audio) como MPEG-TS en un servidor HTTP local.

El servidor escucha solo en ``127.0.0.1`` con un puerto aleatorio y un token aleatorio en la URL.
Cada petición abre una sesión con la cámara y la cierra cuando el cliente (el ``stream`` de
Home Assistant o su go2rtc) deja de leer.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from dataclasses import dataclass
from typing import Any

from aiohttp import web
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant

from .api import XiaomiCloudError
from .api.miss import VIDEO_CODECS, MissError, MissSession, UnsupportedCamera
from .api.tsmux import TsMuxer
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

DATA_SERVER = f"{DOMAIN}_native_server"
QUALITIES = ("sd", "hd", "auto")


def mask(did: str) -> str:
    return did if len(did) <= 6 else f"{did[:3]}******{did[-3:]}"


@dataclass
class _Camera:
    cloud: Any
    unsupported: str | None = None
    last_error: str | None = None


class NativeStreamServer:
    """Servidor HTTP local compartido por todas las entradas de la integración."""

    def __init__(self) -> None:
        self._token = secrets.token_urlsafe(24)
        self._cameras: dict[str, _Camera] = {}
        self._runner: web.ServerRunner | None = None
        self.port = 0

    async def async_start(self) -> None:
        server = web.Server(self._handle)
        self._runner = web.ServerRunner(server, handle_signals=False)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        sockets = getattr(site._server, "sockets", None) or []
        self.port = sockets[0].getsockname()[1]
        _LOGGER.debug("Vídeo integrado escuchando en 127.0.0.1:%s", self.port)

    async def async_stop(self, _event: Event | None = None) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None

    def register(self, did: str, cloud: Any) -> None:
        cam = self._cameras.get(did)
        if cam is None:
            self._cameras[did] = _Camera(cloud)
        else:
            cam.cloud = cloud

    def unsupported(self, did: str) -> str | None:
        cam = self._cameras.get(did)
        return cam.unsupported if cam else None

    def last_error(self, did: str) -> str | None:
        cam = self._cameras.get(did)
        return cam.last_error if cam else None

    def url(self, did: str, quality: str) -> str:
        if quality not in QUALITIES:
            quality = "sd"
        return f"http://127.0.0.1:{self.port}/{self._token}/{did}/{quality}.ts"

    async def _handle(self, request: web.BaseRequest) -> web.StreamResponse:
        parts = request.path.strip("/").split("/")
        if (
            len(parts) != 3
            or not secrets.compare_digest(parts[0], self._token)
            or not parts[2].endswith(".ts")
        ):
            raise web.HTTPNotFound
        did, quality = parts[1], parts[2][:-3]
        cam = self._cameras.get(did)
        if cam is None or quality not in QUALITIES:
            raise web.HTTPNotFound

        try:
            session = await MissSession.open(cam.cloud, did, quality)
        except UnsupportedCamera as err:
            cam.unsupported = cam.last_error = str(err)
            _LOGGER.warning("Vídeo integrado no disponible para %s: %s", mask(did), err)
            raise web.HTTPNotImplemented from err
        except (MissError, OSError) as err:
            cam.last_error = str(err)
            _LOGGER.warning("No se pudo conectar con la cámara %s: %s", mask(did), err)
            raise web.HTTPBadGateway from err
        except XiaomiCloudError as err:
            cam.last_error = str(err)
            _LOGGER.warning("No se pudo preparar el vídeo de %s: %s", mask(did), err)
            raise web.HTTPBadGateway from err

        cam.last_error = None
        _LOGGER.debug("Vídeo integrado de %s conectado por %s", mask(did), session.conn.protocol)
        resp = web.StreamResponse(
            headers={"Content-Type": "video/mp2t", "Cache-Control": "no-store"}
        )
        muxer = TsMuxer()
        try:
            await resp.prepare(request)
            while True:
                pkt = await session.read_packet()
                if pkt.codec not in VIDEO_CODECS:
                    continue
                data = muxer.write(pkt.codec, pkt.timestamp, pkt.payload)
                if data:
                    await resp.write(data)
        except ConnectionResetError:
            pass  # el cliente cerró
        except MissError as err:
            cam.last_error = str(err)
            _LOGGER.info("Vídeo integrado de %s interrumpido: %s", mask(did), err)
        finally:
            session.close()
            _LOGGER.debug("Vídeo integrado de %s cerrado", mask(did))
        with contextlib.suppress(Exception):
            await resp.write_eof()
        return resp


async def async_get_server(hass: HomeAssistant) -> NativeStreamServer:
    """Servidor compartido; se crea al pedir el primer vídeo integrado."""
    lock: asyncio.Lock = hass.data.setdefault(f"{DATA_SERVER}_lock", asyncio.Lock())
    async with lock:
        server: NativeStreamServer | None = hass.data.get(DATA_SERVER)
        if server is None:
            server = NativeStreamServer()
            await server.async_start()
            hass.data[DATA_SERVER] = server
            hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, server.async_stop)
        return server
