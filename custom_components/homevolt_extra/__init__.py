"""Homevolt Extra: logs, errors, schedule and status from the Homevolt local API."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PLATFORMS
from .coordinator import (
    HomevoltExtraConfigEntry,
    async_create_runtime_data,
    async_reload_on_core_update,
)
from .device import async_remove_own_device_if_unused, async_resolve_linked_identifiers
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
    entry.runtime_data.linked_identifiers = async_resolve_linked_identifiers(
        hass, entry
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_remove_own_device_if_unused(hass, entry)
    async_reload_on_core_update(hass, entry)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
