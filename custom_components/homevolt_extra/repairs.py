"""Repair flows for Homevolt Extra."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import CONF_CORE_ENTRY_ID, CORE_DOMAIN, DOMAIN
from .coordinator import credentials_from_core


class CoreEntryMissingRepairFlow(RepairsFlow):
    """Link a Homevolt Extra entry to another built-in Homevolt entry."""

    def __init__(self, entry_id: str) -> None:
        """Initialise the flow."""
        self._entry_id = entry_id

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> FlowResult:
        """Pick a built-in Homevolt entry."""
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None or entry.domain != DOMAIN:
            return self.async_abort(reason="entry_removed")
        cores = self.hass.config_entries.async_entries(CORE_DOMAIN)
        if not cores:
            return self.async_abort(reason="no_core_entries")

        if user_input is not None:
            core = self.hass.config_entries.async_get_entry(
                user_input[CONF_CORE_ENTRY_ID]
            )
            if core is not None and core.domain == CORE_DOMAIN:
                try:
                    host = credentials_from_core(core).host
                except (KeyError, ValueError):
                    return self.async_abort(reason="invalid_host")
                if any(
                    other.unique_id == host and other.entry_id != entry.entry_id
                    for other in self.hass.config_entries.async_entries(DOMAIN)
                ):
                    return self.async_abort(reason="already_configured")
                self.hass.config_entries.async_update_entry(
                    entry, data={CONF_CORE_ENTRY_ID: core.entry_id}, unique_id=host
                )
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_create_entry(data={})

        schema = vol.Schema(
            {
                vol.Required(CONF_CORE_ENTRY_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value=c.entry_id, label=c.title)
                            for c in cores
                        ],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Create the fix flow for an issue."""
    return CoreEntryMissingRepairFlow(str((data or {}).get("entry_id", "")))
