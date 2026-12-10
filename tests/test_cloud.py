"""Cliente de la API en la nube con respuestas simuladas (cifradas como el servidor real)."""

from __future__ import annotations

import base64
import json
import re
from urllib.parse import parse_qs

import aiohttp
import pytest
from aioresponses import CallbackResult, aioresponses

from custom_components.xiaomi_cloud_camera.api import (
    XiaomiApiError,
    XiaomiAuthError,
    XiaomiCloudClient,
    XiaomiCredentials,
)
from custom_components.xiaomi_cloud_camera.api.cloud import aes_cbc_decrypt, api_base, host_for
from custom_components.xiaomi_cloud_camera.api.crypto import RC4, signed_nonce

SSECURITY = base64.b64encode(b"0123456789abcdef").decode()
CREDS = XiaomiCredentials("1", "PT", SSECURITY, "ST", "C1")
BASE = "https://de.api.io.mi.com/app"


def server(handler):
    """Simula el servidor: descifra la petición y cifra la respuesta con la misma clave."""

    def callback(url, **kwargs):
        form = kwargs.get("data") or kwargs.get("params") or {}
        nonce = base64.b64decode(form["_nonce"])
        key = signed_nonce(SSECURITY, nonce)
        data = json.loads(RC4(key).crypt(base64.b64decode(form["data"])))
        status, payload = handler(str(url), data, kwargs)
        body = base64.b64encode(RC4(key).crypt(json.dumps(payload).encode())).decode()
        return CallbackResult(status=status, body=body)

    return callback


@pytest.fixture
async def session():
    async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as s:
        yield s


def test_hosts() -> None:
    assert api_base("cn") == "https://api.io.mi.com/app"
    assert api_base("de") == BASE
    assert (
        host_for("cn", "business.smartcamera.api.io.mi.com") == "business.smartcamera.api.io.mi.com"
    )
    assert host_for("sg", "x.mi.com") == "sg.x.mi.com"


def test_invalid_region(session) -> None:
    with pytest.raises(ValueError):
        XiaomiCloudClient(session, CREDS, "xx")


async def test_get_cameras(session) -> None:
    devices = {
        "list": [
            {
                "did": "111",
                "name": "Tienda",
                "model": "isa.camera.hlc7",
                "isOnline": True,
                "spec_type": "urn:miot-spec-v2:device:camera:0000A01C:isa-hlc7:2",
                "extra": {"fw_version": "4.5.6_0280"},
                "token": "SECRET",
            },
            {"did": "222", "name": "Lámpara", "model": "yeelink.light.ceiling1", "isOnline": False},
        ]
    }
    seen = {}

    def handler(url, data, kwargs):
        seen["cookie"] = kwargs["headers"]["Cookie"]
        return 200, {"code": 0, "message": "ok", "result": devices}

    with aioresponses() as m:
        m.post(f"{BASE}/home/device_list", callback=server(handler))
        cameras = await XiaomiCloudClient(session, CREDS, "de").get_cameras()

    assert [c.did for c in cameras] == ["111"]
    cam = cameras[0]
    assert cam.firmware == "4.5.6_0280"
    assert cam.online is True
    assert "serviceToken=ST" in seen["cookie"]


async def test_get_properties_batches(session) -> None:
    calls = []

    def handler(url, data, kwargs):
        calls.append(len(data["params"]))
        return 200, {"code": 0, "result": [dict(p, code=0, value=1) for p in data["params"]]}

    params = [{"did": "1", "siid": 2, "piid": i} for i in range(150)]
    with aioresponses() as m:
        m.post(f"{BASE}/miotspec/prop/get", callback=server(handler), repeat=True)
        result = await XiaomiCloudClient(session, CREDS, "de").get_properties(params)
    assert calls == [100, 50]
    assert len(result) == 150


async def test_set_property_error(session) -> None:
    def handler(url, data, kwargs):
        assert data["params"][0] == {"did": "1", "siid": 2, "piid": 3, "value": 2}
        return 200, {"code": 0, "result": [{"did": "1", "siid": 2, "piid": 3, "code": -4004}]}

    with aioresponses() as m:
        m.post(f"{BASE}/miotspec/prop/set", callback=server(handler))
        with pytest.raises(XiaomiApiError):
            await XiaomiCloudClient(session, CREDS, "de").set_property("1", 2, 3, 2)


async def test_call_action(session) -> None:
    def handler(url, data, kwargs):
        assert data["params"] == {"did": "1", "siid": 8, "aiid": 1, "in": [1]}
        return 200, {"code": 0, "result": {"code": 0, "out": ["rtsps://example/stream", 3600]}}

    with aioresponses() as m:
        m.post(f"{BASE}/miotspec/action", callback=server(handler))
        res = await XiaomiCloudClient(session, CREDS, "de").call_action("1", 8, 1, [1])
    assert res["out"][0] == "rtsps://example/stream"


async def test_session_refresh_on_expired_token(session) -> None:
    saved = []

    def expired(url, data, kwargs):
        return 200, {"code": 3, "message": "auth err"}

    def ok(url, data, kwargs):
        assert "serviceToken=NEW" in kwargs["headers"]["Cookie"]
        return 200, {"code": 0, "result": {"list": []}}

    login = re.compile(r"^https://account\.xiaomi\.com/pass/serviceLogin\?.*$")
    with aioresponses() as m:
        m.post(f"{BASE}/home/device_list", callback=server(expired))
        m.get(
            login,
            body='&&&START&&&{"code":0,"ssecurity":"'
            + SSECURITY
            + '","location":"https://sts.api.io.mi.com/sts"}',
        )
        m.get("https://sts.api.io.mi.com/sts", headers={"Set-Cookie": "serviceToken=NEW; Path=/"})
        m.post(f"{BASE}/home/device_list", callback=server(ok))
        client = XiaomiCloudClient(session, CREDS, "de", on_credentials_updated=saved.append)
        assert await client.get_devices() == []
    assert saved[0].service_token == "NEW"


async def test_session_refresh_fails_raises_auth_error(session) -> None:
    login = re.compile(r"^https://account\.xiaomi\.com/pass/serviceLogin\?.*$")
    with aioresponses() as m:
        m.post(f"{BASE}/home/device_list", status=401)
        m.get(login, body='&&&START&&&{"code":70016}')
        with pytest.raises(XiaomiAuthError):
            await XiaomiCloudClient(session, CREDS, "de").get_devices()


async def test_get_last_event_uses_get_and_regional_host(session) -> None:
    def handler(url, data, kwargs):
        assert data["did"] == "1" and data["limit"] == 1
        return 200, {
            "code": 0,
            "data": {"thirdPartPlayUnits": [{"fileId": "F", "imgStoreId": "I"}]},
        }

    url = re.compile(
        r"^https://de\.business\.smartcamera\.api\.io\.mi\.com/common/app/get/eventlist.*$"
    )
    with aioresponses() as m:
        m.get(url, callback=server(handler))
        event = await XiaomiCloudClient(session, CREDS, "de").get_last_event("1", "isa.camera.hlc7")
    assert event == {"fileId": "F", "imgStoreId": "I"}


async def test_get_event_image_decrypts(session) -> None:
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key = base64.b64decode(SSECURITY)[:16]

    def handler(url, **kwargs):
        query = parse_qs(str(url).split("?", 1)[1])
        nonce = base64.b64decode(query["_nonce"][0])
        rc4 = signed_nonce(SSECURITY, nonce)
        data = json.loads(RC4(rc4).crypt(base64.b64decode(query["data"][0])))
        iv = base64.b64decode(data["segmentIv"])
        padder = padding.PKCS7(128).padder()
        plain = padder.update(b"\xff\xd8JPEGDATA") + padder.finalize()
        enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        return CallbackResult(status=200, body=enc.update(plain) + enc.finalize())

    url = re.compile(
        r"^https://de\.processor\.smartcamera\.api\.io\.mi\.com/miot/camera/app/v1/img.*$"
    )
    with aioresponses() as m:
        m.get(url, callback=handler)
        image = await XiaomiCloudClient(session, CREDS, "de").get_event_image(
            "1", {"fileId": "F", "imgStoreId": "I"}
        )
    assert image == b"\xff\xd8JPEGDATA"


def test_aes_rejects_bad_length() -> None:
    assert aes_cbc_decrypt(b"0" * 16, b"0" * 16, b"abc") is None
