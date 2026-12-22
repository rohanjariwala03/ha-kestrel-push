"""Config flow: Kestrel's relay, or your own Apple team's push key (.p8) and the app it sends to."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig

from . import pro
from .apns import check_key
from .const import (
    CONF_BUNDLE_ID,
    CONF_KEY,
    CONF_KEY_ID,
    CONF_RELAY,
    CONF_SANDBOX,
    CONF_TEAM_ID,
    DEFAULT_BUNDLE_ID,
    DOMAIN,
)


class SmartHomePushConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry: the relay, or the key and the app's bundle id."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ProOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The relay for the App Store app; a key of your own for an app you build yourself."""
        return self.async_show_menu(step_id="user", menu_options=["relay", "own_key"])

    async def async_step_relay(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Nothing to ask: the relay holds Kestrel's key."""
        return self.async_create_entry(title="Kestrel", data={CONF_RELAY: True})

    async def async_step_own_key(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_KEY].strip()
            try:
                check_key(key)
            except Exception:  # noqa: BLE001 - PyJWT/cryptography raise several kinds for a bad key
                errors[CONF_KEY] = "bad_key"
            else:
                return self.async_create_entry(title="Kestrel", data={**user_input, CONF_KEY: key})
        return self.async_show_form(
            step_id="own_key",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_TEAM_ID): vol.All(str, vol.Match(r"^[A-Z0-9]{10}$")),
                    vol.Required(CONF_KEY_ID): vol.All(str, vol.Match(r"^[A-Z0-9]{10}$")),
                    vol.Required(CONF_KEY): TextSelector(TextSelectorConfig(multiline=True)),
                    vol.Required(CONF_BUNDLE_ID, default=DEFAULT_BUNDLE_ID): str,
                    vol.Required(CONF_SANDBOX, default=True): bool,
                }
            ),
            errors=errors,
        )


class ProOptionsFlow(OptionsFlow):
    """Configure: the Kestrel Pro license key (empty takes it off)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input.get(pro.CONF_PRO_KEY, "").strip()
            if not key:
                return self.async_create_entry(data={})
            ok = await pro.verify(self.hass, key, True)
            if ok:
                return self.async_create_entry(data={pro.CONF_PRO_KEY: key, pro.PRO_OK: True})
            errors[pro.CONF_PRO_KEY] = "cannot_connect" if ok is None else "bad_pro_key"
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {vol.Optional(pro.CONF_PRO_KEY, default=self.config_entry.options.get(pro.CONF_PRO_KEY, "")): str}
            ),
            errors=errors,
            description_placeholders={"buy_url": pro.BUY_URL},
        )
