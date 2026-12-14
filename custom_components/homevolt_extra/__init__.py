"""Homevolt Extra: logs, errors, schedule and status from the Homevolt local API."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PLATFORMS, core_issue_id
from .coordinator import (
    HomevoltExtraConfigEntry,
    async_create_runtime_data,
    async_reload_on_core_update,
)
from .device import (
    async_cleanup_devices,
    async_node_device_removable,
    async_setup_parent_device,
)
from .services import async_setup_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register integration services."""
    async_setup_services(hass)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> bool:
    """Set up Homevolt Extra from a config entry."""
    entry.runtime_data = await async_create_runtime_data(hass, entry)
    async_setup_parent_device(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_cleanup_devices(hass, entry)
    async_reload_on_core_update(hass, entry)
    return True


async def async_remove_entry(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> None:
    """Remove the repair issue of a deleted entry."""
    ir.async_delete_issue(hass, DOMAIN, core_issue_id(entry.entry_id))


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry, device: DeviceEntry
) -> bool:
    """Allow removing a sensor node device that the hub no longer reports."""
    return async_node_device_removable(entry, device)


async def async_unload_entry(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
