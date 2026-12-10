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
    NodeFunction,
    ParseError,
    build_nodes_summary,
    build_schedule_command,
    console_failed,
    normalize_host,
    parse_ecu_sense,
    parse_errors,
    parse_logs,
    parse_node_metrics,
    parse_nodes,
    parse_schedule,
    parse_status,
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
        "lte_status": {
            "imei": "000000000000000",
            "imsi": "000000000000001",
            "cell_id": "ABC123",
            "band": "B20",
            "operator_name": "Test Operator",
        },
    }
    result = parse_status(data)
    assert result.lte_operator == "Test Operator"
    assert result.lte_imei == "000000000000000"
    assert result.lte_imsi == "000000000000001"
    assert result.lte_cell_id == "ABC123"
    assert result.lte_band == "B20"
    assert parse_status({}).lte_imei is None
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


NODES = [
    {
        "node_id": 1,
        "eui": "AA:BB:CC:01",
        "product_model": "Pulse",
        "version": "1.0",
        "available": True,
        "rssi": -70,
        "pdr": 99,
        "last_seen_ms": 1000,
    },
    {
        "node_id": 2,
        "eui": "aabbcc02",
        "product_model": "Pulse",
        "version": "1.0",
        "available": True,
        "rssi": -80,
        "pdr": 90,
        "last_seen_ms": 2000,
    },
    {
        "node_id": 3,
        "eui": "aabbcc03",
        "product_model": "CT",
        "available": False,
        "last_seen_ms": 2147483647,
    },
]
ECU_SENSE = [
    {"node_euid": "aabbcc01", "function": 2, "function_name": "grid"},
    {"node_euid": "AA-BB-CC-02", "function": 1, "function_name": "Solar"},
    {"node_euid": "aabbcc03", "function": 0, "function_name": "unspecified"},
]
METRICS = {
    "node": {
        "battery_voltage": 2.96,
        "temperature": 12.59,
        "avg_rssi": -76.22,
        "node_uptime": 100,
        "usb_power": False,
    },
    "hub": {},
    "packet_delivery_rate": 98,
}


def test_parse_nodes_and_functions() -> None:
    nodes = parse_nodes(NODES)
    assert [n.eui for n in nodes] == ["aabbcc01", "aabbcc02", "aabbcc03"]
    assert nodes[2].last_seen_ms is None
    functions = parse_ecu_sense(ECU_SENSE)
    assert functions["aabbcc01"] is NodeFunction.GRID
    assert functions["aabbcc02"] is NodeFunction.SOLAR
    assert functions["aabbcc03"] is NodeFunction.OTHER


def test_build_nodes_summary() -> None:
    metrics = {1: parse_node_metrics(METRICS)}
    summary = build_nodes_summary(
        parse_nodes(NODES), parse_ecu_sense(ECU_SENSE), metrics
    )
    assert set(summary.nodes) == {"grid", "solar", "aabbcc03"}
    grid = summary.nodes["grid"]
    assert grid.metrics is not None
    assert grid.metrics.battery_voltage == 2.96
    assert grid.metrics.packet_delivery_rate == 98
    assert summary.nodes["solar"].metrics is None


def test_duplicate_function_falls_back_to_eui() -> None:
    functions = {"aabbcc01": NodeFunction.GRID, "aabbcc02": NodeFunction.GRID}
    summary = build_nodes_summary(parse_nodes(NODES[:2]), functions, {})
    assert set(summary.nodes) == {"grid", "aabbcc02"}


def test_parse_nodes_bad_shape() -> None:
    with pytest.raises(ParseError):
        parse_nodes({"x": 1})
    with pytest.raises(ParseError):
        parse_node_metrics([])


def test_build_schedule_command() -> None:
    start = datetime(2026, 12, 15, 23, 0)
    end = datetime(2026, 12, 16, 7, 0)
    command = build_schedule_command(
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
    assert build_schedule_command("sched_set", "idle") == "sched_set 0"
    with pytest.raises(ValueError):
        build_schedule_command("sched_add", "idle", start=end, end=start)
    with pytest.raises(ValueError):
        build_schedule_command("sched_add", "nonsense")


def test_console_failed() -> None:
    assert console_failed("Error: invalid argument")
    assert not console_failed("> sched_clear\nexecuted successfully")


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
