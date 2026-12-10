"""Protocolo MISS de Xiaomi sobre CS2: autenticación, inicio del vídeo y paquetes de medios.

Port a Python de ``streamer/pkg/miss`` (adaptado de go2rtc, MIT, Copyright (c) 2022 Alexey Khit).
Cifrado: clave compartida NaCl ``box`` (X25519 + HSalsa20) y ChaCha20 con nonce de 8 bytes.
"""

from __future__ import annotations

import json
import os
import struct
from dataclasses import dataclass
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms

from .cs2 import DID, Cs2Connection, Cs2Error, InitString

CODEC_H264 = 4
CODEC_H265 = 5
CODEC_PCMA = 1027
VIDEO_CODECS = (CODEC_H264, CODEC_H265)

VENDOR_CS2 = 4
VENDOR_NAMES = {1: "TUTK", 3: "Agora", 4: "CS2", 6: "MTP"}

_CMD_AUTH_REQ = 0x100
_CMD_VIDEO_START = 0x102
_CMD_VIDEO_STOP = 0x103
_CMD_ENCODED = 0x1001
_HDR_SIZE = 32


class MissError(Exception):
    """Error del protocolo MISS o de la conexión con la cámara."""


class UnsupportedCamera(MissError):
    """La cámara usa un protocolo distinto de CS2."""


# ---------------------------------------------------------------- Cifrado


def _rotl(v: int, c: int) -> int:
    return ((v << c) & 0xFFFFFFFF) | (v >> (32 - c))


def hsalsa20(key: bytes, nonce: bytes = bytes(16)) -> bytes:
    c = struct.unpack("<4I", b"expand 32-byte k")
    k = struct.unpack("<8I", key)
    n = struct.unpack("<4I", nonce)
    x = [c[0], *k[:4], c[1], *n, c[2], *k[4:], c[3]]

    def qr(a: int, b: int, cc: int, d: int) -> None:
        x[b] ^= _rotl((x[a] + x[d]) & 0xFFFFFFFF, 7)
        x[cc] ^= _rotl((x[b] + x[a]) & 0xFFFFFFFF, 9)
        x[d] ^= _rotl((x[cc] + x[b]) & 0xFFFFFFFF, 13)
        x[a] ^= _rotl((x[d] + x[cc]) & 0xFFFFFFFF, 18)

    for _ in range(10):
        qr(0, 4, 8, 12)
        qr(5, 9, 13, 1)
        qr(10, 14, 2, 6)
        qr(15, 3, 7, 11)
        qr(0, 1, 2, 3)
        qr(5, 6, 7, 4)
        qr(10, 11, 8, 9)
        qr(15, 12, 13, 14)
    return struct.pack("<8I", x[0], x[5], x[10], x[15], x[6], x[7], x[8], x[9])


def generate_keypair() -> tuple[str, str]:
    """Par de claves X25519 (público, privado) en hexadecimal."""
    priv = X25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    raw = priv.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    return pub.hex(), raw.hex()


def shared_key(device_public_hex: str, client_private_hex: str) -> bytes:
    """Equivalente a ``box.Precompute`` de NaCl."""
    priv = X25519PrivateKey.from_private_bytes(bytes.fromhex(client_private_hex))
    secret = priv.exchange(X25519PublicKey.from_public_bytes(bytes.fromhex(device_public_hex)))
    return hsalsa20(secret)


def chacha20(data: bytes, nonce8: bytes, key: bytes) -> bytes:
    """ChaCha20 (IETF, contador 0) con el nonce de 8 bytes en las posiciones 4..12."""
    nonce16 = bytes(4) + bytes(4) + nonce8
    return Cipher(algorithms.ChaCha20(key, nonce16), mode=None).encryptor().update(data)


def encode(data: bytes, key: bytes) -> bytes:
    nonce = os.urandom(8)
    return nonce + chacha20(data, nonce, key)


def decode(data: bytes, key: bytes) -> bytes:
    return chacha20(data[8:], data[:8], key)


# ----------------------------------------------------------------- Sesión


@dataclass
class MediaPacket:
    codec: int
    sequence: int
    flags: int
    timestamp: int  # ms
    payload: bytes


@dataclass
class Vendor:
    vendor: int
    p2p_id: str
    init_string: str
    device_public: str
    sign: str

    @classmethod
    def from_result(cls, result: Any) -> Vendor:
        if not isinstance(result, dict) or not result.get("public_key") or not result.get("sign"):
            raise MissError("miss_get_vendor: respuesta sin public_key/sign")
        vendor = result.get("vendor") or {}
        params = vendor.get("vendor_params") or {}
        return cls(
            vendor=int(vendor.get("vendor") or 0),
            p2p_id=str(params.get("p2p_id") or ""),
            init_string=str(params.get("init_string") or ""),
            device_public=result["public_key"],
            sign=result["sign"],
        )


class MissSession:
    """Sesión de vídeo con una cámara. Usa :meth:`open`."""

    def __init__(self, conn: Cs2Connection, key: bytes) -> None:
        self.conn = conn
        self._key = key

    @classmethod
    async def open(
        cls,
        cloud: Any,
        did: str,
        quality: str = "sd",
        audio: bool = False,
        wait: float = 25,
    ) -> MissSession:
        """Pide a la nube cómo llegar a la cámara, conecta, autentica e inicia el vídeo.

        ``cloud`` es un :class:`XiaomiCloudClient` (se usa ``app_request``).
        """
        pub, priv = generate_keypair()
        result = await cloud.app_request(
            "/v2/device/miss_get_vendor",
            {"app_pubkey": pub, "did": did, "support_vendors": "TUTK_CS2_MTP"},
        )
        vendor = Vendor.from_result(result)
        if vendor.vendor != VENDOR_CS2:
            name = VENDOR_NAMES.get(vendor.vendor, str(vendor.vendor))
            raise UnsupportedCamera(f"la cámara usa el protocolo {name}; solo se soporta CS2")
        try:
            init = InitString.parse(vendor.init_string)
            p2p_did = DID.parse(vendor.p2p_id)
        except ValueError as err:
            raise MissError(f"datos de conexión no válidos: {err}") from err
        try:
            conn = await Cs2Connection.connect(p2p_did, init, wait)
        except Cs2Error as err:
            raise MissError(str(err)) from err
        session = cls(conn, shared_key(vendor.device_public, priv))
        try:
            await session._login(pub, vendor.sign)
            await session.start(quality, audio)
        except BaseException:
            session.close(stop=False)
            raise
        return session

    async def _login(self, client_public: str, sign: str) -> None:
        req = json.dumps(
            {"public_key": client_public, "sign": sign, "uuid": "", "support_encrypt": 0},
            separators=(",", ":"),
        )
        try:
            await self.conn.write_command(_CMD_AUTH_REQ, req.encode())
            _, data = await self.conn.read_command()
        except Cs2Error as err:
            raise MissError(f"autenticación: {err}") from err
        if b'"result":"success"' not in data:
            raise MissError("la cámara rechazó la autenticación")

    async def _write_encoded(self, data: bytes) -> None:
        try:
            await self.conn.write_command(_CMD_ENCODED, encode(data, self._key))
        except Cs2Error as err:
            raise MissError(str(err)) from err

    async def start(self, quality: str, audio: bool) -> None:
        q = {"sd": 1, "auto": 0}.get(quality, 2)
        body = json.dumps({"videoquality": q, "enableaudio": int(audio)}, separators=(",", ":"))
        await self._write_encoded(_CMD_VIDEO_START.to_bytes(4, "big") + body.encode())

    async def read_packet(self) -> MediaPacket:
        try:
            data = await self.conn.read_media()
        except Cs2Error as err:
            raise MissError(str(err)) from err
        if len(data) < _HDR_SIZE:
            raise MissError("paquete de medios demasiado corto")
        codec, seq, flags, ts = struct.unpack_from("<IIIQ", data, 4)
        return MediaPacket(codec, seq, flags, ts, decode(data[_HDR_SIZE:], self._key))

    def close(self, stop: bool = True) -> None:
        if stop and not self.conn.closed:
            stop_cmd = encode(_CMD_VIDEO_STOP.to_bytes(4, "big"), self._key)
            self.conn.send_command_nowait(_CMD_ENCODED, stop_cmd)
        self.conn.close()
