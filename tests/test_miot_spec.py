"""Parseo de la especificación MIoT de isa.camera.hlc7 (fixture real de miot-spec.org)."""

from __future__ import annotations

import re

import aiohttp
from aioresponses import aioresponses

from custom_components.xiaomi_cloud_camera.api import MiotSpec, MiotSpecClient


def by_key(spec: MiotSpec) -> dict:
    return {p.key: p for p in spec.entity_properties()}


def test_parse_hlc7(hlc7_spec_dict) -> None:
    spec = MiotSpec.from_dict(hlc7_spec_dict)
    assert spec.urn == "urn:miot-spec-v2:device:camera:0000A01C:isa-hlc7:2"
    props = by_key(spec)

    assert props["2.1"].name == "on" and props["2.1"].platform == "switch"
    assert props["2.3"].name == "night-shot" and props["2.3"].platform == "select"
    assert props["2.3"].options == {0: "Off", 1: "On", 2: "Auto"}
    assert props["2.4"].name == "time-watermark" and props["2.4"].platform == "switch"
    assert props["2.7"].name == "recording-mode" and props["2.7"].platform == "select"
    assert props["5.1"].platform == "switch"  # detección de movimiento
    assert props["5.2"].platform == "number" and props["5.2"].unit == "minutes"
    assert props["5.3"].name == "detection-sensitivity" and props["5.3"].platform == "select"
    assert props["5.4"].platform == "text"  # hora de inicio
    assert props["4.1"].platform == "sensor"  # estado de la tarjeta SD
    assert props["6.9"].platform == "binary_sensor"


def test_ignored_services_and_write_only(hlc7_spec_dict) -> None:
    spec = MiotSpec.from_dict(hlc7_spec_dict)
    services = {p.service_name for p in spec.entity_properties()}
    assert "device-information" not in services
    assert "camera-stream-for-amazon-alexa" not in services
    assert "camera-stream-for-google-home" not in services
    props = by_key(spec)
    assert "6.5" not in props  # hl-set-custom-voice: solo escritura


def test_actions(hlc7_spec_dict) -> None:
    spec = MiotSpec.from_dict(hlc7_spec_dict)
    names = {a.name for a in spec.entity_actions()}
    assert "format" not in names  # nunca se expone formatear la SD
    assert "restart-device" in names
    assert "start-rtsp-stream" not in names
    rtsp = spec.action("camera-stream-for-amazon-alexa", "start-rtsp-stream")
    assert rtsp and rtsp.in_params == [2] and rtsp.out_params == [6]
    hls = spec.action("camera-stream-for-google-home", "start-hls-stream")
    assert hls and hls.out_params == [5]


def test_coerce(hlc7_spec_dict) -> None:
    props = by_key(MiotSpec.from_dict(hlc7_spec_dict))
    assert props["2.1"].coerce(1) is True
    assert props["5.2"].coerce(5.0) == 5 and isinstance(props["5.2"].coerce(5.0), int)
    assert props["5.4"].coerce("08:00:00") == "08:00:00"


def test_duplicate_option_labels() -> None:
    spec = MiotSpec.from_dict(
        {
            "type": "urn:x",
            "services": [
                {
                    "iid": 2,
                    "type": "urn:miot-spec-v2:service:s:1",
                    "properties": [
                        {
                            "iid": 1,
                            "type": "urn:miot-spec-v2:property:mode:1",
                            "format": "uint8",
                            "access": ["read", "write"],
                            "value-list": [
                                {"value": 0, "description": "A"},
                                {"value": 1, "description": "A"},
                            ],
                        }
                    ],
                }
            ],
        }
    )
    assert spec.entity_properties()[0].options == {0: "A", 1: "A (1)"}


async def test_spec_client_find_urn_prefers_released_latest() -> None:
    index = {
        "instances": [
            {"model": "isa.camera.hlc7", "status": "released", "version": 1, "type": "urn:v1"},
            {"model": "isa.camera.hlc7", "status": "released", "version": 2, "type": "urn:v2"},
            {"model": "isa.camera.hlc7", "status": "debug", "version": 3, "type": "urn:v3"},
            {"model": "other", "status": "released", "version": 9, "type": "urn:other"},
        ]
    }
    async with aiohttp.ClientSession() as session:
        with aioresponses() as m:
            m.get("https://miot-spec.org/miot-spec-v2/instances?status=all", payload=index)
            assert await MiotSpecClient(session).find_urn("isa.camera.hlc7") == "urn:v2"


async def test_spec_client_fallback_host(hlc7_spec_dict) -> None:
    async with aiohttp.ClientSession() as session:
        with aioresponses() as m:
            m.get(re.compile(r"^https://miot-spec\.org/.*$"), status=500)
            m.get(re.compile(r"^https://spec\.miot-spec\.com/.*$"), payload=hlc7_spec_dict)
            data = await MiotSpecClient(session).get_spec_dict("urn:x")
    assert data["type"].endswith("isa-hlc7:2")
