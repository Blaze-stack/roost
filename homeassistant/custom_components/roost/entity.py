"""Base entity for Roost."""
from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import RoostCoordinator


class RoostEntity(CoordinatorEntity[RoostCoordinator]):
    """Common device info and data accessors."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: RoostCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._key = key
        data = coordinator.data or {}
        camera = data.get("camera") if isinstance(data.get("camera"), dict) else {}
        self._camera_name = str((camera or {}).get("name") or "birdfeeder")
        self._attr_unique_id = f"roost_{self._camera_name}_{key}"
        integrations = data.get("integrations") if isinstance(data.get("integrations"), dict) else {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"roost_{self._camera_name}")},
            name=f"Roost {self._camera_name}",
            manufacturer=MANUFACTURER,
            model=MODEL,
            sw_version=str((integrations or {}).get("server_version") or ""),
            configuration_url=coordinator.client.base_url,
        )

    def _section(self, name: str) -> dict[str, Any]:
        data = self.coordinator.data or {}
        section = data.get(name)
        return section if isinstance(section, dict) else {}

    @property
    def camera(self) -> dict[str, Any]:
        return self._section("camera")

    @property
    def settings(self) -> dict[str, Any]:
        return self._section("settings")

    @property
    def birds(self) -> dict[str, Any]:
        return self._section("birds")
