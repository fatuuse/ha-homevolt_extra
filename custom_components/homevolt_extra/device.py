"""Devices: attach to the core Homevolt device, or own a standalone device.

Since Home Assistant 2026.8 a device belongs to exactly one config entry.
Entities are attached to the core Homevolt device through `device_entry`
(without adding this entry to that device), and node devices point at it
with `via_device_id`.
"""

from __future__ import annotations

from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

from .const import CONF_LINKED_DEVICE, CORE_DOMAIN, DOMAIN
from .coordinator import HomevoltExtraConfigEntry, async_get_core_entry
from .entity import node_key_from_device
from .summaries import normalize_host, pick_root_device


def _same_host(a: object, b: str) -> bool:
    if not isinstance(a, str):
        return False
    try:
        return normalize_host(a).lower() == normalize_host(b).lower()
    except ValueError:
        return False


@callback
def async_resolve_linked_device(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> dr.DeviceEntry | None:
    """Return the core Homevolt device to attach entities to, if any."""
    dev_reg = dr.async_get(hass)

    if device_id := entry.options.get(CONF_LINKED_DEVICE):
        device = dev_reg.async_get(device_id)
        if device is not None and any(i[0] == CORE_DOMAIN for i in device.identifiers):
            return device

    if linked_core := async_get_core_entry(hass, entry):
        candidates = [linked_core]
    else:
        candidates = hass.config_entries.async_entries(CORE_DOMAIN)
    for core_entry in candidates:
        if not _same_host(core_entry.data.get(CONF_HOST), entry.runtime_data.host):
            continue
        devices = dr.async_entries_for_config_entry(dev_reg, core_entry.entry_id)
        root = pick_root_device((d.id, d.via_device_id) for d in devices)
        if root and (device := dev_reg.async_get(root)):
            return device
    return None


def _own_device(
    dev_reg: dr.DeviceRegistry, entry: HomevoltExtraConfigEntry
) -> dr.DeviceEntry | None:
    """Return this entry's standalone device, if it exists."""
    identifier = (DOMAIN, entry.entry_id)
    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if identifier in device.identifiers:
            return device
    return None


@callback
def async_setup_parent_device(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> None:
    """Pick the device that entities and node devices attach to.

    Linked: the core Homevolt device. Otherwise: a standalone device, created
    now so node devices can point at it.
    """
    data = entry.runtime_data
    if linked := async_resolve_linked_device(hass, entry):
        data.linked_device_id = linked.id
        data.parent_device_id = linked.id
        return
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name="Homevolt Extra",
        manufacturer="Tibber",
        model="Homevolt",
        configuration_url=f"http://{data.host}",
    )
    data.linked_device_id = None
    data.parent_device_id = device.id


@callback
def async_cleanup_devices(hass: HomeAssistant, entry: HomevoltExtraConfigEntry) -> None:
    """Remove devices of this entry that no longer hold entities.

    - The standalone device, once entities are attached to the core device.
    - Copies of the core device. Before 2026.8 this entry was added to the
      core device; the registry migration split that into a device of this
      entry carrying only core identifiers.
    """
    dev_reg = dr.async_get(hass)
    linked = entry.runtime_data.linked_device_id is not None
    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        own_ids = [i for i in device.identifiers if i[0] == DOMAIN]
        is_core_copy = not own_ids
        is_standalone = (DOMAIN, entry.entry_id) in device.identifiers
        if is_core_copy or (linked and is_standalone):
            dev_reg.async_remove_device(device.id)


@callback
def async_node_device_removable(
    entry: HomevoltExtraConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Return True for a node device whose node is no longer reported."""
    if (key := node_key_from_device(entry.entry_id, device)) is None:
        return False
    nodes = entry.runtime_data.nodes.data
    # Unknown while nodes have never been fetched: keep the device.
    return nodes is not None and key not in nodes.nodes
