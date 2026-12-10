"""Config flow: login con cuenta Xiaomi (captcha y verificación en dos pasos) y opciones."""

from __future__ import annotations

import base64
import logging
from collections.abc import Mapping
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .api import (
    REGIONS,
    XiaomiAuth,
    XiaomiAuthError,
    XiaomiCaptchaRequired,
    XiaomiCloudError,
    XiaomiConnectionError,
    XiaomiCredentials,
    XiaomiVerificationRequired,
    mask,
)
from .const import (
    CONF_CREDENTIALS,
    CONF_QUALITY,
    CONF_REGION,
    CONF_SCAN_INTERVAL,
    CONF_STREAM_MODE,
    CONF_STREAMER_URL,
    DEFAULT_QUALITY,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_STREAMER_URL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    QUALITIES,
    STREAM_AUTO,
    STREAM_MODES,
)

_LOGGER = logging.getLogger(__name__)


def _region_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=REGIONS, mode=SelectSelectorMode.DROPDOWN, translation_key="region"
        )
    )


class XiaomiCloudCameraConfigFlow(ConfigFlow, domain=DOMAIN):
    """Flujo de configuración."""

    VERSION = 1

    def __init__(self) -> None:
        self._auth: XiaomiAuth | None = None
        self._session: aiohttp.ClientSession | None = None
        self._username: str = ""
        self._region: str = "de"
        self._captcha_image: str = ""
        self._verify_target: str = ""
        self._verify_method: str = ""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return XiaomiCloudCameraOptionsFlow()

    def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            # Sesión propia sin cookie jar: las cookies de login se gestionan a mano.
            self._session = async_create_clientsession(
                self.hass, cookie_jar=aiohttp.DummyCookieJar()
            )
        return self._session

    async def _run(self, coro) -> tuple[ConfigFlowResult | None, dict[str, str]]:
        """Ejecuta un paso del login: devuelve el siguiente paso del flujo o los errores."""
        try:
            creds: XiaomiCredentials = await coro
        except XiaomiCaptchaRequired as err:
            self._captcha_image = base64.b64encode(err.image).decode()
            return await self.async_step_captcha(), {}
        except XiaomiVerificationRequired as err:
            self._verify_target = err.target
            self._verify_method = err.method
            return await self.async_step_verify(), {}
        except XiaomiAuthError:
            return None, {"base": "invalid_auth"}
        except XiaomiConnectionError:
            return None, {"base": "cannot_connect"}
        except XiaomiCloudError as err:
            _LOGGER.warning("Login de Xiaomi rechazado: %s", err)
            return None, {"base": "login_failed"}
        return await self._finish(creds), {}

    async def _finish(self, creds: XiaomiCredentials) -> ConfigFlowResult:
        await self.async_set_unique_id(f"{creds.user_id}-{self._region}")
        data = {
            CONF_USERNAME: self._username,
            CONF_REGION: self._region,
            CONF_CREDENTIALS: creds.as_dict(),
        }
        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data)
        self._abort_if_unique_id_configured()
        _LOGGER.debug("Cuenta de Xiaomi añadida (userId=%s)", mask(creds.user_id))
        return self.async_create_entry(
            title=f"{self._username} ({self._region})",
            data=data,
            options={CONF_STREAM_MODE: STREAM_AUTO, CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL},
        )

    # ------------------------------------------------------------------ pasos

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._username = user_input[CONF_USERNAME].strip()
            self._region = user_input[CONF_REGION]
            self._auth = XiaomiAuth(self._get_session())
            result, errors = await self._run(
                self._auth.login(self._username, user_input[CONF_PASSWORD])
            )
            if result is not None:
                return result

        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME, default=self._username): str,
                vol.Required(CONF_PASSWORD): TextSelector({"type": "password"}),
                vol.Required(CONF_REGION, default=self._region): _region_selector(),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_captcha(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._auth is not None:
            result, errors = await self._run(self._auth.submit_captcha(user_input["captcha"]))
            if result is not None:
                return result
        return self.async_show_form(
            step_id="captcha",
            data_schema=vol.Schema({vol.Required("captcha"): str}),
            errors=errors,
            description_placeholders={
                "captcha_img": f'<img src="data:image/jpeg;base64,{self._captcha_image}"/>'
            },
        )

    async def async_step_verify(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._auth is not None:
            result, errors = await self._run(self._auth.submit_verification(user_input["code"]))
            if result is not None:
                return result
        return self.async_show_form(
            step_id="verify",
            data_schema=vol.Schema({vol.Required("code"): str}),
            errors=errors,
            description_placeholders={
                "method": self._verify_method,
                "target": self._verify_target,
            },
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        self._username = entry_data.get(CONF_USERNAME, "")
        self._region = entry_data.get(CONF_REGION, "de")
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._auth = XiaomiAuth(self._get_session())
            result, errors = await self._run(
                self._auth.login(self._username, user_input[CONF_PASSWORD])
            )
            if result is not None:
                return result
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {vol.Required(CONF_PASSWORD): TextSelector({"type": "password"})}
            ),
            errors=errors,
            description_placeholders={"username": self._username},
        )


class XiaomiCloudCameraOptionsFlow(OptionsFlow):
    """Opciones: intervalo de sondeo y modo de streaming."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_SCAN_INTERVAL] = int(user_input[CONF_SCAN_INTERVAL])
            return self.async_create_entry(data=user_input)

        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL, default=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=10,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_STREAM_MODE, default=opts.get(CONF_STREAM_MODE, STREAM_AUTO)
                ): SelectSelector(
                    SelectSelectorConfig(options=STREAM_MODES, translation_key="stream_mode")
                ),
                vol.Required(
                    CONF_STREAMER_URL, default=opts.get(CONF_STREAMER_URL, DEFAULT_STREAMER_URL)
                ): str,
                vol.Required(
                    CONF_QUALITY, default=opts.get(CONF_QUALITY, DEFAULT_QUALITY)
                ): SelectSelector(
                    SelectSelectorConfig(options=QUALITIES, translation_key="quality")
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
