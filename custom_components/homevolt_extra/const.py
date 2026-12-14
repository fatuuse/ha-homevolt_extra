"""Constants for Homevolt Extra."""

from __future__ import annotations

from typing import Final

from homeassistant.const import Platform

from .summaries import DEFAULT_IGNORE_CONTAINS, DEFAULT_IGNORE_EXACT

DOMAIN: Final = "homevolt_extra"
CORE_DOMAIN: Final = "homevolt"
NODE_DEVICE_SEPARATOR: Final = "_node_"
PLATFORMS: Final = [Platform.BINARY_SENSOR, Platform.SENSOR]

DEFAULT_USERNAME: Final = "admin"

CONF_LOGS_INTERVAL: Final = "logs_interval"
CONF_ERRORS_INTERVAL: Final = "errors_interval"
CONF_SCHEDULE_INTERVAL: Final = "schedule_interval"
CONF_STATUS_INTERVAL: Final = "status_interval"
CONF_NODES_INTERVAL: Final = "nodes_interval"
CONF_IGNORE_EXACT: Final = "ignore_exact"
CONF_IGNORE_CONTAINS: Final = "ignore_contains"
CONF_LINKED_DEVICE: Final = "linked_device"
CONF_CORE_ENTRY_ID: Final = "core_entry_id"

ISSUE_CORE_ENTRY_MISSING: Final = "core_entry_missing"


def core_issue_id(entry_id: str) -> str:
    """Return the repair issue id for a missing core entry."""
    return f"{ISSUE_CORE_ENTRY_MISSING}_{entry_id}"


# Minutes.
DEFAULT_LOGS_INTERVAL: Final = 10
DEFAULT_ERRORS_INTERVAL: Final = 30
DEFAULT_SCHEDULE_INTERVAL: Final = 5
DEFAULT_STATUS_INTERVAL: Final = 10
DEFAULT_NODES_INTERVAL: Final = 10

MAX_LOG_ENTRIES: Final = 25
LOGS_FETCH_LIMIT: Final = 100

SERVICE_CONSOLE_COMMAND: Final = "console_command"
SERVICE_ADD_SCHEDULE: Final = "add_schedule"
SERVICE_SET_SCHEDULE: Final = "set_schedule"
SERVICE_DELETE_SCHEDULE: Final = "delete_schedule"
SERVICE_CLEAR_SCHEDULE: Final = "clear_schedule"
ATTR_MODE: Final = "mode"
ATTR_START: Final = "start"
ATTR_END: Final = "end"
ATTR_SCHEDULE_ID: Final = "schedule_id"
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_COMMAND: Final = "command"

__all__ = ["DEFAULT_IGNORE_CONTAINS", "DEFAULT_IGNORE_EXACT"]
