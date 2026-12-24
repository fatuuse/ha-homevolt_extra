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
from .entity import (
    HomevoltExtraEntity,
    HomevoltExtraNodeEntity,
    async_setup_node_entities,
)
from .summaries import ErrorSummary, Node, NodesSummary, StatusSummary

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


NODE_BINARY: tuple[HomevoltExtraBinaryDescription[Node], ...] = (
    HomevoltExtraBinaryDescription(
        key="connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda node: node.available,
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
        data = self.coordinator.data
        self._attr_is_on = (
            None if data is None else self.entity_description.is_on_fn(data)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_from_data()
        super()._handle_coordinator_update()


class HomevoltExtraNodeBinarySensor(HomevoltExtraNodeEntity, BinarySensorEntity):
    """Binary sensor for one sensor node."""

    entity_description: HomevoltExtraBinaryDescription[Node]

    def __init__(
        self,
        coordinator: HomevoltExtraCoordinator[NodesSummary],
        description: HomevoltExtraBinaryDescription[Node],
        node: Node,
    ) -> None:
        """Initialise the binary sensor."""
        super().__init__(coordinator, description, node)
        self._update_from_data()

    def _update_from_data(self) -> None:
        node = self._node()
        self._attr_is_on = self.entity_description.is_on_fn(node) if node else None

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
    async_setup_node_entities(
        entry,
        NODE_BINARY,
        lambda description, node: description.is_on_fn(node) is not None,
        lambda description, node: HomevoltExtraNodeBinarySensor(
            data.nodes, description, node
        ),
        async_add_entities,
    )
