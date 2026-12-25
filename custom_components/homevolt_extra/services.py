"""Services for Homevolt Extra."""

from __future__ import annotations

from datetime import datetime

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
from homeassistant.util import dt as dt_util

from .api import HomevoltExtraAuthError, HomevoltExtraError
from .commands import (
    SCHEDULE_FLAGS,
    build_schedule_command,
    console_failed,
    validate_command,
)
from .const import (
    ATTR_COMMAND,
    ATTR_CONFIG_ENTRY_ID,
    ATTR_END,
    ATTR_MODE,
    ATTR_SCHEDULE_ID,
    ATTR_START,
    CONF_CORE_ENTRY_ID,
    DOMAIN,
    SERVICE_ADD_SCHEDULE,
    SERVICE_CLEAR_SCHEDULE,
    SERVICE_CONSOLE_COMMAND,
    SERVICE_DELETE_SCHEDULE,
    SERVICE_SET_SCHEDULE,
)
from .coordinator import HomevoltExtraConfigEntry
from .summaries import SCHEDULE_MODES

ENTRY_SCHEMA = vol.Schema({vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string})
CONSOLE_SCHEMA = ENTRY_SCHEMA.extend({vol.Required(ATTR_COMMAND): cv.string})

# Must match services.yaml. 100 kW covers multi-unit installations.
MAX_WATTS = 100_000
_WATTS = vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_WATTS))
_PERCENT = vol.All(vol.Coerce(int), vol.Range(min=0, max=100))
_LIMITS = {
    vol.Optional("setpoint"): _WATTS,
    vol.Optional("max_charge"): _WATTS,
    vol.Optional("max_discharge"): _WATTS,
    vol.Optional("min_soc"): _PERCENT,
    vol.Optional("max_soc"): _PERCENT,
    vol.Optional("import_limit"): _WATTS,
    vol.Optional("export_limit"): _WATTS,
}
SET_SCHEDULE_SCHEMA = ENTRY_SCHEMA.extend(
    {vol.Required(ATTR_MODE): vol.In(SCHEDULE_MODES), **_LIMITS}
)
ADD_SCHEDULE_SCHEMA = SET_SCHEDULE_SCHEMA.extend(
    {vol.Required(ATTR_START): cv.datetime, vol.Required(ATTR_END): cv.datetime}
)
DELETE_SCHEDULE_SCHEMA = ENTRY_SCHEMA.extend(
    {vol.Required(ATTR_SCHEDULE_ID): vol.All(vol.Coerce(int), vol.Range(min=0))}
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


async def _async_run(call: ServiceCall, command: str) -> ServiceResponse:
    """Run a console command, refresh the schedule and return the output."""
    entry = _get_entry(call.hass, call.data[ATTR_CONFIG_ENTRY_ID])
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

    if console_failed(output):
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="command_failed",
            translation_placeholders={"output": output.strip()[-200:]},
        )
    if command.lower().startswith("sched_"):
        await data.schedule.async_request_refresh()
    return {"output": output}


async def _async_console_command(call: ServiceCall) -> ServiceResponse:
    """Run a console command on the device."""
    try:
        command = validate_command(call.data[ATTR_COMMAND])
    except ValueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="command_not_allowed"
        ) from err
    return await _async_run(call, command)


def _options(call: ServiceCall) -> dict[str, float | int | None]:
    return {name: call.data.get(name) for name in SCHEDULE_FLAGS}


def _local_naive(value: datetime) -> datetime:
    """Return local wall-clock time; naive input is taken as local already."""
    if value.tzinfo is None:
        return value
    return dt_util.as_local(value).replace(tzinfo=None)


def _build(call: ServiceCall, command: str, *, with_times: bool) -> str:
    start = end = None
    if with_times:
        # The device takes local time without offset.
        start = _local_naive(call.data[ATTR_START])
        end = _local_naive(call.data[ATTR_END])
    try:
        return build_schedule_command(
            command, call.data[ATTR_MODE], start=start, end=end, options=_options(call)
        )
    except ValueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="invalid_time_range"
        ) from err


async def _async_add_schedule(call: ServiceCall) -> ServiceResponse:
    """Add a schedule entry (sched_add)."""
    return await _async_run(call, _build(call, "sched_add", with_times=True))


async def _async_set_schedule(call: ServiceCall) -> ServiceResponse:
    """Replace the schedule with one entry that starts now (sched_set)."""
    return await _async_run(call, _build(call, "sched_set", with_times=False))


async def _async_delete_schedule(call: ServiceCall) -> ServiceResponse:
    """Delete one schedule entry (sched_del)."""
    return await _async_run(call, f"sched_del {int(call.data[ATTR_SCHEDULE_ID])}")


async def _async_clear_schedule(call: ServiceCall) -> ServiceResponse:
    """Delete all schedule entries (sched_clear)."""
    return await _async_run(call, "sched_clear")


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration services once."""
    services = (
        (SERVICE_CONSOLE_COMMAND, _async_console_command, CONSOLE_SCHEMA),
        (SERVICE_ADD_SCHEDULE, _async_add_schedule, ADD_SCHEDULE_SCHEMA),
        (SERVICE_SET_SCHEDULE, _async_set_schedule, SET_SCHEDULE_SCHEMA),
        (SERVICE_DELETE_SCHEDULE, _async_delete_schedule, DELETE_SCHEDULE_SCHEMA),
        (SERVICE_CLEAR_SCHEDULE, _async_clear_schedule, ENTRY_SCHEMA),
    )
    for name, handler, schema in services:
        hass.services.async_register(
            DOMAIN,
            name,
            handler,
            schema=schema,
            supports_response=SupportsResponse.OPTIONAL,
        )
