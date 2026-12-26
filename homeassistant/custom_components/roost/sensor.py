"""Sensors for Roost."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfInformation,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import RoostCoordinator
from .entity import RoostEntity


@dataclass(frozen=True, kw_only=True)
class RoostSensorDescription(SensorEntityDescription):
    value_fn: Callable[[RoostEntity], Any]
    attrs_fn: Callable[[RoostEntity], dict[str, Any]] | None = None


def _last_species(entity: RoostEntity) -> str | None:
    last = entity.birds.get("last_visit") or {}
    return last.get("species") or entity.birds.get("last_bird_species")


def _last_species_attrs(entity: RoostEntity) -> dict[str, Any]:
    last = entity.birds.get("last_visit") or {}
    return {
        "visit_id": last.get("id"),
        "timestamp": last.get("timestamp"),
        "confidence": last.get("confidence"),
        "verified": last.get("verified"),
        "snapshot_url": last.get("snapshot_url"),
    }


SENSORS: tuple[RoostSensorDescription, ...] = (
    RoostSensorDescription(
        key="battery_level",
        translation_key="battery_level",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda e: e.camera.get("battery_level"),
    ),
    RoostSensorDescription(
        key="solar_voltage",
        translation_key="solar_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda e: e.camera.get("solar_voltage"),
    ),
    RoostSensorDescription(
        key="wifi_rssi",
        translation_key="wifi_rssi",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda e: e.camera.get("wifi_rssi"),
    ),
    RoostSensorDescription(
        key="sd_free",
        translation_key="sd_free",
        native_unit_of_measurement=UnitOfInformation.MEGABYTES,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda e: e.camera.get("sd_free_mb"),
    ),
    RoostSensorDescription(
        key="sd_used",
        translation_key="sd_used",
        native_unit_of_measurement=UnitOfInformation.MEGABYTES,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda e: e.camera.get("sd_used_mb"),
    ),
    RoostSensorDescription(
        key="today_bird_visits",
        translation_key="today_bird_visits",
        icon="mdi:bird",
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda e: e.birds.get("today_visits"),
    ),
    RoostSensorDescription(
        key="today_species_count",
        translation_key="today_species_count",
        icon="mdi:counter",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda e: e.birds.get("today_species_count"),
        attrs_fn=lambda e: {"top_species_today": e.birds.get("top_species_today") or []},
    ),
    RoostSensorDescription(
        key="last_bird_species",
        translation_key="last_bird_species",
        icon="mdi:bird",
        value_fn=_last_species,
        attrs_fn=_last_species_attrs,
    ),
    RoostSensorDescription(
        key="pending_reviews",
        translation_key="pending_reviews",
        icon="mdi:clipboard-alert-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda e: e.birds.get("pending_review_count"),
    ),
    RoostSensorDescription(
        key="last_seen",
        translation_key="last_seen",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda e: e.camera.get("last_seen"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: RoostCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(RoostSensor(coordinator, desc) for desc in SENSORS)


class RoostSensor(RoostEntity, SensorEntity):
    entity_description: RoostSensorDescription

    def __init__(self, coordinator: RoostCoordinator, description: RoostSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        value = self.entity_description.value_fn(self)
        if self.entity_description.device_class == SensorDeviceClass.TIMESTAMP and isinstance(value, str):
            from homeassistant.util import dt as dt_util

            return dt_util.parse_datetime(value)
        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self)
