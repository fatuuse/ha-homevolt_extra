"""Tests for commands.py. No Home Assistant or network needed.

Run with pytest or directly: python3 tests/test_commands.py
"""

from __future__ import annotations

from datetime import datetime
import importlib
from pathlib import Path
import sys
import types

import pytest

# Load the integration's pure modules as a package without running its
# __init__.py (which needs Home Assistant), so relative imports work.
_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "homevolt_extra"
_PKG = "homevolt_extra_pure"
if _PKG not in sys.modules:
    _package = types.ModuleType(_PKG)
    _package.__path__ = [str(_DIR)]
    sys.modules[_PKG] = _package
commands = importlib.import_module(f"{_PKG}.commands")

SUCCESS = (
    "ecu-hub-esp32>  sched_list\n0 errors, battery fail-safe: off\n"
    "Command 'sched_list' executed successfully\n"
)
FAILURE = (
    "ecu-hub-esp32>  lte_at AT\nAT error: ESP_ERR_TIMEOUT\n"
    "Command 'lte_at AT' returned non-zero error code: 0x1 (ERROR)\n"
)


@pytest.mark.parametrize(
    "command",
    ["reset", "RESET now", "factory_reset", "nvs_reset", "sys reset", "lte_clear_sim"],
)
def test_validate_command_blocks(command: str) -> None:
    with pytest.raises(ValueError):
        commands.validate_command(command)


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("  sched_list ", "sched_list"),
        ("lte_restart", "lte_restart"),
        ("lte_at  ATI", "lte_at ATI"),
        ("param_list", "param_list"),
    ],
)
def test_validate_command_allows(command: str, expected: str) -> None:
    assert commands.validate_command(command) == expected


def test_validate_command_empty() -> None:
    with pytest.raises(ValueError):
        commands.validate_command("   ")


def test_console_status_lines() -> None:
    assert not commands.console_failed(SUCCESS)
    assert commands.console_succeeded(SUCCESS)
    assert commands.console_failed(FAILURE)
    assert not commands.console_succeeded(FAILURE)
    # No status line at all: not reported as a failure.
    assert not commands.console_failed("Error in text but no status line")


def test_build_schedule_command() -> None:
    start = datetime(2026, 12, 15, 23, 0)
    end = datetime(2026, 12, 16, 7, 0)
    command = commands.build_schedule_command(
        "sched_add",
        "inverter_charge",
        start=start,
        end=end,
        options={"max_charge": 3000, "max_soc": 80, "setpoint": None},
    )
    assert command == (
        "sched_add 1 --from 2026-12-15T23:00:00 --to 2026-12-16T07:00:00"
        " -c 3000 --max 80"
    )
    assert commands.build_schedule_command("sched_set", "idle") == "sched_set 0"
    with pytest.raises(ValueError):
        commands.build_schedule_command("sched_add", "idle", start=end, end=start)
    with pytest.raises(ValueError):
        commands.build_schedule_command("sched_add", "nonsense")


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
