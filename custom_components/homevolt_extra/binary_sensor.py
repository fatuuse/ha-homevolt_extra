"""Binary sensors for Homevolt Extra."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import HomevoltExtraConfigEntry, HomevoltExtraCoordinator
from .entity import HomevoltExtraEntity
from .summaries import ErrorSummary, StatusSummary

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class HomevoltExtraBinaryDescription[T](BinarySensorEntityDescription):
    """Binary sensor description with a value function."""

    is_on_fn: Callable[[T], bool | None]


ERROR_BINARY: tuple[HomevoltExtraBinaryDescription[ErrorSummary], ...] = (
    HomevoltExtraBinaryDescription(
        key="problem",
        translation_key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda data: bool(data.active),
    ),
)

STATUS_BINARY: tuple[HomevoltExtraBinaryDescription[StatusSummary], ...] = (
    HomevoltExtraBinaryDescription(
        key="mqtt_connected",
        translation_key="mqtt_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda data: data.mqtt_connected,
    ),
    HomevoltExtraBinaryDescription(
        key="wifi_connected",
        translation_key="wifi_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda data: data.wifi_connected,
    ),
    HomevoltExtraBinaryDescription(
        key="ota_update_running",
        translation_key="ota_update_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda data: data.ota_update_running,
    ),
)


class HomevoltExtraBinarySensor[T](HomevoltExtraEntity[T], BinarySensorEntity):
    """Binary sensor that copies its value from coordinator data."""

    entity_description: HomevoltExtraBinaryDescription[T]

    def __init__(
        self,
        coordinator: HomevoltExtraCoordinator[T],
        description: HomevoltExtraBinaryDescription[T],
    ) -> None:
        """Initialise the binary sensor."""
        super().__init__(coordinator, description)
        self._update_from_data()

    def _update_from_data(self) -> None:
        self._attr_is_on = self.entity_description.is_on_fn(self.coordinator.data)

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_from_data()
        super()._handle_coordinator_update()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomevoltExtraConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up binary sensors."""
    data = entry.runtime_data
    entities: list[BinarySensorEntity] = [
        *(HomevoltExtraBinarySensor(data.errors, d) for d in ERROR_BINARY),
        *(HomevoltExtraBinarySensor(data.status, d) for d in STATUS_BINARY),
    ]
    async_add_entities(entities)
