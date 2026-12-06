"""Services for Homevolt Extra."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .api import HomevoltExtraAuthError, HomevoltExtraError
from .const import (
    ATTR_COMMAND,
    ATTR_CONFIG_ENTRY_ID,
    CONF_CORE_ENTRY_ID,
    DOMAIN,
    SERVICE_CONSOLE_COMMAND,
)
from .coordinator import HomevoltExtraConfigEntry
from .summaries import validate_command

CONSOLE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_COMMAND): cv.string,
    }
)


def _get_entry(hass: HomeAssistant, entry_id: str) -> HomevoltExtraConfigEntry:
    """Return a loaded config entry or raise."""
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_not_found"
        )
    if entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_not_loaded"
        )
    return entry


async def _async_console_command(call: ServiceCall) -> ServiceResponse:
    """Run a console command on the device."""
    entry = _get_entry(call.hass, call.data[ATTR_CONFIG_ENTRY_ID])
    try:
        command = validate_command(call.data[ATTR_COMMAND])
    except ValueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="command_not_allowed"
        ) from err

    data = entry.runtime_data
    try:
        output = await data.client.async_console(command)
    except HomevoltExtraAuthError as err:
        if not entry.data.get(CONF_CORE_ENTRY_ID):
            entry.async_start_reauth(call.hass)
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from err
    except HomevoltExtraError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"endpoint": "/console.json"},
        ) from err

    if command.lower().startswith("sched_"):
        await data.schedule.async_request_refresh()
    return {"output": output}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration services once."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_CONSOLE_COMMAND,
        _async_console_command,
        schema=CONSOLE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
