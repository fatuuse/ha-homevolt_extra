"""Fixtures for tests against a real Home Assistant core."""

from __future__ import annotations

from collections.abc import Generator
import time
from unittest.mock import AsyncMock, patch

import pytest

pytest_plugins = "pytest_homeassistant_custom_component"

HOST = "192.0.2.10"
NOW = int(time.time())

LOGS = [
    {
        "timestamp": NOW * 1000,
        "level": "error",
        "data": "boom",
        "tag": "t",
        "task": "x",
    },
    {
        "timestamp": NOW * 1000 - 1,
        "level": "info",
        "data": "ok",
        "tag": "t",
        "task": "x",
    },
]
ERRORS = [
    {
        "sub_system_name": "PULSE GRID",
        "error_name": "battery voltage",
        "activated": "ok",
        "message": "Battery voltage 3.05V",
    },
    {
        "sub_system_name": "PULSE SOLAR",
        "error_name": "battery voltage",
        "activated": "ok",
        "message": "Battery voltage 2.90V",
    },
    {
        "sub_system_name": "INVERTER",
        "error_name": "temperature",
        "activated": "active",
        "message": "Overtemperature",
    },
]
SCHEDULE = {
    "local_mode": True,
    "schedule_id": "00000000-0000-0000-0000-000000000000",
    "schedule": [
        {
            "id": 1,
            "from": NOW - 600,
            "to": NOW + 600,
            "type": 1,
            "params": {"setpoint": 6000},
        },
        {
            "id": 2,
            "from": NOW + 600,
            "to": NOW + 1800,
            "type": 2,
            "params": {"setpoint": 3000},
        },
    ],
}
STATUS = {
    "firmware": {"esp": "1.0.0", "efr": "2.0.0"},
    "ota_update_running": False,
    "wifi_status": {"rssi": -60, "connected": True},
    "mqtt_status": {"connected": True},
}
RESPONSES: dict[str, object] = {
    "/logs.json": LOGS,
    "/error_report.json": ERRORS,
    "/schedule.json": SCHEDULE,
    "/status.json": STATUS,
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load integrations from custom_components."""
    return


async def _fake_get_json(path: str, params: dict[str, str] | None = None) -> object:
    return RESPONSES[path]


@pytest.fixture
def mock_api() -> Generator[AsyncMock]:
    """Mock every HTTP call of the client. No network in tests."""
    with (
        patch(
            "custom_components.homevolt_extra.api.HomevoltExtraClient.async_get_json",
            new=AsyncMock(side_effect=_fake_get_json),
        ) as get_json,
        patch(
            "custom_components.homevolt_extra.api.HomevoltExtraClient.async_console",
            new=AsyncMock(return_value="executed successfully"),
        ),
    ):
        yield get_json
