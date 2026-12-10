"""Carga de la integración: entidades generadas desde la especificación de hlc7."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.xiaomi_cloud_camera.api import MiotSpec, XiaomiAuthError, XiaomiDevice
from custom_components.xiaomi_cloud_camera.camera import expiration_to_ttl, parse_action_out
from custom_components.xiaomi_cloud_camera.const import CONF_CREDENTIALS, DOMAIN

CAMERA = XiaomiDevice(
    did="111",
    name="Tienda",
    model="isa.camera.hlc7",
    online=True,
    spec_type="urn:miot-spec-v2:device:camera:0000A01C:isa-hlc7:2",
    firmware="4.5.6_0280",
)
CLIENT = "custom_components.xiaomi_cloud_camera.XiaomiCloudClient"
SPEC = "custom_components.xiaomi_cloud_camera.MiotSpecClient"


def make_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="1-de",
        data={
            "username": "u",
            "region": "de",
            CONF_CREDENTIALS: {
                "user_id": "1",
                "pass_token": "P",
                "ssecurity": "U1M=",
                "service_token": "S",
            },
        },
        options={"stream_mode": "none"},
    )
    entry.add_to_hass(hass)
    return entry


async def test_setup_creates_entities(hass: HomeAssistant, hlc7_spec_dict) -> None:
    entry = make_entry(hass)
    with patch(CLIENT) as client_cls, patch(SPEC) as spec_cls:
        client = client_cls.return_value
        client.get_cameras = AsyncMock(return_value=[CAMERA])
        client.get_properties = AsyncMock(
            return_value=[
                {"did": "111", "siid": 2, "piid": 1, "code": 0, "value": True},
                {"did": "111", "siid": 2, "piid": 3, "code": 0, "value": 2},
                {"did": "111", "siid": 5, "piid": 3, "code": 0, "value": 1},
                {"did": "111", "siid": 4, "piid": 1, "code": 0, "value": 0},
            ]
        )
        client.set_property = AsyncMock(return_value={"code": 0})
        spec_cls.return_value.get_spec_dict = AsyncMock(return_value=hlc7_spec_dict)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.LOADED
        registry = er.async_get(hass)
        entities = er.async_entries_for_config_entry(registry, entry.entry_id)
        domains = {e.domain for e in entities}
        assert {"camera", "switch", "select", "number", "sensor", "text", "button"} <= domains

        night = registry.async_get_entity_id("select", DOMAIN, "111-p-2-3")
        assert hass.states.get(night).state == "Auto"
        sens = registry.async_get_entity_id("select", DOMAIN, "111-p-5-3")
        assert hass.states.get(sens).state == "Low"
        sd = registry.async_get_entity_id("sensor", DOMAIN, "111-p-4-1")
        assert hass.states.get(sd).state == "SD-Nomal"

        await hass.services.async_call(
            "select", "select_option", {"entity_id": night, "option": "Off"}, blocking=True
        )
        client.set_property.assert_awaited_with("111", 2, 3, 0)
        assert hass.states.get(night).state == "Off"

        watermark = registry.async_get_entity_id("switch", DOMAIN, "111-p-2-4")
        await hass.services.async_call("switch", "turn_on", {"entity_id": watermark}, blocking=True)
        client.set_property.assert_awaited_with("111", 2, 4, True)

        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_setup_auth_error_starts_reauth(hass: HomeAssistant) -> None:
    entry = make_entry(hass)
    with patch(CLIENT) as client_cls, patch(SPEC):
        client_cls.return_value.get_cameras = AsyncMock(side_effect=XiaomiAuthError("x"))
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)


def test_parse_action_out(hlc7_spec_dict) -> None:
    spec = MiotSpec.from_dict(hlc7_spec_dict)
    action = spec.action("camera-stream-for-google-home", "start-hls-stream")
    assert parse_action_out(action, {"out": ["https://x/s.m3u8"]}) == {5: "https://x/s.m3u8"}
    assert parse_action_out(action, {"out": [{"piid": 5, "value": "u"}]}) == {5: "u"}


def test_expiration_to_ttl() -> None:
    assert expiration_to_ttl(3600, now=0) == 3590
    assert expiration_to_ttl(1_000_000_600_000, now=1_000_000_000) == 590
    assert expiration_to_ttl(1_000_000_600, now=1_000_000_000) == 590
    assert expiration_to_ttl(5, now=0) == 30
