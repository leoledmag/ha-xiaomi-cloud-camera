"""Cliente de la API en la nube de Xiaomi (MiIO / MIoT)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import aiohttp

from .auth import XiaomiAuth, XiaomiCredentials, mask, user_agent
from .crypto import decrypt_response, encrypt_params
from .exceptions import (
    XiaomiApiError,
    XiaomiAuthError,
    XiaomiCloudError,
    XiaomiConnectionError,
)

_LOGGER = logging.getLogger(__name__)

REGIONS = ["cn", "de", "i2", "ru", "sg", "us"]
CODE_AUTH = 3  # "auth err": serviceToken caducado
TIMEOUT = aiohttp.ClientTimeout(total=20)
PROP_BATCH = 100  # propiedades por llamada a miotspec/prop/get

CredentialsCallback = Callable[[XiaomiCredentials], Awaitable[None] | None]


def api_base(region: str) -> str:
    return "https://api.io.mi.com/app" if region == "cn" else f"https://{region}.api.io.mi.com/app"


def host_for(region: str, host: str) -> str:
    """Hosts de cámara: ``business.smartcamera.api.io.mi.com`` con prefijo regional."""
    return host if region == "cn" else f"{region}.{host}"


@dataclass
class XiaomiDevice:
    did: str
    name: str
    model: str
    online: bool
    spec_type: str | None = None
    firmware: str | None = None
    mac: str | None = None
    local_ip: str | None = None
    shared: bool = False
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def is_camera(self) -> bool:
        return (
            ".camera." in self.model
            or ".cateye." in self.model
            or ":camera:" in (self.spec_type or "")
        )

    @classmethod
    def from_api(cls, data: dict[str, Any], *, shared: bool = False) -> XiaomiDevice:
        extra = data.get("extra") or {}
        return cls(
            did=str(data.get("did")),
            name=data.get("name") or str(data.get("did")),
            model=data.get("model") or "",
            online=bool(data.get("isOnline")),
            spec_type=data.get("spec_type"),
            firmware=extra.get("fw_version"),
            mac=data.get("mac"),
            local_ip=data.get("localip"),
            shared=shared,
            raw=data,
        )


class XiaomiCloudClient:
    """Peticiones firmadas (RC4) a ``{region}.api.io.mi.com`` con renovación de sesión."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        credentials: XiaomiCredentials,
        region: str,
        on_credentials_updated: CredentialsCallback | None = None,
    ) -> None:
        if region not in REGIONS:
            raise ValueError(f"Región no soportada: {region}")
        self._session = session
        self.credentials = credentials
        self.region = region
        self._on_credentials_updated = on_credentials_updated
        self._ua = user_agent()
        self._relogin_lock = asyncio.Lock()

    # ------------------------------------------------------------ Sesión

    def _cookies(self) -> str:
        c = self.credentials
        parts = {
            "userId": c.user_id,
            "cUserId": c.c_user_id,
            "serviceToken": c.service_token,
            "yetAnotherServiceToken": c.service_token,
            "locale": "en_US",
            "channel": "MI_APP_STORE",
        }
        return "; ".join(f"{k}={v}" for k, v in parts.items() if v)

    async def refresh_session(self) -> None:
        """Renueva ``serviceToken`` con ``passToken``. Lanza XiaomiAuthError si no es posible."""
        old_token = self.credentials.service_token
        async with self._relogin_lock:
            if self.credentials.service_token != old_token:
                return  # otra corrutina ya la renovó
            auth = XiaomiAuth(self._session)
            self.credentials = await auth.login_with_token(
                self.credentials.user_id, self.credentials.pass_token
            )
            _LOGGER.debug("Sesión de Xiaomi renovada (userId=%s)", mask(self.credentials.user_id))
            if self._on_credentials_updated:
                res = self._on_credentials_updated(self.credentials)
                if asyncio.iscoroutine(res):
                    await res

    # ---------------------------------------------------------- Peticiones

    async def _signed_request(self, method: str, url: str, data: Any) -> dict[str, Any]:
        params, key = encrypt_params(method, url, data, self.credentials.ssecurity)
        headers = {
            "User-Agent": self._ua,
            "Accept-Encoding": "identity",
            "x-xiaomi-protocal-flag-cli": "PROTOCAL-HTTP2",
            "MIOT-ENCRYPT-ALGORITHM": "ENCRYPT-RC4",
            "Cookie": self._cookies(),
        }
        try:
            if method == "GET":
                ctx = self._session.get(url, params=params, headers=headers, timeout=TIMEOUT)
            else:
                ctx = self._session.post(url, data=params, headers=headers, timeout=TIMEOUT)
            async with ctx as resp:
                body = await resp.text()
                status = resp.status
        except (aiohttp.ClientError, TimeoutError) as err:
            raise XiaomiConnectionError(f"Error de conexión con la API de Xiaomi: {err}") from err

        if status == 401:
            raise _SessionExpired
        if status != 200:
            raise XiaomiApiError(status, f"HTTP {status}")
        try:
            payload = json.loads(decrypt_response(key, body))
        except ValueError:
            # Algunos errores llegan en claro (sin cifrar).
            try:
                payload = json.loads(body)
            except ValueError as err:
                raise XiaomiCloudError("Respuesta de la API no válida") from err
        code = payload.get("code")
        if code == CODE_AUTH:
            raise _SessionExpired
        if code not in (0, None):
            raise XiaomiApiError(code, str(payload.get("message") or payload.get("desc")))
        return payload

    async def request(self, url: str, data: Any, method: str = "POST") -> dict[str, Any]:
        """Petición con un reintento tras renovar la sesión si ha caducado."""
        try:
            return await self._signed_request(method, url, data)
        except _SessionExpired:
            pass
        try:
            await self.refresh_session()
        except XiaomiAuthError:
            raise
        try:
            return await self._signed_request(method, url, data)
        except _SessionExpired as err:
            raise XiaomiAuthError("La sesión de Xiaomi ha caducado") from err

    async def app_request(self, path: str, data: Any) -> Any:
        payload = await self.request(f"{api_base(self.region)}{path}", data)
        return payload.get("result")

    # ------------------------------------------------------------ Dispositivos

    async def get_devices(self) -> list[XiaomiDevice]:
        """Own devices plus those in homes other accounts share with this one."""
        result = await self.app_request(
            "/home/device_list",
            {
                "getVirtualModel": True,
                "getHuamiDevices": 1,
                "get_split_device": False,
                "support_smart_home": True,
            },
        )
        devices: dict[str, XiaomiDevice] = {}
        for d in (result or {}).get("list") or []:
            dev = XiaomiDevice.from_api(d)
            devices[dev.did] = dev

        # Shared devices are not in device_list: they are listed per shared home. A failure here
        # must not hide the account's own devices.
        try:
            homes = await self._shared_homes()
            for home_id, owner in homes:
                for d in await self._home_devices(home_id, owner):
                    if str(d.get("did")) not in devices:
                        dev = XiaomiDevice.from_api(d, shared=True)
                        devices[dev.did] = dev
        except (XiaomiApiError, XiaomiConnectionError) as err:
            _LOGGER.warning("No se pudieron leer los dispositivos compartidos: %s", err)
        return list(devices.values())

    async def _shared_homes(self) -> list[tuple[int, int]]:
        """(home_id, owner) of every home that belongs to another account."""
        own = str(self.credentials.user_id)
        homes: dict[tuple[int, int], None] = {}

        res = await self.app_request(
            "/v2/homeroom/gethome",
            {"fg": True, "fetch_share": True, "fetch_share_dev": True, "limit": 300, "app_ver": 7},
        )
        for h in (res or {}).get("homelist") or []:
            if h.get("id") and h.get("uid") and str(h["uid"]) != own:
                homes[(int(h["id"]), int(h["uid"]))] = None

        res = await self.app_request(
            "/v2/user/get_device_cnt", {"fetch_own": True, "fetch_share": True}
        )
        for h in ((res or {}).get("share") or {}).get("share_family") or []:
            if h.get("home_id") and h.get("home_owner"):
                homes[(int(h["home_id"]), int(h["home_owner"]))] = None

        _LOGGER.debug("Hogares compartidos con esta cuenta: %d", len(homes))
        return list(homes)

    async def _home_devices(self, home_id: int, owner: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        start_did = ""
        for _ in range(20):  # 20 pages x 300: plenty, and no endless loop
            res = await self.app_request(
                "/v2/home/home_device_list",
                {
                    "home_owner": owner,
                    "home_id": home_id,
                    "limit": 300,
                    "start_did": start_did,
                    "get_split_device": False,
                    "support_smart_home": True,
                },
            )
            res = res or {}
            out.extend(res.get("device_info") or [])
            start_did = res.get("max_did") or ""
            if not (res.get("has_more") and start_did):
                break
        return out

    async def get_cameras(self) -> list[XiaomiDevice]:
        return [d for d in await self.get_devices() if d.is_camera]

    # ------------------------------------------------------------------ MIoT

    async def get_properties(self, params: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """``params``: ``[{"did", "siid", "piid"}]``. Agrupa en lotes para no saturar la API."""
        results: list[dict[str, Any]] = []
        for i in range(0, len(params), PROP_BATCH):
            batch = params[i : i + PROP_BATCH]
            res = await self.app_request("/miotspec/prop/get", {"params": batch, "datasource": 1})
            results.extend(res or [])
        return results

    async def set_property(self, did: str, siid: int, piid: int, value: Any) -> dict[str, Any]:
        res = await self.app_request(
            "/miotspec/prop/set",
            {"params": [{"did": did, "siid": siid, "piid": piid, "value": value}]},
        )
        item = (res or [{}])[0]
        if item.get("code", 0) != 0:
            raise XiaomiApiError(item.get("code"), "No se pudo cambiar la propiedad")
        return item

    async def call_action(
        self, did: str, siid: int, aiid: int, in_params: list[Any] | None = None
    ) -> dict[str, Any]:
        res = await self.app_request(
            "/miotspec/action",
            {"params": {"did": did, "siid": siid, "aiid": aiid, "in": in_params or []}},
        )
        res = res or {}
        if res.get("code", 0) != 0:
            raise XiaomiApiError(res.get("code"), "La acción ha fallado")
        return res

    # ------------------------------------------------------------- Eventos

    async def get_last_event(self, did: str, model: str, days: int = 7) -> dict[str, Any] | None:
        """Último evento de movimiento guardado en la nube (puede no haber ninguno)."""
        now_ms = int(time.time() * 1000)
        url = f"https://{host_for(self.region, 'business.smartcamera.api.io.mi.com')}/common/app/get/eventlist"
        data = {
            "did": did,
            "model": model,
            "doorBell": False,
            "eventType": "Default",
            "needMerge": True,
            "sortType": "DESC",
            "region": self.region.upper(),
            "language": "en_US",
            "beginTime": now_ms - days * 86400 * 1000,
            "endTime": now_ms + 999,
            "limit": 1,
        }
        payload = await self.request(url, data, method="GET")
        events = (payload.get("data") or {}).get("thirdPartPlayUnits") or []
        return events[0] if events else None

    async def get_event_image(self, did: str, event: dict[str, Any]) -> bytes | None:
        """Descarga y descifra (AES-128-CBC, clave = ssecurity) la miniatura de un evento."""
        file_id, store_id = event.get("fileId"), event.get("imgStoreId")
        if not (file_id and store_id):
            return None
        iv = os.urandom(16)
        url = f"https://{host_for(self.region, 'processor.smartcamera.api.io.mi.com')}/miot/camera/app/v1/img"
        data = {
            "did": did,
            "fileId": file_id,
            "stoId": store_id,
            "segmentIv": base64.b64encode(iv).decode(),
        }
        params, _ = encrypt_params("GET", url, data, self.credentials.ssecurity)
        params["yetAnotherServiceToken"] = self.credentials.service_token
        try:
            async with self._session.get(
                f"{url}?{urlencode(params)}",
                headers={"Cookie": self._cookies(), "User-Agent": self._ua},
                timeout=TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    return None
                body = await resp.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise XiaomiConnectionError(str(err)) from err
        return aes_cbc_decrypt(base64.b64decode(self.credentials.ssecurity)[:16], iv, body)


def aes_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes | None:
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    if not data or len(data) % 16:
        return None
    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    plain = decryptor.update(data) + decryptor.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    try:
        return unpadder.update(plain) + unpadder.finalize()
    except ValueError:
        return plain


class _SessionExpired(XiaomiCloudError):
    """Uso interno: serviceToken caducado."""
