"""Coordinators for Homevolt Extra. One coordinator per endpoint."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging
from typing import ClassVar

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    ENDPOINT_ERRORS,
    ENDPOINT_LOGS,
    ENDPOINT_SCHEDULE,
    ENDPOINT_STATUS,
    HomevoltExtraAuthError,
    HomevoltExtraClient,
    HomevoltExtraError,
)
from .const import (
    CONF_CORE_ENTRY_ID,
    CONF_ERRORS_INTERVAL,
    CONF_IGNORE_CONTAINS,
    CONF_IGNORE_EXACT,
    CONF_LOGS_INTERVAL,
    CONF_SCHEDULE_INTERVAL,
    CONF_STATUS_INTERVAL,
    CORE_DOMAIN,
    DEFAULT_ERRORS_INTERVAL,
    DEFAULT_IGNORE_CONTAINS,
    DEFAULT_IGNORE_EXACT,
    DEFAULT_LOGS_INTERVAL,
    DEFAULT_SCHEDULE_INTERVAL,
    DEFAULT_STATUS_INTERVAL,
    DEFAULT_USERNAME,
    DOMAIN,
    LOGS_FETCH_LIMIT,
    MAX_LOG_ENTRIES,
)
from .summaries import (
    ErrorSummary,
    LogSummary,
    ParseError,
    ScheduleSummary,
    StatusSummary,
    normalize_host,
    parse_errors,
    parse_logs,
    parse_schedule,
    parse_status,
)

_LOGGER = logging.getLogger(__name__)

type HomevoltExtraConfigEntry = ConfigEntry[HomevoltExtraData]


class HomevoltExtraCoordinator[T](DataUpdateCoordinator[T]):
    """Fetch and parse one endpoint."""

    config_entry: HomevoltExtraConfigEntry
    endpoint: ClassVar[str]

    def __init__(
        self,
        hass: HomeAssistant,
        entry: HomevoltExtraConfigEntry,
        client: HomevoltExtraClient,
        interval: timedelta,
    ) -> None:
        """Initialise the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {self.endpoint}",
            update_interval=interval,
        )
        self.client = client

    def _params(self) -> dict[str, str] | None:
        """Return query parameters for the request."""
        return None

    def _parse(self, raw: object) -> T:
        """Parse the raw JSON response."""
        raise NotImplementedError

    async def _async_update_data(self) -> T:
        """Fetch and parse the endpoint."""
        try:
            raw = await self.client.async_get_json(self.endpoint, self._params())
        except HomevoltExtraAuthError as err:
            if self.config_entry.data.get(CONF_CORE_ENTRY_ID):
                # Credentials belong to the core entry; it handles reauth.
                raise UpdateFailed(
                    translation_domain=DOMAIN, translation_key="invalid_auth_core"
                ) from err
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except HomevoltExtraError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"endpoint": self.endpoint},
            ) from err
        try:
            return self._parse(raw)
        except ParseError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="unexpected_response",
                translation_placeholders={"endpoint": self.endpoint},
            ) from err


class LogsCoordinator(HomevoltExtraCoordinator[LogSummary]):
    """Coordinator for /logs.json."""

    endpoint = ENDPOINT_LOGS

    def _params(self) -> dict[str, str] | None:
        return {"limit": str(LOGS_FETCH_LIMIT)}

    def _parse(self, raw: object) -> LogSummary:
        return parse_logs(raw, MAX_LOG_ENTRIES)


class ErrorsCoordinator(HomevoltExtraCoordinator[ErrorSummary]):
    """Coordinator for /error_report.json."""

    endpoint = ENDPOINT_ERRORS

    def _parse(self, raw: object) -> ErrorSummary:
        options = self.config_entry.options
        return parse_errors(
            raw,
            options.get(CONF_IGNORE_EXACT, DEFAULT_IGNORE_EXACT),
            options.get(CONF_IGNORE_CONTAINS, DEFAULT_IGNORE_CONTAINS),
        )


class ScheduleCoordinator(HomevoltExtraCoordinator[ScheduleSummary]):
    """Coordinator for /schedule.json."""

    endpoint = ENDPOINT_SCHEDULE

    def _parse(self, raw: object) -> ScheduleSummary:
        return parse_schedule(raw, dt_util.now())


class StatusCoordinator(HomevoltExtraCoordinator[StatusSummary]):
    """Coordinator for /status.json."""

    endpoint = ENDPOINT_STATUS

    def _parse(self, raw: object) -> StatusSummary:
        return parse_status(raw)


@dataclass(slots=True)
class HomevoltExtraData:
    """Runtime data stored in ConfigEntry.runtime_data."""

    host: str
    client: HomevoltExtraClient
    logs: LogsCoordinator
    errors: ErrorsCoordinator
    schedule: ScheduleCoordinator
    status: StatusCoordinator
    linked_identifiers: set[tuple[str, str]] | None = None


def _interval(entry: HomevoltExtraConfigEntry, key: str, default: int) -> timedelta:
    """Return a refresh interval from the options, in minutes."""
    return timedelta(minutes=int(entry.options.get(key, default)))


@dataclass(frozen=True, slots=True)
class Credentials:
    """Where and how to reach the device."""

    host: str
    username: str
    password: str | None


@callback
def async_get_core_entry(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> ConfigEntry | None:
    """Return the linked core Homevolt entry, if this entry uses one."""
    if not (core_id := entry.data.get(CONF_CORE_ENTRY_ID)):
        return None
    core = hass.config_entries.async_get_entry(core_id)
    return core if core is not None and core.domain == CORE_DOMAIN else None


def credentials_from_core(core: ConfigEntry) -> Credentials:
    """Read host and password from a core Homevolt entry."""
    return Credentials(
        host=normalize_host(str(core.data[CONF_HOST])),
        username=DEFAULT_USERNAME,
        password=core.data.get(CONF_PASSWORD) or None,
    )


@callback
def async_resolve_credentials(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> Credentials:
    """Return credentials from the linked core entry or from this entry."""
    if entry.data.get(CONF_CORE_ENTRY_ID):
        if (core := async_get_core_entry(hass, entry)) is None:
            raise ConfigEntryError(
                translation_domain=DOMAIN, translation_key="core_entry_missing"
            )
        return credentials_from_core(core)
    return Credentials(
        host=entry.data[CONF_HOST],
        username=entry.data.get(CONF_USERNAME, DEFAULT_USERNAME),
        password=entry.data.get(CONF_PASSWORD) or None,
    )


@callback
def async_reload_on_core_update(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> None:
    """Reload this entry when the linked core entry changes (new password, IP)."""
    if (core := async_get_core_entry(hass, entry)) is None:
        return

    async def _core_updated(hass: HomeAssistant, _: ConfigEntry) -> None:
        hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(core.add_update_listener(_core_updated))


async def async_create_runtime_data(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> HomevoltExtraData:
    """Create the client and coordinators and run the first refresh."""
    creds = async_resolve_credentials(hass, entry)
    client = HomevoltExtraClient(
        async_get_clientsession(hass), creds.host, creds.username, creds.password
    )
    data = HomevoltExtraData(
        host=creds.host,
        client=client,
        logs=LogsCoordinator(
            hass,
            entry,
            client,
            _interval(entry, CONF_LOGS_INTERVAL, DEFAULT_LOGS_INTERVAL),
        ),
        errors=ErrorsCoordinator(
            hass,
            entry,
            client,
            _interval(entry, CONF_ERRORS_INTERVAL, DEFAULT_ERRORS_INTERVAL),
        ),
        schedule=ScheduleCoordinator(
            hass,
            entry,
            client,
            _interval(entry, CONF_SCHEDULE_INTERVAL, DEFAULT_SCHEDULE_INTERVAL),
        ),
        status=StatusCoordinator(
            hass,
            entry,
            client,
            _interval(entry, CONF_STATUS_INTERVAL, DEFAULT_STATUS_INTERVAL),
        ),
    )
    # Sequential on purpose: keeps the load on the device low.
    for coordinator in (data.logs, data.errors, data.schedule, data.status):
        await coordinator.async_config_entry_first_refresh()
    return data
