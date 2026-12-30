"""Manually request a refresh, with a conservative cooldown."""
import time
from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .device import overview_device

async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Refresh(entry.runtime_data, entry)])

class Refresh(CoordinatorEntity, ButtonEntity):
    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self._attr_name = f"{entry.title} Jetzt prüfen"
        self._attr_unique_id = f"{entry.entry_id}_refresh"
        self._attr_device_info = overview_device(entry)
    async def async_press(self):
        if time.monotonic() - self.coordinator.last_attempt >= 3600:
            await self.coordinator.async_request_refresh()
