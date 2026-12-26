"""Select entities for Roost."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, PIR_OPTIONS
from .coordinator import RoostCoordinator
from .entity import RoostEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: RoostCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([RoostPirSensitivity(coordinator)])


class RoostPirSensitivity(RoostEntity, SelectEntity):
    _attr_translation_key = "pir_sensitivity"
    _attr_icon = "mdi:motion-sensor"
    _attr_options = PIR_OPTIONS

    def __init__(self, coordinator: RoostCoordinator) -> None:
        super().__init__(coordinator, "pir_sensitivity")

    @property
    def current_option(self) -> str | None:
        value = self.settings.get("pir_sensitivity")
        if value == "mid":
            return "medium"
        return value if value in PIR_OPTIONS else None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_command("pir_sensitivity", option)
