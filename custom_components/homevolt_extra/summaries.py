"""Pure parsing and summaries for Homevolt Extra.

This module has no Home Assistant imports so it can be tested on its own.
Formats follow the Tibber Homevolt local API documentation.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import IntEnum
import re
from typing import Final

type JsonObject = dict[str, object]

LOG_LEVELS: Final[tuple[str, ...]] = ("error", "warning", "info", "debug")
MAX_SUMMARY_LENGTH: Final = 255
_EPOCH_MS_THRESHOLD: Final = 10_000_000_000

DEFAULT_IGNORE_EXACT: Final[tuple[str, ...]] = (
    "Throttled",
    "idle",
    "up2date",
    "Protocol version: 5",
)
DEFAULT_IGNORE_CONTAINS: Final[tuple[str, ...]] = (
    "OK",
    "online",
    "No ",
    " 100.00%",
    "RSSI ",
    " valid",
    " available",
    "Battery voltage",
    "update_check_disabled",
    "Rev:",
)


class ParseError(ValueError):
    """Raised when a response does not have the expected shape."""


class ScheduleType(IntEnum):
    """Schedule and control types from the Homevolt battery control guide."""

    IDLE = 0
    INVERTER_CHARGE = 1
    INVERTER_DISCHARGE = 2
    GRID_CHARGE = 3
    GRID_DISCHARGE = 4
    GRID_CHARGE_DISCHARGE = 5
    FREQUENCY_RESERVE = 6
    SOLAR_CHARGE = 7
    SOLAR_CHARGE_DISCHARGE = 8
    FULL_SOLAR_EXPORT = 9


SCHEDULE_MODES: Final[tuple[str, ...]] = tuple(t.name.lower() for t in ScheduleType)
UNKNOWN_MODE: Final = "unknown"

# Types where a positive setpoint means power out of the battery.
_DISCHARGE_TYPES: Final = frozenset(
    {ScheduleType.INVERTER_DISCHARGE, ScheduleType.GRID_DISCHARGE}
)


def normalize_host(value: str) -> str:
    """Return a bare host name or IP address, without scheme or path."""
    host = value.strip()
    for prefix in ("http://", "https://"):
        if host.lower().startswith(prefix):
            host = host[len(prefix) :]
    host = host.split("/", 1)[0].strip()
    if not host or " " in host:
        raise ValueError("invalid host")
    return host


def _epoch_to_datetime(value: object) -> datetime | None:
    """Convert epoch seconds or milliseconds to an aware UTC datetime."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    seconds = value / 1000 if value > _EPOCH_MS_THRESHOLD else value
    if seconds <= 0:
        return None
    return datetime.fromtimestamp(seconds, UTC)


def _as_int(value: object) -> int | None:
    """Return an int for int-like values, else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value)
    return None


def _as_float(value: object) -> float | None:
    """Return a float for numeric values, else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    return None


def _object_list(data: object, key: str) -> list[JsonObject]:
    """Return the list of objects from a bare array or from data[key]."""
    items: object = data
    if isinstance(data, Mapping):
        items = data.get(key)
    if not isinstance(items, list):
        raise ParseError(f"expected a list or an object with '{key}'")
    return [
        {str(k): v for k, v in item.items()}
        for item in items
        if isinstance(item, Mapping)
    ]


@dataclass(frozen=True, slots=True)
class LogEntry:
    """One compact log row."""

    time: datetime | None
    level: str
    tag: str
    message: str

    def as_dict(self) -> dict[str, str | None]:
        """Return a JSON friendly dict for state attributes."""
        return {
            "time": self.time.isoformat() if self.time else None,
            "level": self.level,
            "tag": self.tag,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class LogSummary:
    """Summary of /logs.json."""

    total: int
    levels: Mapping[str, int]
    latest: tuple[LogEntry, ...]


def parse_logs(data: object, max_entries: int = 50) -> LogSummary:
    """Summarise /logs.json. Accepts a bare array or {"logs": [...]}."""
    raw = _object_list(data, "logs")
    levels = dict.fromkeys(LOG_LEVELS, 0)
    entries: list[LogEntry] = []
    for item in raw:
        level = str(item.get("level") or "unknown").lower()
        levels[level] = levels.get(level, 0) + 1
        message = item.get("data", item.get("message", ""))
        entries.append(
            LogEntry(
                time=_epoch_to_datetime(item.get("timestamp")),
                level=level,
                tag=str(item.get("tag") or ""),
                message=str(message or ""),
            )
        )
    entries.sort(key=lambda e: e.time or datetime.min.replace(tzinfo=UTC), reverse=True)
    latest = tuple(entries[:max_entries]) if max_entries > 0 else ()
    return LogSummary(total=len(raw), levels=levels, latest=latest)


@dataclass(frozen=True, slots=True)
class ErrorEntry:
    """One compact active error."""

    subsystem: str
    error: str
    activated: str
    message: str

    def as_dict(self) -> dict[str, str]:
        """Return a JSON friendly dict for state attributes."""
        return {
            "subsystem": self.subsystem,
            "error": self.error,
            "activated": self.activated,
            "message": self.message,
        }


# Pulse sensors report their battery voltage as an error_report row.
PULSE_SUBSYSTEMS: Final[Mapping[str, str]] = {
    "grid": "PULSE GRID",
    "solar": "PULSE SOLAR",
}
_PULSE_VOLTAGE_ERROR: Final = "battery voltage"
_NUMBER_RE: Final = re.compile(r"-?\d+(?:[.,]\d+)?")


@dataclass(frozen=True, slots=True)
class ErrorSummary:
    """Summary of /error_report.json after the noise filter."""

    reported: int
    active: tuple[ErrorEntry, ...]
    summary: str
    pulse_voltages: Mapping[str, float] = field(default_factory=dict)


def parse_voltage(message: str) -> float | None:
    """Return the first number in a message such as 'Battery voltage 3.05V'."""
    if (match := _NUMBER_RE.search(message)) is None:
        return None
    return float(match.group().replace(",", "."))


def _pulse_voltages(raw: list[JsonObject]) -> dict[str, float]:
    """Read Pulse battery voltages from unfiltered error rows."""
    by_name = {name.upper(): key for key, name in PULSE_SUBSYSTEMS.items()}
    result: dict[str, float] = {}
    for item in raw:
        key = by_name.get(str(item.get("sub_system_name") or "").strip().upper())
        if key is None:
            continue
        if str(item.get("error_name") or "").strip().lower() != _PULSE_VOLTAGE_ERROR:
            continue
        if (value := parse_voltage(str(item.get("message") or ""))) is not None:
            result[key] = value
    return result


def is_ignored(
    message: str, ignore_exact: Iterable[str], ignore_contains: Iterable[str]
) -> bool:
    """Return True when a message is noise according to the filter."""
    if not message.strip():
        return True
    if message in set(ignore_exact):
        return True
    return any(part and part in message for part in ignore_contains)


def parse_errors(
    data: object,
    ignore_exact: Iterable[str] = DEFAULT_IGNORE_EXACT,
    ignore_contains: Iterable[str] = DEFAULT_IGNORE_CONTAINS,
) -> ErrorSummary:
    """Summarise /error_report.json. Accepts a bare array or {"errors": [...]}."""
    raw = _object_list(data, "errors")
    exact = tuple(ignore_exact)
    contains = tuple(ignore_contains)
    active = tuple(
        ErrorEntry(
            subsystem=str(item.get("sub_system_name") or ""),
            error=str(item.get("error_name") or ""),
            activated=str(item.get("activated") or ""),
            message=str(item.get("message") or ""),
        )
        for item in raw
        if not is_ignored(str(item.get("message") or ""), exact, contains)
    )
    summary = ", ".join(e.message for e in active)[:MAX_SUMMARY_LENGTH]
    return ErrorSummary(
        reported=len(raw),
        active=active,
        summary=summary,
        pulse_voltages=_pulse_voltages(raw),
    )


@dataclass(frozen=True, slots=True)
class ScheduleEntry:
    """One schedule slot."""

    id: int | None
    start: datetime
    end: datetime | None
    type: int | None
    mode: str
    setpoint: float | None
    signed_setpoint: float | None

    def as_dict(self) -> dict[str, str | float | int | None]:
        """Return a JSON friendly dict for state attributes and charts."""
        return {
            "id": self.id,
            "start": self.start.isoformat(),
            "end": self.end.isoformat() if self.end else None,
            "type": self.type,
            "mode": self.mode,
            "setpoint": self.setpoint,
            "signed_setpoint": self.signed_setpoint,
        }


@dataclass(frozen=True, slots=True)
class ScheduleSummary:
    """Summary of /schedule.json."""

    local_mode: bool | None
    entries: tuple[ScheduleEntry, ...]
    current: ScheduleEntry | None
    upcoming: ScheduleEntry | None


def schedule_mode(value: int | None) -> str:
    """Return the mode name for a schedule type number."""
    if value is None:
        return UNKNOWN_MODE
    try:
        return ScheduleType(value).name.lower()
    except ValueError:
        return UNKNOWN_MODE


def _signed(type_: int | None, setpoint: float | None) -> float | None:
    """Return the setpoint with discharge as negative power."""
    if setpoint is None:
        return None
    if type_ in _DISCHARGE_TYPES:
        return -abs(setpoint)
    return setpoint


def parse_schedule(data: object, now: datetime) -> ScheduleSummary:
    """Summarise /schedule.json. `now` must be timezone aware."""
    if isinstance(data, list):
        raw: object = data
        local_mode: bool | None = None
    elif isinstance(data, Mapping):
        raw = data.get("schedule")
        lm = data.get("local_mode")
        local_mode = lm if isinstance(lm, bool) else None
    else:
        raise ParseError("expected an object with 'schedule'")
    items = _object_list(raw, "schedule")

    parsed: list[ScheduleEntry] = []
    for item in items:
        start = _epoch_to_datetime(item.get("from"))
        if start is None:
            continue
        params = item.get("params")
        setpoint = (
            _as_float(params.get("setpoint")) if isinstance(params, Mapping) else None
        )
        type_ = _as_int(item.get("type"))
        parsed.append(
            ScheduleEntry(
                id=_as_int(item.get("id")),
                start=start,
                end=_epoch_to_datetime(item.get("to")),
                type=type_,
                mode=schedule_mode(type_),
                setpoint=setpoint,
                signed_setpoint=_signed(type_, setpoint),
            )
        )
    if items and not parsed:
        raise ParseError("no schedule entry had a valid 'from' time")

    parsed.sort(key=lambda e: e.start)
    entries = tuple(
        replace(entry, end=parsed[i + 1].start)
        if entry.end is None and i + 1 < len(parsed)
        else entry
        for i, entry in enumerate(parsed)
    )
    current = next(
        (
            e
            for e in reversed(entries)
            if e.start <= now and (e.end is None or now < e.end)
        ),
        None,
    )
    upcoming = next((e for e in entries if e.start > now), None)
    return ScheduleSummary(
        local_mode=local_mode, entries=entries, current=current, upcoming=upcoming
    )


@dataclass(frozen=True, slots=True)
class StatusSummary:
    """Selected, non-identifying fields from /status.json."""

    firmware_esp: str | None
    firmware_efr: str | None
    wifi_rssi: int | None
    wifi_connected: bool | None
    mqtt_connected: bool | None
    ota_update_running: bool | None


def _sub(data: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = data.get(key)
    return value if isinstance(value, Mapping) else {}


def _str_or_none(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _bool_or_none(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def parse_status(data: object) -> StatusSummary:
    """Summarise /status.json. LTE identifiers, SSID and IP are not read."""
    if not isinstance(data, Mapping):
        raise ParseError("expected an object")
    firmware = _sub(data, "firmware")
    wifi = _sub(data, "wifi_status")
    mqtt = _sub(data, "mqtt_status")
    return StatusSummary(
        firmware_esp=_str_or_none(firmware.get("esp")),
        firmware_efr=_str_or_none(firmware.get("efr")),
        wifi_rssi=_as_int(wifi.get("rssi")),
        wifi_connected=_bool_or_none(wifi.get("connected")),
        mqtt_connected=_bool_or_none(mqtt.get("connected")),
        ota_update_running=_bool_or_none(data.get("ota_update_running")),
    )


BLOCKED_COMMANDS: Final[frozenset[str]] = frozenset({"reset"})


def validate_command(command: str) -> str:
    """Return a cleaned console command or raise ValueError if not allowed."""
    cleaned = " ".join(command.split())
    if not cleaned:
        raise ValueError("empty command")
    if cleaned.split(" ", 1)[0].lower() in BLOCKED_COMMANDS:
        raise ValueError("command not allowed")
    return cleaned


def pick_root_device(devices: Iterable[tuple[str, str | None]]) -> str | None:
    """Pick the main device from (device_id, via_device_id) pairs.

    Returns the only device, or the only device without a parent.
    Returns None when the choice is ambiguous.
    """
    items = list(devices)
    if len(items) == 1:
        return items[0][0]
    roots = [device_id for device_id, via in items if via is None]
    return roots[0] if len(roots) == 1 else None
