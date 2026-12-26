"""Camera entity for Roost."""
from __future__ import annotations

from homeassistant.components.camera import Camera
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import RoostCoordinator
from .entity import RoostEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: RoostCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([RoostCamera(coordinator)])


class RoostCamera(RoostEntity, Camera):
    """Latest snapshot from Roost, with RTSP/HLS stream when configured."""

    _attr_translation_key = "snapshot"

    def __init__(self, coordinator: RoostCoordinator) -> None:
        RoostEntity.__init__(self, coordinator, "camera")
        Camera.__init__(self)

    @property
    def is_on(self) -> bool:
        return bool(self.camera.get("online", True))

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        preferred = self.camera.get("snapshot_url")
        if preferred and not str(preferred).startswith("/"):
            base = self.coordinator.client.base_url
            preferred = str(preferred)[len(base):] if str(preferred).startswith(base) else None
        return await self.coordinator.client.async_get_snapshot(preferred)

    async def stream_source(self) -> str | None:
        return self.camera.get("rtsp_url") or self.camera.get("hls_url")

    @property
    def extra_state_attributes(self) -> dict:
        last = self.birds.get("last_visit") or {}
        return {
            "rtsp_url": self.camera.get("rtsp_url"),
            "hls_url": self.camera.get("hls_url"),
            "last_bird_species": last.get("species"),
        }
