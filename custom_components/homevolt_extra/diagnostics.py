"""Diagnostics for Homevolt Extra. No host, credentials or log text."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .coordinator import HomevoltExtraConfigEntry

TO_REDACT = {CONF_HOST, CONF_PASSWORD, CONF_USERNAME}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data = entry.runtime_data
    status = data.status.data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "logs": {
            "last_update_success": data.logs.last_update_success,
            "total": data.logs.data.total,
            "levels": dict(data.logs.data.levels),
        },
        "errors": {
            "last_update_success": data.errors.last_update_success,
            "reported": data.errors.data.reported,
            "active": len(data.errors.data.active),
            "pulse_voltages": dict(data.errors.data.pulse_voltages),
        },
        "schedule": {
            "last_update_success": data.schedule.last_update_success,
            "local_mode": data.schedule.data.local_mode,
            "entries": [e.as_dict() for e in data.schedule.data.entries],
        },
        "status": {
            "last_update_success": data.status.last_update_success,
            "firmware_esp": status.firmware_esp,
            "firmware_efr": status.firmware_efr,
            "wifi_rssi": status.wifi_rssi,
            "wifi_connected": status.wifi_connected,
            "mqtt_connected": status.mqtt_connected,
            "ota_update_running": status.ota_update_running,
        },
    }
