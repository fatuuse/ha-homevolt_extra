"""Config flow, setup and service tests against a real Home Assistant core."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homevolt_extra import async_remove_config_entry_device
from custom_components.homevolt_extra.api import (
    HomevoltExtraAuthError,
    HomevoltExtraConnectionError,
)
from custom_components.homevolt_extra.const import (
    CONF_CORE_ENTRY_ID,
    DOMAIN,
    core_issue_id,
)
from custom_components.homevolt_extra.repairs import async_create_fix_flow
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)

from .conftest import CONSOLE_OK, HOST, NODES, RESPONSES


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=HOST,
        data={CONF_HOST: HOST, CONF_USERNAME: "admin", CONF_PASSWORD: "test"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_user_flow_creates_entry(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """Manual setup creates an entry with a normalised host."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: f"http://{HOST}/", CONF_USERNAME: "admin", CONF_PASSWORD: "test"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == HOST


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (HomevoltExtraAuthError("401"), "invalid_auth"),
        (HomevoltExtraConnectionError("down"), "cannot_connect"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant, mock_api: AsyncMock, error: Exception, key: str
) -> None:
    """Auth and connection errors are shown in the form."""
    mock_api.side_effect = error
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_USERNAME: "admin"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": key}


def _device(
    hass: HomeAssistant, entry_id: str, identifier: tuple[str, str]
) -> dr.DeviceEntry | None:
    """Find a device of one config entry by identifier."""
    for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry_id):
        if identifier in device.identifiers:
            return device
    return None


def _core_entry(hass: HomeAssistant) -> MockConfigEntry:
    core = MockConfigEntry(
        domain="homevolt",
        title="Homevolt",
        unique_id="core-unique",
        data={CONF_HOST: HOST, CONF_PASSWORD: "core-pass"},
    )
    core.add_to_hass(hass)
    return core


async def test_link_flow_uses_core_entry(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """Linking stores only the core entry id."""
    core = _core_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "link"}
    )
    assert result["step_id"] == "link"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CORE_ENTRY_ID: core.entry_id}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_CORE_ENTRY_ID: core.entry_id}
    assert result["result"].unique_id == HOST


async def test_linked_entry_sets_up(hass: HomeAssistant, mock_api: AsyncMock) -> None:
    """A linked entry reads host and password from the core entry."""
    core = _core_entry(hass)
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOST, data={CONF_CORE_ENTRY_ID: core.entry_id}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.host == HOST


async def test_linked_entry_missing_core(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """A missing core entry gives a setup error."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOST, data={CONF_CORE_ENTRY_ID: "missing"}
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_reconfigure_to_link(hass: HomeAssistant, mock_api: AsyncMock) -> None:
    """Reconfigure switches a manual entry to a linked one."""
    entry = await _setup(hass)
    core = _core_entry(hass)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "link"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CORE_ENTRY_ID: core.entry_id}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {CONF_CORE_ENTRY_ID: core.entry_id}


async def test_setup_creates_entities(hass: HomeAssistant, mock_api: AsyncMock) -> None:
    """Setup creates entities with values from the API."""
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.LOADED

    assert hass.states.get("sensor.homevolt_extra_active_errors").state == "1"
    assert hass.states.get("binary_sensor.homevolt_extra_problem").state == "on"
    assert hass.states.get("sensor.pulse_grid_battery").state == "3.05"
    assert hass.states.get("sensor.pulse_solar_battery").state == "2.9"
    temperature = hass.states.get("sensor.pulse_grid_temperature")
    assert float(temperature.state) == 10.0
    connected = hass.states.get("binary_sensor.pulse_solar_connected")
    assert connected.state == "on"
    assert hass.states.get("sensor.homevolt_extra_errors_in_recent_logs").state == "1"
    assert hass.states.get("sensor.homevolt_extra_scheduled_mode").state == (
        "inverter_charge"
    )
    power = hass.states.get("sensor.homevolt_extra_scheduled_power")
    assert float(power.state) == 6000

    schedule = hass.states.get("sensor.homevolt_extra_schedule")
    assert schedule.state == "2"
    assert schedule.attributes["schedule"][1]["signed_setpoint"] == -3000

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_auth_error_starts_reauth(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """HTTP 401 at setup starts a reauth flow."""
    mock_api.side_effect = HomevoltExtraAuthError("401")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOST, data={CONF_HOST: HOST, CONF_USERNAME: "admin"}
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(flow["context"]["source"] == "reauth" for flow in flows)


async def test_console_command(hass: HomeAssistant, mock_api: AsyncMock) -> None:
    """The console service returns output and blocks reset."""
    entry = await _setup(hass)
    response = await hass.services.async_call(
        DOMAIN,
        "console_command",
        {"config_entry_id": entry.entry_id, "command": "sched_list"},
        blocking=True,
        return_response=True,
    )
    assert response == {"output": CONSOLE_OK}

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "console_command",
            {"config_entry_id": entry.entry_id, "command": "reset"},
            blocking=True,
        )


async def test_schedule_services(hass: HomeAssistant, mock_api: AsyncMock) -> None:
    """Schedule services send the expected console commands."""
    entry = await _setup(hass)
    console = entry.runtime_data.client.async_console
    await hass.services.async_call(
        DOMAIN,
        "add_schedule",
        {
            "config_entry_id": entry.entry_id,
            "mode": "inverter_charge",
            "start": "2026-12-15 23:00:00",
            "end": "2026-12-16 07:00:00",
            "max_charge": 3000,
            "max_soc": 80,
        },
        blocking=True,
    )
    console.assert_awaited_with(
        "sched_add 1 --from 2026-12-15T23:00:00 --to 2026-12-16T07:00:00"
        " -c 3000 --max 80"
    )
    await hass.services.async_call(
        DOMAIN,
        "set_schedule",
        {"config_entry_id": entry.entry_id, "mode": "idle"},
        blocking=True,
    )
    console.assert_awaited_with("sched_set 0")
    await hass.services.async_call(
        DOMAIN,
        "delete_schedule",
        {"config_entry_id": entry.entry_id, "schedule_id": 2},
        blocking=True,
    )
    console.assert_awaited_with("sched_del 2")
    await hass.services.async_call(
        DOMAIN, "clear_schedule", {"config_entry_id": entry.entry_id}, blocking=True
    )
    console.assert_awaited_with("sched_clear")

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "add_schedule",
            {
                "config_entry_id": entry.entry_id,
                "mode": "idle",
                "start": "2026-12-16 07:00:00",
                "end": "2026-12-15 23:00:00",
            },
            blocking=True,
        )


async def test_missing_core_creates_fixable_issue(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """A missing core entry raises a repair issue that can relink the entry."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOST, data={CONF_CORE_ENTRY_ID: "missing"}
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    issue_id = core_issue_id(entry.entry_id)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.is_fixable

    core = _core_entry(hass)
    flow = await async_create_fix_flow(hass, issue_id, issue.data)
    flow.hass = hass
    flow.issue_id = issue_id
    result = await flow.async_step_init()
    assert result["type"] is FlowResultType.FORM
    result = await flow.async_step_init({CONF_CORE_ENTRY_ID: core.entry_id})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.data == {CONF_CORE_ENTRY_ID: core.entry_id}


async def test_stale_node_device_can_be_removed(
    hass: HomeAssistant, mock_api: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only node devices that are no longer reported can be removed."""
    entry = await _setup(hass)
    solar = _device(hass, entry.entry_id, (DOMAIN, f"{entry.entry_id}_node_solar"))
    main = _device(hass, entry.entry_id, (DOMAIN, entry.entry_id))

    assert solar is not None
    assert main is not None
    assert solar.via_device_id == main.id
    assert not await async_remove_config_entry_device(hass, entry, solar)
    assert not await async_remove_config_entry_device(hass, entry, main)

    monkeypatch.setitem(RESPONSES, "/nodes.json", NODES[:1])
    await entry.runtime_data.nodes.async_refresh()
    assert await async_remove_config_entry_device(hass, entry, solar)


async def test_entities_attach_to_core_device(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """Linked entities sit on the core device without adding this entry to it."""
    core = _core_entry(hass)
    core_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=core.entry_id,
        identifiers={("homevolt", "core-unique_ems")},
        name="Homevolt",
    )
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=HOST, data={CONF_CORE_ENTRY_ID: core.entry_id}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    ent_reg = er.async_get(hass)
    errors = ent_reg.async_get("sensor.homevolt_active_errors")
    assert errors is not None
    assert errors.device_id == core_device.id
    # No device of this entry carries the core identifiers or the standalone id.
    for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id):
        assert any(i[0] == DOMAIN for i in device.identifiers)
        assert (DOMAIN, entry.entry_id) not in device.identifiers
    grid = _device(hass, entry.entry_id, (DOMAIN, f"{entry.entry_id}_node_grid"))
    assert grid is not None
    assert grid.via_device_id == core_device.id


async def test_optional_endpoint_failure_does_not_block_setup(
    hass: HomeAssistant, mock_api: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Setup succeeds when an optional endpoint fails; its entities follow later."""
    original = mock_api.side_effect

    async def nodes_down(path: str, params: dict[str, str] | None = None) -> object:
        if path == "/nodes.json":
            raise HomevoltExtraConnectionError("down")
        return await original(path, params)

    mock_api.side_effect = nodes_down
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.homevolt_extra_active_errors").state == "1"
    assert hass.states.get("sensor.pulse_grid_battery") is None

    mock_api.side_effect = original
    await entry.runtime_data.nodes.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.pulse_grid_battery").state == "3.05"


async def test_required_endpoint_failure_retries_setup(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """A failing error report (the required endpoint) retries setup."""
    mock_api.side_effect = HomevoltExtraConnectionError("down")
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=HOST,
        data={CONF_HOST: HOST, CONF_USERNAME: "admin", CONF_PASSWORD: "test"},
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_ecu_sense_failure_keeps_node_ids(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """A failing /ecu_sense.json reuses the last map; no duplicate node devices."""
    entry = await _setup(hass)
    devices_before = {
        d.id
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    }
    original = mock_api.side_effect

    async def ecu_sense_down(path: str, params: dict[str, str] | None = None) -> object:
        if path == "/ecu_sense.json":
            raise HomevoltExtraConnectionError("down")
        return await original(path, params)

    mock_api.side_effect = ecu_sense_down
    await entry.runtime_data.nodes.async_refresh()
    await hass.async_block_till_done()
    assert entry.runtime_data.nodes.last_update_success
    assert set(entry.runtime_data.nodes.data.nodes) == {"grid", "solar"}
    devices_after = {
        d.id
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    }
    assert devices_after == devices_before


async def test_ecu_sense_never_mapped_waits(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """Without any node map yet, nodes stay unavailable instead of wrong ids."""
    original = mock_api.side_effect

    async def ecu_sense_down(path: str, params: dict[str, str] | None = None) -> object:
        if path == "/ecu_sense.json":
            raise HomevoltExtraConnectionError("down")
        return await original(path, params)

    mock_api.side_effect = ecu_sense_down
    entry = await _setup(hass)
    assert not entry.runtime_data.nodes.last_update_success
    assert hass.states.get("sensor.pulse_grid_battery") is None
    ent_reg = er.async_get(hass)
    assert not [
        e
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        if "_node_" in e.unique_id
    ]


async def test_reconfigure_manual_new_ip(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """Reconfigure accepts a new IP and moves the unique id with it."""
    entry = await _setup(hass)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: "192.0.2.20", CONF_USERNAME: "admin", CONF_PASSWORD: "test"},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "192.0.2.20"
    assert entry.unique_id == "192.0.2.20"


async def test_reconfigure_refuses_host_of_other_entry(
    hass: HomeAssistant, mock_api: AsyncMock
) -> None:
    """Reconfigure must not take over a host that another entry uses."""
    other = MockConfigEntry(
        domain=DOMAIN, unique_id="192.0.2.30", data={CONF_HOST: "192.0.2.30"}
    )
    other.add_to_hass(hass)
    entry = await _setup(hass)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: "192.0.2.30", CONF_USERNAME: "admin", CONF_PASSWORD: "test"},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.unique_id == HOST
