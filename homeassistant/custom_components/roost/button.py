"""Buttons for Roost."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import RoostCoordinator
from .entity import RoostEntity


@dataclass(frozen=True, kw_only=True)
class RoostButtonDescription(ButtonEntityDescription):
    command: str
    value: str | None = None


BUTTONS: tuple[RoostButtonDescription, ...] = (
    RoostButtonDescription(
        key="audible_alarm",
        translation_key="audible_alarm",
        icon="mdi:alarm-bell",
        command="audible_alarm",
        value="trigger",
    ),
    RoostButtonDescription(
        key="stop_alarm",
        translation_key="stop_alarm",
        icon="mdi:alarm-bell-off",
        command="audible_alarm",
        value="stop",
    ),
    RoostButtonDescription(
        key="sleep_now",
        translation_key="sleep_now",
        icon="mdi:sleep",
        command="sleep_now",
    ),
    RoostButtonDescription(
        key="record_snapshot",
        translation_key="record_snapshot",
        icon="mdi:camera",
        command="record_snapshot",
    ),
    RoostButtonDescription(
        key="publish_discovery",
        translation_key="publish_discovery",
        icon="mdi:broadcast",
        command="publish_discovery",
        entity_category=EntityCategory.CONFIG,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: RoostCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(RoostButton(coordinator, desc) for desc in BUTTONS)


class RoostButton(RoostEntity, ButtonEntity):
    entity_description: RoostButtonDescription

    def __init__(self, coordinator: RoostCoordinator, description: RoostButtonDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        await self.coordinator.async_command(self.entity_description.command, self.entity_description.value)
