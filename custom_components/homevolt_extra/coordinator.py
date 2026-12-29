"""Coordinators for Homevolt Extra. One coordinator per endpoint."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import ClassVar

from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    ENDPOINT_ECU_SENSE,
    ENDPOINT_ERRORS,
    ENDPOINT_LOGS,
    ENDPOINT_NODE_METRICS,
    ENDPOINT_NODES,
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
    ISSUE_CORE_ENTRY_MISSING,
    LOGS_FETCH_LIMIT,
    MAX_LOG_ENTRIES,
    core_issue_id,
)
from .summaries import (
    ErrorSummary,
    LogSummary,
    NodeFunction,
    NodeMetrics,
    NodesSummary,
    ParseError,
    ScheduleSummary,
    StatusSummary,
    build_nodes_summary,
    next_schedule_boundary,
    normalize_host,
    parse_ecu_sense,
    parse_errors,
    parse_logs,
    parse_node_metrics,
    parse_nodes,
    parse_schedule,
    parse_status,
    refresh_schedule,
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

    async def _async_fetch(self) -> T:
        """Fetch and parse. Override for endpoints that need several requests."""
        return self._parse(
            await self.client.async_get_json(self.endpoint, self._params())
        )

    async def _async_update_data(self) -> T:
        """Fetch and parse the endpoint, mapping errors for Home Assistant."""
        try:
            return await self._async_fetch()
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
    """Coordinator for /schedule.json.

    Between fetches, the current and upcoming entry are recomputed locally at
    each entry boundary, so the schedule sensors switch on time.
    """

    endpoint = ENDPOINT_SCHEDULE
    # Explicit for type checkers; None until the first successful refresh.
    data: ScheduleSummary

    def __init__(
        self,
        hass: HomeAssistant,
        entry: HomevoltExtraConfigEntry,
        client: HomevoltExtraClient,
        interval: timedelta,
    ) -> None:
        """Initialise the coordinator and the boundary timer."""
        super().__init__(hass, entry, client, interval)
        self._unsub_boundary: CALLBACK_TYPE | None = None
        unsub_listener = self.async_add_listener(self._async_schedule_boundary)
        entry.async_on_unload(unsub_listener)
        entry.async_on_unload(self._async_cancel_boundary)

    def _parse(self, raw: object) -> ScheduleSummary:
        return parse_schedule(raw, dt_util.now())

    @callback
    def _async_cancel_boundary(self) -> None:
        if self._unsub_boundary is not None:
            self._unsub_boundary()
            self._unsub_boundary = None

    @callback
    def _async_schedule_boundary(self) -> None:
        """Arm a timer for the next entry boundary (runs after each update)."""
        self._async_cancel_boundary()
        if self.data is None or (when := next_schedule_boundary(self.data)) is None:
            return
        self._unsub_boundary = async_track_point_in_time(
            self.hass, self._async_boundary_reached, when + timedelta(seconds=1)
        )

    @callback
    def _async_boundary_reached(self, _: datetime) -> None:
        """Recompute current/upcoming locally; no request to the device."""
        self._unsub_boundary = None
        if self.data is None:
            return
        self.data = refresh_schedule(self.data, dt_util.now())
        # Notifies entities and, through the listener above, re-arms the timer.
        self.async_update_listeners()


class StatusCoordinator(HomevoltExtraCoordinator[StatusSummary]):
    """Coordinator for /status.json."""

    endpoint = ENDPOINT_STATUS

    def _parse(self, raw: object) -> StatusSummary:
        return parse_status(raw)


class NodesCoordinator(HomevoltExtraCoordinator[NodesSummary]):
    """Coordinator for sensor nodes (nodes, ecu_sense and node_metrics)."""

    endpoint = ENDPOINT_NODES
    # Last good EUI -> function map. Node unique ids depend on it, so a
    # failed /ecu_sense.json must not turn "grid"/"solar" into EUI keys.
    _functions: dict[str, NodeFunction] | None = None

    async def _async_fetch(self) -> NodesSummary:
        nodes = parse_nodes(await self.client.async_get_json(ENDPOINT_NODES))
        functions = await self._async_optional(
            ENDPOINT_ECU_SENSE, None, parse_ecu_sense
        )
        if functions is not None:
            self._functions = functions
        elif self._functions is None:
            # Never mapped yet: wait rather than create nodes with wrong ids.
            raise ParseError("no node functions from /ecu_sense.json yet")
        functions = self._functions
        metrics: dict[int, NodeMetrics] = {}
        # One request per node, sequential to keep the load on the hub low.
        for node in nodes:
            if node.available is False:
                continue
            value = await self._async_optional(
                ENDPOINT_NODE_METRICS,
                {"node_id": str(node.node_id)},
                parse_node_metrics,
            )
            if value is not None:
                metrics[node.node_id] = value
        return build_nodes_summary(nodes, functions, metrics)

    async def _async_optional[R](
        self,
        path: str,
        params: dict[str, str] | None,
        parser: Callable[[object], R],
    ) -> R | None:
        """Fetch a supporting endpoint; return None if it fails (auth excepted)."""
        try:
            return parser(await self.client.async_get_json(path, params))
        except HomevoltExtraAuthError:
            raise
        except (HomevoltExtraError, ParseError) as err:
            _LOGGER.debug("Skipping %s: %s", path, err)
            return None


@dataclass(slots=True)
class HomevoltExtraData:
    """Runtime data stored in ConfigEntry.runtime_data."""

    host: str
    client: HomevoltExtraClient
    logs: LogsCoordinator
    errors: ErrorsCoordinator
    schedule: ScheduleCoordinator
    status: StatusCoordinator
    nodes: NodesCoordinator
    # Core Homevolt device that entities attach to, when linked.
    linked_device_id: str | None = None
    # Device that node devices sit under: the linked core device or our own.
    parent_device_id: str | None = None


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
            ir.async_create_issue(
                hass,
                DOMAIN,
                core_issue_id(entry.entry_id),
                is_fixable=True,
                severity=ir.IssueSeverity.ERROR,
                translation_key=ISSUE_CORE_ENTRY_MISSING,
                translation_placeholders={"title": entry.title},
                data={"entry_id": entry.entry_id},
            )
            raise ConfigEntryError(
                translation_domain=DOMAIN, translation_key="core_entry_missing"
            )
        ir.async_delete_issue(hass, DOMAIN, core_issue_id(entry.entry_id))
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

    @callback
    def _entry_changed(change: ConfigEntryChange, changed: ConfigEntry) -> None:
        # A removed core entry: reload so setup raises the repair issue.
        if change is ConfigEntryChange.REMOVED and changed.entry_id == core.entry_id:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(core.add_update_listener(_core_updated))
    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, _entry_changed)
    )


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
        nodes=NodesCoordinator(
            hass,
            entry,
            client,
            _interval(entry, CONF_NODES_INTERVAL, DEFAULT_NODES_INTERVAL),
        ),
    )
    # Required: proves the device answers and accepts the credentials.
    # Raises ConfigEntryNotReady or ConfigEntryAuthFailed on failure.
    await data.errors.async_config_entry_first_refresh()
    # Optional: a missing or failing endpoint must not block setup. Its
    # entities stay unavailable until a later refresh succeeds.
    # Sequential on purpose: keeps the load on the device low.
    for coordinator in (data.logs, data.schedule, data.status, data.nodes):
        await coordinator.async_refresh()
        if not coordinator.last_update_success:
            _LOGGER.debug("%s unavailable at setup", coordinator.endpoint)
    return data
