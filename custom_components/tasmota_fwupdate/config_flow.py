"""Config flow for Tasmota."""

from __future__ import annotations

from typing import Any

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol  # type: ignore[no-redef]
from homeassistant.components.mqtt import valid_subscribe_topic
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.helpers.service_info.mqtt import MqttServiceInfo

from .config_flow_base import (
    BaseConfigFlow,
    BaseOptionsFlow,
    build_text_selector,
)
from .const import CONF_DISCOVERY_PREFIX, DEFAULT_PREFIX, DOMAIN


class FlowHandler(BaseConfigFlow, domain=DOMAIN):  # type: ignore
    """Handle a config flow."""

    PRIVACY_STEP_ENABLED = False

    VERSION = 1

    def __init__(self) -> None:
        """Initialize flow."""
        self._prefix = DEFAULT_PREFIX

    async def async_step_mqtt(
        self, discovery_info: MqttServiceInfo
    ) -> ConfigFlowResult:
        """Handle a flow initialized by MQTT discovery."""
        if self._async_in_progress() or self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        await self.async_set_unique_id(DOMAIN)

        # Validate the message, abort if it fails
        if not discovery_info.topic.endswith("/config"):
            # Not a Tasmota discovery message
            return self.async_abort(reason="invalid_discovery_info")
        if not discovery_info.payload:
            # Empty payload, the Tasmota is not configured for native discovery
            return self.async_abort(reason="invalid_discovery_info")

        # "tasmota/discovery/#" is hardcoded in Tasmota's manifest
        assert discovery_info.subscribed_topic == "tasmota/discovery/#"
        self._prefix = "tasmota/discovery"

        return await self.async_step_confirm()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a flow initialized by the user."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if self.show_advanced_options:
            return await self.async_step_config()
        return await self.async_step_confirm()

    async def async_step_config(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the setup."""
        errors = {}
        data = {CONF_DISCOVERY_PREFIX: self._prefix}

        if user_input is not None:
            bad_prefix = False
            prefix = user_input[CONF_DISCOVERY_PREFIX]
            prefix = prefix.removesuffix("/#")
            try:
                valid_subscribe_topic(f"{prefix}/#")
            except vol.Invalid:
                errors["base"] = "invalid_discovery_topic"
                bad_prefix = True
            else:
                data[CONF_DISCOVERY_PREFIX] = prefix
            if not bad_prefix:
                return await self.async_finish_with_privacy(
                    title="Tasmota Firmware Update", data=data
                )

        fields = {}
        fields[vol.Optional(CONF_DISCOVERY_PREFIX, default=self._prefix)] = str

        return self.async_show_form(
            step_id="config", data_schema=vol.Schema(fields), errors=errors
        )

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the setup."""

        data = {CONF_DISCOVERY_PREFIX: self._prefix}

        if user_input is not None:
            return await self.async_finish_with_privacy(
                title="Tasmota Firmware Update", data=data
            )

        return self.async_show_form(step_id="confirm")

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure Tasmota MQTT discovery prefix."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            prefix = str(
                user_input.get(CONF_DISCOVERY_PREFIX, DEFAULT_PREFIX)
            ).removesuffix("/#")
            try:
                valid_subscribe_topic(f"{prefix}/#")
            except vol.Invalid:
                errors["base"] = "invalid_discovery_topic"
            else:
                return await self.async_reconfigure_entry(
                    {CONF_DISCOVERY_PREFIX: prefix}
                )
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_DISCOVERY_PREFIX,
                    default=entry.data.get(CONF_DISCOVERY_PREFIX, DEFAULT_PREFIX),
                ): build_text_selector()
            }
        )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )

    @staticmethod
    def async_get_options_flow(config_entry: Any) -> BaseOptionsFlow:
        """Return options flow."""
        return TasmotaOptionsFlow()


class TasmotaOptionsFlow(BaseOptionsFlow):
    """Options flow for Tasmota Firmware Update."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Update discovery prefix or runtime tuning."""
        errors: dict[str, str] = {}
        if user_input is not None:
            prefix = str(
                user_input.get(CONF_DISCOVERY_PREFIX, DEFAULT_PREFIX)
            ).removesuffix("/#")
            try:
                valid_subscribe_topic(f"{prefix}/#")
            except vol.Invalid:
                errors["base"] = "invalid_discovery_topic"
            else:
                user_input[CONF_DISCOVERY_PREFIX] = prefix
                return self.async_save_options(user_input)
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_DISCOVERY_PREFIX,
                    default=self.get_option(CONF_DISCOVERY_PREFIX, DEFAULT_PREFIX),
                ): build_text_selector()
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
