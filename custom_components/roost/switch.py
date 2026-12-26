"""Switches for Roost."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import RoostCoordinator
from .entity import RoostEntity


@dataclass(frozen=True, kw_only=True)
class RoostSwitchDescription(SwitchEntityDescription):
    command: str
    value_fn: Callable[[RoostEntity], bool | None]


SWITCHES: tuple[RoostSwitchDescription, ...] = (
    RoostSwitchDescription(
        key="sleep_schedule",
        translation_key="sleep_schedule",
        icon="mdi:sleep",
        command="dormancy_enabled",
        value_fn=lambda e: e.settings.get("sleep_plan_enabled"),
    ),
    RoostSwitchDescription(
        key="charge_auto_power_on",
        translation_key="charge_auto_power_on",
        icon="mdi:battery-charging-high",
        command="charge_auto_power_on",
        value_fn=lambda e: e.settings.get("charge_auto_power_on"),
    ),
    RoostSwitchDescription(
        key="white_light",
        translation_key="white_light",
        icon="mdi:light-flood-down",
        command="white_light",
        value_fn=lambda e: e.settings.get("white_light"),
    ),
    RoostSwitchDescription(
        key="magic_pix",
        translation_key="magic_pix",
        icon="mdi:weather-night",
        command="magic_pix",
        value_fn=lambda e: e.settings.get("magic_pix"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: RoostCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(RoostSwitch(coordinator, desc) for desc in SWITCHES)


class RoostSwitch(RoostEntity, SwitchEntity):
    entity_description: RoostSwitchDescription

    def __init__(self, coordinator: RoostCoordinator, description: RoostSwitchDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        value = self.entity_description.value_fn(self)
        return None if value is None else bool(value)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"applied_to_camera": bool(self.settings.get("applied_to_camera"))}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_command(self.entity_description.command, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_command(self.entity_description.command, False)
