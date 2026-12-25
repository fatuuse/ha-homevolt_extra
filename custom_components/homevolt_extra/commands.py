"""Console commands for /console.json. Pure functions, no Home Assistant imports."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
import re
from typing import Final

from .summaries import ScheduleType

# Commands that can wipe or brick the device or its connectivity. A first
# word containing "reset" is blocked too (factory_reset, nvs_reset, ...), as
# is any standalone "reset" argument (sys reset). lte_restart is allowed.
BLOCKED_COMMANDS: Final[frozenset[str]] = frozenset(
    {"reset", "factory_reset", "lte_clear_sim"}
)
_RESET_WORD: Final = "reset"

SCHEDULE_FLAGS: Final[Mapping[str, str]] = {
    "setpoint": "-s",
    "max_charge": "-c",
    "max_discharge": "-d",
    "min_soc": "--min",
    "max_soc": "--max",
    "import_limit": "-l",
    "export_limit": "-x",
}
CONSOLE_TIME_FORMAT: Final = "%Y-%m-%dT%H:%M:%S"

# The console ends every response with one of these lines, for example
#   Command 'sched_list' executed successfully
#   Command 'lte_at ...' returned non-zero error code: 0x1 (ERROR)
_SUCCESS_RE: Final = re.compile(r"^Command '.*' executed successfully\s*$", re.M)
_FAILURE_RE: Final = re.compile(
    r"^Command '.*' returned non-zero error code\b.*$", re.M
)


def validate_command(command: str) -> str:
    """Return a cleaned console command or raise ValueError if not allowed."""
    cleaned = " ".join(command.split())
    if not cleaned:
        raise ValueError("empty command")
    words = cleaned.lower().split(" ")
    first = words[0]
    if first in BLOCKED_COMMANDS or (_RESET_WORD in first and first != "lte_restart"):
        raise ValueError("command not allowed")
    if _RESET_WORD in words[1:]:
        raise ValueError("command not allowed")
    return cleaned


def console_failed(output: str) -> bool:
    """Return True only when the console reports a non-zero exit status.

    Matches the console's own status line, not words in the output, so
    "0 errors" or "fail-safe: off" are not taken as failures.
    """
    return bool(_FAILURE_RE.search(output)) and not _SUCCESS_RE.search(output)


def console_succeeded(output: str) -> bool:
    """Return True when the console reports success."""
    return bool(_SUCCESS_RE.search(output))


def schedule_type_from_mode(mode: str) -> int:
    """Return the schedule type number for a mode name."""
    try:
        return int(ScheduleType[mode.upper()])
    except KeyError as err:
        raise ValueError(f"unknown mode {mode}") from err


def build_schedule_command(
    command: str,
    mode: str,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    options: Mapping[str, float | int | None] | None = None,
) -> str:
    """Build a sched_add or sched_set console command.

    start and end must already be in the device's local time; they are
    written without a UTC offset.
    """
    if command not in ("sched_add", "sched_set"):
        raise ValueError("unsupported command")
    if start is not None and end is not None and end <= start:
        raise ValueError("end must be after start")
    parts = [command, str(schedule_type_from_mode(mode))]
    if start is not None:
        parts += ["--from", start.strftime(CONSOLE_TIME_FORMAT)]
    if end is not None:
        parts += ["--to", end.strftime(CONSOLE_TIME_FORMAT)]
    for name, flag in SCHEDULE_FLAGS.items():
        value = (options or {}).get(name)
        if value is not None:
            parts += [flag, str(round(value))]
    return " ".join(parts)
