"""Base entity for Homevolt Extra."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace

from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntry, DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, NODE_DEVICE_SEPARATOR
from .coordinator import HomevoltExtraConfigEntry, HomevoltExtraCoordinator
from .summaries import Node, NodeFunction, NodesSummary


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
        if linked_id := entry.runtime_data.linked_device_id:
            # Attach to the core device without adding this entry to it.
            self.device_entry = dr.async_get(coordinator.hass).async_get(linked_id)
            return
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})


def node_description[D: EntityDescription](description: D, node: Node) -> D:
    """Return a per-node copy of a description.

    Grid and solar nodes get fixed keys, so their unique ids stay the same
    if the node is replaced. Other nodes are keyed by EUI.
    """
    # Unique ids keep the pre-device keys, so existing entities are kept.
    if node.function is NodeFunction.OTHER:
        key = f"node_{node.key}_{description.key}"
    else:
        key = f"pulse_{node.function}_{description.key}"
    return replace(description, key=key, translation_key=f"node_{description.key}")


def node_device_identifier(entry_id: str, node_key: str) -> tuple[str, str]:
    """Return the device identifier of a sensor node."""
    return (DOMAIN, f"{entry_id}{NODE_DEVICE_SEPARATOR}{node_key}")


def node_key_from_device(entry_id: str, device: DeviceEntry) -> str | None:
    """Return the node key of a node device of this entry, else None."""
    prefix = f"{entry_id}{NODE_DEVICE_SEPARATOR}"
    for domain, value in device.identifiers:
        if domain == DOMAIN and value.startswith(prefix):
            return value[len(prefix) :]
    return None


class HomevoltExtraNodeEntity(HomevoltExtraEntity[NodesSummary]):
    """Entity for one sensor node."""

    def __init__(
        self,
        coordinator: HomevoltExtraCoordinator[NodesSummary],
        description: EntityDescription,
        node: Node,
    ) -> None:
        """Initialise the node entity."""
        self._node_key = node.key
        super().__init__(coordinator, node_description(description, node))
        entry = coordinator.config_entry
        # A node is always its own device of this entry, so drop the link
        # to the core device that the base class may have set.
        self.device_entry = None
        if node.function is NodeFunction.OTHER:
            translation_key = "node"
        else:
            translation_key = f"pulse_{node.function}"
        self._attr_device_info = DeviceInfo(
            identifiers={node_device_identifier(entry.entry_id, node.key)},
            translation_key=translation_key,
            translation_placeholders={"node": str(node.node_id)},
            manufacturer="Tibber",
            model=node.model or None,
            sw_version=node.version,
            via_device_id=entry.runtime_data.parent_device_id,
        )

    @property
    def available(self) -> bool:
        """Return False when the node is no longer reported."""
        return super().available and self._node() is not None

    def _node(self) -> Node | None:
        data = self.coordinator.data
        return None if data is None else data.nodes.get(self._node_key)


@callback
def async_setup_node_entities[D: EntityDescription](
    entry: HomevoltExtraConfigEntry,
    descriptions: Sequence[D],
    has_value: Callable[[D, Node], bool],
    factory: Callable[[D, Node], Entity],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add node entities now and when new nodes show up."""
    coordinator = entry.runtime_data.nodes
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        if coordinator.data is None:
            # Nodes not fetched yet; entities are added after the first success.
            return
        new: list[Entity] = []
        for node in coordinator.data.nodes.values():
            for description in descriptions:
                marker = f"{node.key}:{description.key}"
                if marker in known or not has_value(description, node):
                    continue
                known.add(marker)
                new.append(factory(description, node))
        if new:
            async_add_entities(new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))
