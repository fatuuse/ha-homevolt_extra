"""Link Homevolt Extra entities to the device of the core Homevolt integration."""

from __future__ import annotations

from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

from .const import CONF_LINKED_DEVICE, CORE_DOMAIN, DOMAIN
from .coordinator import HomevoltExtraConfigEntry, async_get_core_entry
from .entity import node_key_from_device
from .summaries import normalize_host, pick_root_device

type Identifiers = set[tuple[str, str]]


def _core_identifiers(device: dr.DeviceEntry) -> Identifiers:
    return {ident for ident in device.identifiers if ident[0] == CORE_DOMAIN}


def _same_host(a: object, b: str) -> bool:
    if not isinstance(a, str):
        return False
    try:
        return normalize_host(a).lower() == normalize_host(b).lower()
    except ValueError:
        return False


@callback
def async_resolve_linked_identifiers(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> Identifiers | None:
    """Return identifiers of the core Homevolt device to attach to, if any."""
    dev_reg = dr.async_get(hass)

    if (device_id := entry.options.get(CONF_LINKED_DEVICE)) and (
        device := dev_reg.async_get(device_id)
    ):
        return _core_identifiers(device) or None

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
            return _core_identifiers(device) or None
    return None


@callback
def async_remove_own_device_if_unused(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> None:
    """Remove the standalone device once entities have moved to the core device."""
    if entry.runtime_data.linked_identifiers is None:
        return
    dev_reg = dr.async_get(hass)
    if device := dev_reg.async_get_device(identifiers={(DOMAIN, entry.entry_id)}):
        dev_reg.async_update_device(device.id, remove_config_entry_id=entry.entry_id)


@callback
def async_node_device_removable(
    entry: HomevoltExtraConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Return True for a node device whose node is no longer reported."""
    if (key := node_key_from_device(entry.entry_id, device)) is None:
        return False
    return key not in entry.runtime_data.nodes.data.nodes


@callback
def async_ensure_own_device(
    hass: HomeAssistant, entry: HomevoltExtraConfigEntry
) -> None:
    """Create the standalone device first, so node devices can sit under it."""
    if entry.runtime_data.linked_identifiers is not None:
        return
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name="Homevolt Extra",
        manufacturer="Tibber",
        model="Homevolt",
        configuration_url=f"http://{entry.runtime_data.host}",
    )
