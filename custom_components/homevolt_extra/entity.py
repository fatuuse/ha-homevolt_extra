"""Base entity for Homevolt Extra."""

from __future__ import annotations

from homeassistant.const import CONF_HOST
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HomevoltExtraCoordinator


class HomevoltExtraEntity[T](CoordinatorEntity[HomevoltExtraCoordinator[T]]):
    """Common entity setup: name, unique id and device."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: HomevoltExtraCoordinator[T], description: EntityDescription
    ) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        if linked := entry.runtime_data.linked_identifiers:
            # Only identifiers: attach to the core device without renaming it.
            self._attr_device_info = DeviceInfo(identifiers=linked)
            return
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Homevolt Extra",
            manufacturer="Tibber",
            model="Homevolt",
            configuration_url=f"http://{entry.data[CONF_HOST]}",
        )
