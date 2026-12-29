"""Config flow for Homevolt Extra."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    DeviceSelector,
    DeviceSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    ENDPOINT_ERRORS,
    HomevoltExtraAuthError,
    HomevoltExtraClient,
    HomevoltExtraConnectionError,
    HomevoltExtraError,
)
from .const import (
    CONF_CORE_ENTRY_ID,
    CONF_ERRORS_INTERVAL,
    CONF_IGNORE_CONTAINS,
    CONF_IGNORE_EXACT,
    CONF_LINKED_DEVICE,
    CONF_LOGS_INTERVAL,
    CONF_NODES_INTERVAL,
    CONF_SCHEDULE_INTERVAL,
    CONF_STATUS_INTERVAL,
    CORE_DOMAIN,
    DEFAULT_ERRORS_INTERVAL,
    DEFAULT_IGNORE_CONTAINS,
    DEFAULT_IGNORE_EXACT,
    DEFAULT_LOGS_INTERVAL,
    DEFAULT_NODES_INTERVAL,
    DEFAULT_SCHEDULE_INTERVAL,
    DEFAULT_STATUS_INTERVAL,
    DEFAULT_USERNAME,
    DOMAIN,
)
from .coordinator import credentials_from_core
from .summaries import ParseError, normalize_host, parse_errors

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_USERNAME, default=DEFAULT_USERNAME): str,
        vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR,
    }
)
REAUTH_SCHEMA = vol.Schema({vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR})


async def _async_validate(hass: HomeAssistant, data: Mapping[str, str]) -> str | None:
    """Try the API. Return an error key or None."""
    client = HomevoltExtraClient(
        async_get_clientsession(hass),
        data[CONF_HOST],
        data.get(CONF_USERNAME, DEFAULT_USERNAME),
        data.get(CONF_PASSWORD) or None,
    )
    try:
        parse_errors(await client.async_get_json(ENDPOINT_ERRORS))
    except HomevoltExtraAuthError:
        return "invalid_auth"
    except HomevoltExtraConnectionError:
        return "cannot_connect"
    except (HomevoltExtraError, ParseError):
        return "unexpected_response"
    except Exception:
        _LOGGER.exception("Unexpected error while validating Homevolt Extra")
        return "unknown"
    return None


# Without Home Assistant installed, mypy sees ConfigFlow as Any.
class HomevoltExtraConfigFlow(ConfigFlow, domain=DOMAIN):  # type: ignore[call-arg]
    """Handle a config flow for Homevolt Extra."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Use the built-in Homevolt entry, or enter the host by hand."""
        if not self._core_entries():
            return await self.async_step_manual()
        return self.async_show_menu(step_id="user", menu_options=["link", "manual"])

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host, credentials or the link to the built-in entry."""
        if not self._core_entries():
            return await self.async_step_manual()
        return self.async_show_menu(
            step_id="reconfigure", menu_options=["link", "manual"]
        )

    async def async_step_link(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a built-in Homevolt entry and reuse its host and password."""
        errors: dict[str, str] = {}
        core_entries = self._core_entries()
        if user_input is not None:
            core = self.hass.config_entries.async_get_entry(
                user_input[CONF_CORE_ENTRY_ID]
            )
            if core is None or core.domain != CORE_DOMAIN:
                errors["base"] = "core_entry_missing"
            else:
                try:
                    creds = credentials_from_core(core)
                except (KeyError, ValueError):
                    errors["base"] = "invalid_host"
                else:
                    error = await _async_validate(
                        self.hass,
                        {
                            CONF_HOST: creds.host,
                            CONF_USERNAME: creds.username,
                            CONF_PASSWORD: creds.password or "",
                        },
                    )
                    if error is None:
                        return await self._async_finish(
                            creds.host, {CONF_CORE_ENTRY_ID: core.entry_id}
                        )
                    errors["base"] = error
        schema = vol.Schema(
            {
                vol.Required(CONF_CORE_ENTRY_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value=e.entry_id, label=e.title)
                            for e in core_entries
                        ],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        if len(core_entries) == 1:
            schema = self.add_suggested_values_to_schema(
                schema, {CONF_CORE_ENTRY_ID: core_entries[0].entry_id}
            )
        return self.async_show_form(step_id="link", data_schema=schema, errors=errors)

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for host and credentials."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                host = normalize_host(user_input[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            else:
                data = {
                    CONF_HOST: host,
                    CONF_USERNAME: user_input[CONF_USERNAME],
                    CONF_PASSWORD: user_input.get(CONF_PASSWORD, ""),
                }
                if (error := await _async_validate(self.hass, data)) is None:
                    return await self._async_finish(host, data)
                errors["base"] = error
        suggested: Mapping[str, Any] | None = user_input
        if suggested is None and self.source == SOURCE_RECONFIGURE:
            current = self._get_reconfigure_entry().data
            suggested = {
                CONF_HOST: current.get(CONF_HOST, ""),
                CONF_USERNAME: current.get(CONF_USERNAME, DEFAULT_USERNAME),
            }
        return self.async_show_form(
            step_id="manual",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, suggested),
            errors=errors,
        )

    async def _async_finish(
        self, host: str, data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Create the entry, or update it when reconfiguring."""
        if self.source == SOURCE_RECONFIGURE:
            entry = self._get_reconfigure_entry()
            # The host is the unique id; a new IP is the point of reconfiguring.
            # Refuse only a host that another entry already uses.
            if any(
                other.unique_id == host and other.entry_id != entry.entry_id
                for other in self._async_current_entries(include_ignore=False)
            ):
                return self.async_abort(reason="already_configured")
            return self.async_update_reload_and_abort(
                entry, data=dict(data), unique_id=host
            )
        await self.async_set_unique_id(host)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="Homevolt Extra", data=dict(data))

    @callback
    def _core_entries(self) -> list[ConfigEntry]:
        """Return entries of the built-in Homevolt integration."""
        return self.hass.config_entries.async_entries(CORE_DOMAIN)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start reauthentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new password."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            data = {**entry.data, CONF_PASSWORD: user_input.get(CONF_PASSWORD, "")}
            if (error := await _async_validate(self.hass, data)) is None:
                return self.async_update_reload_and_abort(entry, data=data)
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=REAUTH_SCHEMA, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return HomevoltExtraOptionsFlow()


def _options_schema() -> vol.Schema:
    minutes = NumberSelector(
        NumberSelectorConfig(
            min=1,
            max=1440,
            step=1,
            mode=NumberSelectorMode.BOX,
            unit_of_measurement="min",
        )
    )
    texts = TextSelector(TextSelectorConfig(multiple=True))
    return vol.Schema(
        {
            vol.Required(CONF_LOGS_INTERVAL): minutes,
            vol.Required(CONF_ERRORS_INTERVAL): minutes,
            vol.Required(CONF_SCHEDULE_INTERVAL): minutes,
            vol.Required(CONF_STATUS_INTERVAL): minutes,
            vol.Required(CONF_NODES_INTERVAL): minutes,
            vol.Optional(CONF_IGNORE_EXACT): texts,
            vol.Optional(CONF_IGNORE_CONTAINS): texts,
            vol.Optional(CONF_LINKED_DEVICE): DeviceSelector(
                DeviceSelectorConfig(integration=CORE_DOMAIN)
            ),
        }
    )


class HomevoltExtraOptionsFlow(OptionsFlowWithReload):
    """Options: refresh intervals and the error noise filter."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show and save the options."""
        if user_input is not None:
            # An emptied list must stay empty, not fall back to the defaults.
            user_input.setdefault(CONF_IGNORE_EXACT, [])
            user_input.setdefault(CONF_IGNORE_CONTAINS, [])
            return self.async_create_entry(data=user_input)

        current = {
            CONF_LOGS_INTERVAL: DEFAULT_LOGS_INTERVAL,
            CONF_ERRORS_INTERVAL: DEFAULT_ERRORS_INTERVAL,
            CONF_SCHEDULE_INTERVAL: DEFAULT_SCHEDULE_INTERVAL,
            CONF_STATUS_INTERVAL: DEFAULT_STATUS_INTERVAL,
            CONF_NODES_INTERVAL: DEFAULT_NODES_INTERVAL,
            CONF_IGNORE_EXACT: list(DEFAULT_IGNORE_EXACT),
            CONF_IGNORE_CONTAINS: list(DEFAULT_IGNORE_CONTAINS),
            **self.config_entry.options,
        }
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(_options_schema(), current),
        )
