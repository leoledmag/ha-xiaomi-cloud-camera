"""Firma y cifrado RC4 de la API "/app" de Xiaomi.

Algoritmo documentado por go2rtc (MIT, (c) 2022 Alexey Khit),
hass-xiaomi-miot (Apache-2.0) y Xiaomi-cloud-tokens-extractor (MIT, (c) 2020 Piotr Machowski).
Reimplementado aquí en Python puro.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from typing import Any
from urllib.parse import urlparse


class RC4:
    """RC4 mínimo. Xiaomi descarta los primeros 1024 bytes del keystream."""

    def __init__(self, key: bytes) -> None:
        s = list(range(256))
        j = 0
        for i in range(256):
            j = (j + s[i] + key[i % len(key)]) & 0xFF
            s[i], s[j] = s[j], s[i]
        self._s = s
        self._i = 0
        self._j = 0
        self.crypt(bytes(1024))

    def crypt(self, data: bytes) -> bytes:
        s, i, j = self._s, self._i, self._j
        out = bytearray(len(data))
        for n, byte in enumerate(data):
            i = (i + 1) & 0xFF
            j = (j + s[i]) & 0xFF
            s[i], s[j] = s[j], s[i]
            out[n] = byte ^ s[(s[i] + s[j]) & 0xFF]
        self._i, self._j = i, j
        return bytes(out)


def gen_nonce(now: float | None = None) -> bytes:
    """8 bytes aleatorios + minutos desde epoch (uint32 big endian)."""
    minutes = int((time.time() if now is None else now) // 60)
    return os.urandom(8) + minutes.to_bytes(4, "big")


def signed_nonce(ssecurity: str, nonce: bytes) -> bytes:
    return hashlib.sha256(base64.b64decode(ssecurity) + nonce).digest()


def _sha1_signature(method: str, path: str, params: dict[str, str], key: bytes) -> str:
    parts = [method.upper(), path]
    parts.extend(f"{k}={v}" for k, v in params.items())
    parts.append(base64.b64encode(key).decode())
    return base64.b64encode(hashlib.sha1("&".join(parts).encode()).digest()).decode()


def api_path(url: str) -> str:
    """Ruta usada en la firma: sin el prefijo ``/app``."""
    path = urlparse(url).path
    if path.startswith("/app/"):
        path = path[4:]
    return path


def encrypt_params(
    method: str, url: str, data: dict[str, Any] | str, ssecurity: str, *, now: float | None = None
) -> tuple[dict[str, str], bytes]:
    """Devuelve los parámetros cifrados del formulario y la clave para descifrar la respuesta."""
    if not isinstance(data, str):
        data = json.dumps(data, separators=(",", ":"))
    nonce = gen_nonce(now)
    key = signed_nonce(ssecurity, nonce)
    path = api_path(url)

    params: dict[str, str] = {"data": data}
    params["rc4_hash__"] = _sha1_signature(method, path, params, key)
    params = {k: base64.b64encode(RC4(key).crypt(v.encode())).decode() for k, v in params.items()}
    params["signature"] = _sha1_signature(method, path, params, key)
    params["_nonce"] = base64.b64encode(nonce).decode()
    return params, key


def decrypt_response(key: bytes, body: str | bytes) -> bytes:
    return RC4(key).crypt(base64.b64decode(body))
