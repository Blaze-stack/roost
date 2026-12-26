"""Binary sensors for Roost."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import RoostCoordinator
from .entity import RoostEntity


@dataclass(frozen=True, kw_only=True)
class RoostBinaryDescription(BinarySensorEntityDescription):
    value_fn: Callable[[RoostEntity], bool | None]


def _bool(value) -> bool | None:
    return None if value is None else bool(value)


BINARY_SENSORS: tuple[RoostBinaryDescription, ...] = (
    RoostBinaryDescription(
        key="online",
        translation_key="online",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda e: _bool(e.camera.get("online")),
    ),
    RoostBinaryDescription(
        key="charging",
        translation_key="charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
        value_fn=lambda e: _bool(e.camera.get("is_charging")),
    ),
    RoostBinaryDescription(
        key="solar",
        translation_key="solar",
        icon="mdi:solar-power",
        value_fn=lambda e: _bool(e.camera.get("is_solar")),
    ),
    RoostBinaryDescription(
        key="dormancy",
        translation_key="dormancy",
        icon="mdi:sleep",
        value_fn=lambda e: _bool(e.camera.get("dormancy_active")),
    ),
    RoostBinaryDescription(
        key="motion",
        translation_key="motion",
        device_class=BinarySensorDeviceClass.MOTION,
        value_fn=lambda e: _bool(e.camera.get("motion")),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: RoostCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(RoostBinarySensor(coordinator, desc) for desc in BINARY_SENSORS)


class RoostBinarySensor(RoostEntity, BinarySensorEntity):
    entity_description: RoostBinaryDescription

    def __init__(self, coordinator: RoostCoordinator, description: RoostBinaryDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self)
