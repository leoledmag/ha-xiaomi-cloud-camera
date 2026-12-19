"""Diagnósticos con datos sensibles enmascarados."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from . import XiaomiCameraConfigEntry
from .const import CONF_CREDENTIALS

TO_REDACT = {
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_CREDENTIALS,
    "token",
    "mac",
    "localip",
    "ssid",
    "bssid",
    "ip",
    "uid",
    "owner",
    "p2p_id",
    "stream_address",
    "stream_url",
    "longitude",
    "latitude",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: XiaomiCameraConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    cameras = {
        f"camera_{i}": {
            "model": cam.device.model,
            "online": cam.device.online,
            "firmware": cam.device.firmware,
            "spec": cam.spec.urn if cam.spec else None,
            "props": cam.props,
            "device": async_redact_data(cam.device.raw, TO_REDACT),
        }
        for i, cam in enumerate(coordinator.cameras.values())
    }
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "cameras": cameras,
    }
