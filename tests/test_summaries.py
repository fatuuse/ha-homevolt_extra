"""Tests for summaries.py. No Home Assistant or network needed.

Run with pytest or directly: python3 tests/test_summaries.py
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
import sys

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components" / "homevolt_extra")
)

import pytest
from summaries import (
    ParseError,
    normalize_host,
    parse_errors,
    parse_logs,
    parse_schedule,
    parse_status,
    parse_voltage,
    pick_root_device,
    validate_command,
)

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
T0 = int(NOW.timestamp())


def test_normalize_host() -> None:
    assert normalize_host(" http://192.0.2.10/ ") == "192.0.2.10"
    assert normalize_host("homevolt.local/status.json") == "homevolt.local"
    with pytest.raises(ValueError):
        normalize_host("http://")


def test_parse_logs_bare_array() -> None:
    data = [
        {"timestamp": 1_000_000_000_000, "level": "error", "data": "old", "tag": "a"},
        {"timestamp": 1_000_000_100_000, "level": "info", "data": "new", "tag": "b"},
        {"timestamp": 1_000_000_050_000, "level": "WARNING", "data": "mid", "tag": "c"},
    ]
    result = parse_logs(data, max_entries=2)
    assert result.total == 3
    assert result.levels["error"] == 1
    assert result.levels["warning"] == 1
    assert result.levels["info"] == 1
    assert [e.message for e in result.latest] == ["new", "mid"]


def test_parse_logs_wrapped_object() -> None:
    result = parse_logs({"logs": [{"level": "info", "message": "x"}]})
    assert result.total == 1
    assert result.latest[0].message == "x"
    assert result.latest[0].time is None


def test_parse_logs_bad_shape_raises() -> None:
    with pytest.raises(ParseError):
        parse_logs({"something": 1})


def test_parse_errors_filter() -> None:
    data = [
        {"sub_system_name": "BMS", "error_name": "a", "message": "Battery voltage 52V"},
        {"sub_system_name": "Net", "error_name": "b", "message": "idle"},
        {"sub_system_name": "Net", "error_name": "c", "message": ""},
        {"sub_system_name": "Inv", "error_name": "d", "message": "Overtemperature"},
        {"sub_system_name": "Wifi", "error_name": "e", "message": "Link OK"},
    ]
    result = parse_errors(data)
    assert result.reported == 5
    assert [e.message for e in result.active] == ["Overtemperature"]
    assert result.summary == "Overtemperature"


def test_parse_errors_custom_filter_and_wrapped() -> None:
    data = {"errors": [{"message": "idle"}, {"message": "Fan fault"}]}
    result = parse_errors(data, ignore_exact=[], ignore_contains=["Fan"])
    assert [e.message for e in result.active] == ["idle"]


def test_parse_errors_summary_truncated() -> None:
    data = [{"message": "x" * 300}]
    assert len(parse_errors(data).summary) == 255


def test_parse_schedule() -> None:
    data = {
        "local_mode": True,
        "schedule_id": "00000000-0000-0000-0000-000000000000",
        "schedule": [
            {
                "id": 2,
                "from": T0 + 3600,
                "to": T0 + 7200,
                "type": 2,
                "params": {"setpoint": 3000},
            },
            {
                "id": 1,
                "from": T0 - 600,
                "to": T0 + 600,
                "type": 1,
                "params": {"setpoint": 6000},
            },
            {"id": 3, "from": T0 + 7200, "type": 0, "params": {}},
        ],
    }
    result = parse_schedule(data, NOW)
    assert result.local_mode is True
    assert [e.id for e in result.entries] == [1, 2, 3]
    assert result.current is not None and result.current.id == 1
    assert result.current.mode == "inverter_charge"
    assert result.current.signed_setpoint == 6000
    assert result.upcoming is not None and result.upcoming.id == 2
    assert result.upcoming.signed_setpoint == -3000
    assert result.entries[2].end is None
    assert result.entries[2].mode == "idle"
    assert (
        result.entries[1].as_dict()["start"] == (NOW + timedelta(hours=1)).isoformat()
    )


def test_parse_schedule_missing_end_filled_from_next() -> None:
    data = {
        "schedule": [
            {"from": T0, "type": 1, "params": {"setpoint": 1000}},
            {"from": T0 + 900, "type": 3, "params": {"setpoint": 0}},
        ]
    }
    result = parse_schedule(data, NOW)
    assert result.entries[0].end == NOW + timedelta(minutes=15)


def test_parse_schedule_empty_and_unknown_type() -> None:
    assert parse_schedule({"schedule": []}, NOW).entries == ()
    result = parse_schedule({"schedule": [{"from": T0, "type": 42}]}, NOW)
    assert result.entries[0].mode == "unknown"


def test_parse_schedule_bad_shape_raises() -> None:
    with pytest.raises(ParseError):
        parse_schedule({"local_mode": False}, NOW)
    with pytest.raises(ParseError):
        parse_schedule({"schedule": [{"type": 1}]}, NOW)


def test_parse_status() -> None:
    data = {
        "up_time": 1,
        "firmware": {"esp": "1.2.3", "efr": "4.5.6"},
        "ota_update_running": False,
        "wifi_status": {"rssi": -61, "connected": True, "ssid": "secret"},
        "mqtt_status": {"connected": True},
        "lte_status": {"imei": "000000000000000"},
    }
    result = parse_status(data)
    assert result.firmware_esp == "1.2.3"
    assert result.wifi_rssi == -61
    assert result.mqtt_connected is True
    assert result.ota_update_running is False
    with pytest.raises(ParseError):
        parse_status([])


def test_validate_command() -> None:
    assert validate_command("  sched_list ") == "sched_list"
    with pytest.raises(ValueError):
        validate_command("reset")
    with pytest.raises(ValueError):
        validate_command("RESET now")
    with pytest.raises(ValueError):
        validate_command("   ")


def test_pick_root_device() -> None:
    assert pick_root_device([("a", None)]) == "a"
    assert pick_root_device([("a", None), ("b", "a"), ("c", "a")]) == "a"
    assert pick_root_device([("a", None), ("b", None)]) is None
    assert pick_root_device([]) is None


def test_pulse_voltages_read_before_filter() -> None:
    data = [
        {
            "sub_system_name": "PULSE GRID",
            "error_name": "battery voltage",
            "message": "Battery voltage 3.05V",
        },
        {
            "sub_system_name": "PULSE SOLAR",
            "error_name": "Battery Voltage",
            "message": "Battery voltage 2,9",
        },
        {"sub_system_name": "PULSE GRID", "error_name": "rssi", "message": "RSSI -70"},
    ]
    result = parse_errors(data)
    assert result.pulse_voltages == {"grid": 3.05, "solar": 2.9}
    assert result.active == ()


def test_pulse_voltage_missing() -> None:
    assert parse_errors([{"message": "x"}]).pulse_voltages == {}
    assert parse_voltage("Battery voltage") is None


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
