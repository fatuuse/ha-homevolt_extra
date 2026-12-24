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
    logs, errors = data.logs.data, data.errors.data
    schedule, status, nodes = data.schedule.data, data.status.data, data.nodes.data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "logs": {
            "last_update_success": data.logs.last_update_success,
            "total": logs.total if logs else None,
            "levels": dict(logs.levels) if logs else None,
        },
        "errors": {
            "last_update_success": data.errors.last_update_success,
            "reported": errors.reported if errors else None,
            "active": len(errors.active) if errors else None,
        },
        "schedule": {
            "last_update_success": data.schedule.last_update_success,
            "local_mode": schedule.local_mode if schedule else None,
            "entries": [e.as_dict() for e in schedule.entries] if schedule else None,
        },
        "nodes": [
            {
                "key": key if node.function != "other" else "other",
                "function": node.function,
                "model": node.model,
                "version": node.version,
                "available": node.available,
                "last_seen_ms": node.last_seen_ms,
                "has_metrics": node.metrics is not None,
                "battery_voltage": node.metrics.battery_voltage
                if node.metrics
                else None,
            }
            for key, node in (nodes.nodes.items() if nodes else ())
        ],
        "status": {
            "last_update_success": data.status.last_update_success,
            "firmware_esp": status.firmware_esp if status else None,
            "firmware_efr": status.firmware_efr if status else None,
            "wifi_rssi": status.wifi_rssi if status else None,
            "wifi_connected": status.wifi_connected if status else None,
            "mqtt_connected": status.mqtt_connected if status else None,
            "ota_update_running": status.ota_update_running if status else None,
        },
    }
