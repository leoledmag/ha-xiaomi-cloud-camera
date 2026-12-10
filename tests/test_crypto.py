"""Firma y cifrado RC4 de la API de Xiaomi."""

from __future__ import annotations

import base64
import hashlib
import json

from cryptography.hazmat.decrepit.ciphers.algorithms import ARC4
from cryptography.hazmat.primitives.ciphers import Cipher

from custom_components.xiaomi_cloud_camera.api import crypto

SSECURITY = base64.b64encode(b"0123456789abcdef").decode()


def _reference_rc4(key: bytes, data: bytes) -> bytes:
    enc = Cipher(ARC4(key), mode=None).encryptor()
    enc.update(bytes(1024))
    return enc.update(data)


def test_rc4_matches_reference_with_1024_drop() -> None:
    key = hashlib.sha256(b"key").digest()
    data = b"hello xiaomi" * 10
    assert crypto.RC4(key).crypt(data) == _reference_rc4(key, data)


def test_signed_nonce() -> None:
    nonce = bytes(range(12))
    expected = hashlib.sha256(base64.b64decode(SSECURITY) + nonce).digest()
    assert crypto.signed_nonce(SSECURITY, nonce) == expected


def test_nonce_has_minutes_suffix() -> None:
    nonce = crypto.gen_nonce(now=120 * 60)
    assert len(nonce) == 12
    assert int.from_bytes(nonce[8:], "big") == 120


def test_api_path_strips_app_prefix() -> None:
    assert crypto.api_path("https://de.api.io.mi.com/app/home/device_list") == "/home/device_list"
    assert crypto.api_path("https://x.com/common/app/get/eventlist") == "/common/app/get/eventlist"


def test_encrypt_params_roundtrip_and_signature() -> None:
    url = "https://de.api.io.mi.com/app/miotspec/prop/get"
    data = {"params": [{"did": "1", "siid": 2, "piid": 1}]}
    params, key = crypto.encrypt_params("POST", url, data, SSECURITY)

    nonce = base64.b64decode(params["_nonce"])
    assert key == crypto.signed_nonce(SSECURITY, nonce)

    plain = json.loads(_reference_rc4(key, base64.b64decode(params["data"])))
    assert plain == data
    rc4_hash = _reference_rc4(key, base64.b64decode(params["rc4_hash__"])).decode()

    # Firma de referencia (fórmula de go2rtc genSignature64).
    def sig(d: str, h: str | None) -> str:
        s = f"POST&/miotspec/prop/get&data={d}"
        if h is not None:
            s += f"&rc4_hash__={h}"
        s += "&" + base64.b64encode(key).decode()
        return base64.b64encode(hashlib.sha1(s.encode()).digest()).decode()

    assert rc4_hash == sig(json.dumps(data, separators=(",", ":")), None)
    assert params["signature"] == sig(params["data"], params["rc4_hash__"])


def test_decrypt_response() -> None:
    key = hashlib.sha256(b"k").digest()
    body = base64.b64encode(_reference_rc4(key, b'{"code":0}'))
    assert crypto.decrypt_response(key, body) == b'{"code":0}'
