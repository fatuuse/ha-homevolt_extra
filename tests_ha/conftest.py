"""Fixtures for tests against a real Home Assistant core."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
import time
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
import pytest

from custom_components.homevolt_extra.const import DOMAIN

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
NODES = [
    {
        "node_id": 1,
        "eui": "aabbcc01",
        "product_model": "Pulse",
        "available": True,
        "rssi": -70,
        "pdr": 99,
        "last_seen_ms": 1000,
    },
    {
        "node_id": 2,
        "eui": "aabbcc02",
        "product_model": "Pulse",
        "available": True,
        "rssi": -80,
        "pdr": 90,
        "last_seen_ms": 2000,
    },
]
ECU_SENSE = [
    {"node_euid": "aabbcc01", "function_name": "grid"},
    {"node_euid": "aabbcc02", "function_name": "solar"},
]
NODE_METRICS = {
    "1": {
        "node": {"battery_voltage": 3.05, "temperature": 10.0, "avg_rssi": -70.0},
        "hub": {},
        "packet_delivery_rate": 99,
    },
    "2": {
        "node": {"battery_voltage": 2.9, "temperature": 11.0, "avg_rssi": -80.0},
        "hub": {},
        "packet_delivery_rate": 90,
    },
}
# Words like "errors" and "fail" must not be read as a failure.
CONSOLE_OK = (
    "> sched_list\n0 errors, fail-safe: off\n"
    "Command 'sched_list' executed successfully\n"
)
RESPONSES: dict[str, object] = {
    "/nodes.json": NODES,
    "/ecu_sense.json": ECU_SENSE,
    "/logs.json": LOGS,
    "/error_report.json": ERRORS,
    "/schedule.json": SCHEDULE,
    "/status.json": STATUS,
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load integrations from custom_components."""
    return


@pytest.fixture(autouse=True)
async def unload_loaded_entries(hass: HomeAssistant) -> AsyncGenerator[None]:
    """Unload entries before teardown so their timers are cancelled."""
    yield
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def _fake_get_json(path: str, params: dict[str, str] | None = None) -> object:
    if path == "/node_metrics.json":
        return NODE_METRICS[(params or {})["node_id"]]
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
            new=AsyncMock(return_value=CONSOLE_OK),
        ),
    ):
        yield get_json
