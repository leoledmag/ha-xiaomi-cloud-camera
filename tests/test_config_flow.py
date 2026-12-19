"""Config flow con un Home Assistant de pruebas."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.xiaomi_cloud_camera.api import (
    XiaomiAuthError,
    XiaomiCaptchaRequired,
    XiaomiConnectionError,
    XiaomiCredentials,
    XiaomiVerificationRequired,
)
from custom_components.xiaomi_cloud_camera.const import CONF_CREDENTIALS, DOMAIN

CREDS = XiaomiCredentials("123", "PT", "U1M=", "ST", "C")
USER_INPUT = {"username": "user@example.com", "password": "pw", "region": "de"}
AUTH = "custom_components.xiaomi_cloud_camera.config_flow.XiaomiAuth"
SETUP = "custom_components.xiaomi_cloud_camera.async_setup_entry"


async def test_user_flow_success(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    with patch(AUTH) as auth_cls, patch(SETUP, return_value=True):
        auth_cls.return_value.login = AsyncMock(return_value=CREDS)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "user@example.com (de)"
    assert result["data"]["region"] == "de"
    assert result["data"][CONF_CREDENTIALS]["service_token"] == "ST"
    assert "password" not in result["data"]
    assert result["result"].unique_id == "123-de"


async def test_user_flow_errors(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    for exc, error in (
        (XiaomiAuthError("x"), "invalid_auth"),
        (XiaomiConnectionError("x"), "cannot_connect"),
    ):
        with patch(AUTH) as auth_cls:
            auth_cls.return_value.login = AsyncMock(side_effect=exc)
            result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"base": error}


async def test_captcha_then_verification(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch(AUTH) as auth_cls, patch(SETUP, return_value=True):
        auth = auth_cls.return_value
        auth.login = AsyncMock(side_effect=XiaomiCaptchaRequired(b"img"))
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
        assert result["step_id"] == "captcha"
        assert "data:image/jpeg;base64,aW1n" in result["description_placeholders"]["captcha_img"]

        auth.submit_captcha = AsyncMock(side_effect=XiaomiVerificationRequired("email", "u***@x"))
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"captcha": "ab"}
        )
        assert result["step_id"] == "verify"
        assert result["description_placeholders"]["target"] == "u***@x"

        auth.submit_verification = AsyncMock(side_effect=XiaomiAuthError("bad"))
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "1"})
        assert result["errors"] == {"base": "invalid_auth"}

        auth.submit_verification = AsyncMock(return_value=CREDS)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "2"})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_already_configured(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id="123-de", data={}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch(AUTH) as auth_cls:
        auth_cls.return_value.login = AsyncMock(return_value=CREDS)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="123-de",
        data={"username": "user@example.com", "region": "de", CONF_CREDENTIALS: {}},
    )
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    with patch(AUTH) as auth_cls, patch(SETUP, return_value=True):
        auth_cls.return_value.login = AsyncMock(return_value=CREDS)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"password": "pw"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_CREDENTIALS]["pass_token"] == "PT"


async def test_options_flow(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="123-de", data={}, options={})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "scan_interval": 120,
            "stream_mode": "none",
            "streamer_url": "rtsp://x/{did}",
            "quality": "hd",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["scan_interval"] == 120
