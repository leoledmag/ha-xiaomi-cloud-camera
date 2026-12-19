"""Integración Xiaomi Cloud Camera (no oficial)."""

from __future__ import annotations

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import (
    async_create_clientsession,
    async_get_clientsession,
)

from .api import MiotSpecClient, XiaomiCloudClient, XiaomiCredentials
from .const import CONF_CREDENTIALS, CONF_REGION, PLATFORMS
from .coordinator import XiaomiCameraCoordinator

type XiaomiCameraConfigEntry = ConfigEntry[XiaomiCameraCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: XiaomiCameraConfigEntry) -> bool:
    session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())

    async def _save_credentials(creds: XiaomiCredentials) -> None:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_CREDENTIALS: creds.as_dict()}
        )

    client = XiaomiCloudClient(
        session,
        XiaomiCredentials.from_dict(entry.data[CONF_CREDENTIALS]),
        entry.data[CONF_REGION],
        on_credentials_updated=_save_credentials,
    )
    coordinator = XiaomiCameraCoordinator(
        hass, entry, client, MiotSpecClient(async_get_clientsession(hass))
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    options_snapshot = dict(entry.options)

    async def _async_options_updated(hass: HomeAssistant, entry: XiaomiCameraConfigEntry) -> None:
        # Las credenciales renovadas también disparan este listener: solo se recarga
        # cuando cambian las opciones.
        if dict(entry.options) != options_snapshot:
            await hass.config_entries.async_reload(entry.entry_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: XiaomiCameraConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
