"""Sensors for Homevolt Extra."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .const import LOGS_FETCH_LIMIT
from .coordinator import HomevoltExtraConfigEntry, HomevoltExtraCoordinator
from .entity import (
    HomevoltExtraEntity,
    HomevoltExtraNodeEntity,
    async_setup_node_entities,
)
from .summaries import (
    SCHEDULE_MODES,
    UNKNOWN_MODE,
    ErrorSummary,
    LogSummary,
    Node,
    NodesSummary,
    ScheduleSummary,
    StatusSummary,
)

PARALLEL_UPDATES = 0

type Attributes = dict[str, object]


def _no_attributes(_: object) -> Attributes:
    return {}


@dataclass(frozen=True, kw_only=True)
class HomevoltExtraSensorDescription[T](SensorEntityDescription):
    """Sensor description with value and attribute functions."""

    value_fn: Callable[[T], StateType | datetime]
    attr_fn: Callable[[T], Attributes] = _no_attributes


def _log_attributes(data: LogSummary) -> Attributes:
    return {
        # Counts cover only the rows fetched, not the device's whole log.
        "window": LOGS_FETCH_LIMIT,
        **{level: count for level, count in data.levels.items()},
        "latest": [entry.as_dict() for entry in data.latest],
    }


def _error_attributes(data: ErrorSummary) -> Attributes:
    return {
        "summary": data.summary,
        "reported": data.reported,
        "errors": [entry.as_dict() for entry in data.active],
    }


def _schedule_attributes(data: ScheduleSummary) -> Attributes:
    return {
        "local_mode": data.local_mode,
        "schedule": [entry.as_dict() for entry in data.entries],
    }


LOG_SENSORS: tuple[HomevoltExtraSensorDescription[LogSummary], ...] = (
    HomevoltExtraSensorDescription(
        key="logs",
        translation_key="logs",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.total,
        attr_fn=_log_attributes,
    ),
    HomevoltExtraSensorDescription(
        key="log_errors",
        translation_key="log_errors",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.levels.get("error", 0),
    ),
    HomevoltExtraSensorDescription(
        key="log_warnings",
        translation_key="log_warnings",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.levels.get("warning", 0),
    ),
)

ERROR_SENSORS: tuple[HomevoltExtraSensorDescription[ErrorSummary], ...] = (
    HomevoltExtraSensorDescription(
        key="active_errors",
        translation_key="active_errors",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.active),
        attr_fn=_error_attributes,
    ),
)

SCHEDULE_SENSORS: tuple[HomevoltExtraSensorDescription[ScheduleSummary], ...] = (
    HomevoltExtraSensorDescription(
        key="schedule",
        translation_key="schedule",
        value_fn=lambda data: len(data.entries),
        attr_fn=_schedule_attributes,
    ),
    HomevoltExtraSensorDescription(
        key="schedule_mode",
        translation_key="schedule_mode",
        device_class=SensorDeviceClass.ENUM,
        options=[*SCHEDULE_MODES, UNKNOWN_MODE],
        value_fn=lambda data: data.current.mode if data.current else None,
    ),
    HomevoltExtraSensorDescription(
        key="schedule_setpoint",
        translation_key="schedule_setpoint",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.current.signed_setpoint if data.current else None,
    ),
    HomevoltExtraSensorDescription(
        key="schedule_next_start",
        translation_key="schedule_next_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda data: data.upcoming.start if data.upcoming else None,
    ),
)


def _node_signal(node: Node) -> StateType:
    if node.metrics and node.metrics.avg_rssi is not None:
        return node.metrics.avg_rssi
    return node.rssi


def _node_pdr(node: Node) -> StateType:
    if node.metrics and node.metrics.packet_delivery_rate is not None:
        return node.metrics.packet_delivery_rate
    return node.pdr


def _node_attributes(node: Node) -> Attributes:
    return {
        "node_id": node.node_id,
        "model": node.model,
        "firmware": node.version,
        "usb_power": node.metrics.usb_power if node.metrics else None,
    }


NODE_SENSORS: tuple[HomevoltExtraSensorDescription[Node], ...] = (
    HomevoltExtraSensorDescription(
        key="battery_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda n: n.metrics.battery_voltage if n.metrics else None,
        attr_fn=_node_attributes,
    ),
    HomevoltExtraSensorDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda n: n.metrics.temperature if n.metrics else None,
    ),
    HomevoltExtraSensorDescription(
        key="signal",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
        value_fn=_node_signal,
    ),
    HomevoltExtraSensorDescription(
        key="packet_delivery_rate",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_node_pdr,
    ),
)


def _modem_attributes(data: StatusSummary) -> Attributes:
    return {
        "imei": data.lte_imei,
        "imsi": data.lte_imsi,
        "cellid": data.lte_cell_id,
        "band": data.lte_band,
    }


STATUS_SENSORS: tuple[HomevoltExtraSensorDescription[StatusSummary], ...] = (
    HomevoltExtraSensorDescription(
        key="modem",
        translation_key="modem",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.lte_operator,
        attr_fn=_modem_attributes,
    ),
    HomevoltExtraSensorDescription(
        key="wifi_rssi",
        translation_key="wifi_rssi",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.wifi_rssi,
    ),
    HomevoltExtraSensorDescription(
        key="firmware_esp",
        translation_key="firmware_esp",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.firmware_esp,
    ),
    HomevoltExtraSensorDescription(
        key="firmware_efr",
        translation_key="firmware_efr",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.firmware_efr,
    ),
)


class HomevoltExtraSensor[T](HomevoltExtraEntity[T], SensorEntity):
    """Sensor that copies values from coordinator data on each update."""

    entity_description: HomevoltExtraSensorDescription[T]
    # Large lists are useful in the UI and charts but not in the database.
    # Identifiers stay out of the database too.
    _unrecorded_attributes = frozenset(
        {"latest", "errors", "schedule", "summary", "imei", "imsi"}
    )

    def __init__(
        self,
        coordinator: HomevoltExtraCoordinator[T],
        description: HomevoltExtraSensorDescription[T],
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, description)
        self._update_from_data()

    def _update_from_data(self) -> None:
        data = self.coordinator.data
        if data is None:
            # No successful refresh yet for this endpoint.
            self._attr_native_value = None
            self._attr_extra_state_attributes = {}
            return
        self._attr_native_value = self.entity_description.value_fn(data)
        self._attr_extra_state_attributes = self.entity_description.attr_fn(data)

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_from_data()
        super()._handle_coordinator_update()


class HomevoltExtraNodeSensor(HomevoltExtraNodeEntity, SensorEntity):
    """Sensor for one value of one sensor node."""

    entity_description: HomevoltExtraSensorDescription[Node]

    def __init__(
        self,
        coordinator: HomevoltExtraCoordinator[NodesSummary],
        description: HomevoltExtraSensorDescription[Node],
        node: Node,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, description, node)
        self._update_from_data()

    def _update_from_data(self) -> None:
        node = self._node()
        description = self.entity_description
        self._attr_native_value = description.value_fn(node) if node else None
        self._attr_extra_state_attributes = description.attr_fn(node) if node else {}

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_from_data()
        super()._handle_coordinator_update()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomevoltExtraConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    data = entry.runtime_data
    entities: list[SensorEntity] = [
        *(HomevoltExtraSensor(data.logs, d) for d in LOG_SENSORS),
        *(HomevoltExtraSensor(data.errors, d) for d in ERROR_SENSORS),
        *(HomevoltExtraSensor(data.schedule, d) for d in SCHEDULE_SENSORS),
        *(HomevoltExtraSensor(data.status, d) for d in STATUS_SENSORS),
    ]
    async_add_entities(entities)
    async_setup_node_entities(
        entry,
        NODE_SENSORS,
        lambda description, node: description.value_fn(node) is not None,
        lambda description, node: HomevoltExtraNodeSensor(
            data.nodes, description, node
        ),
        async_add_entities,
    )
