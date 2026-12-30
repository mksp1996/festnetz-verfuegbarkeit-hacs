"""Festnetz-Verfügbarkeit."""
from datetime import timedelta
import time
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from .api import collect, telekom
from .const import DOMAIN, PLATFORMS, DEFAULT_INTERVAL

class Coordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        import logging
        self.settings = dict(entry.data)
        self.address = telekom.Address(**{key: self.settings.get(key, "") for key in
            ("postcode", "city", "street", "house_number", "house_number_suffix", "district")})
        self.last_attempt = 0.0
        super().__init__(hass, logging.getLogger(__name__), name=DOMAIN,
                         update_interval=timedelta(hours=self.settings.get("interval", DEFAULT_INTERVAL)))

    async def _async_update_data(self):
        self.last_attempt = time.monotonic()
        return await collect(self.address, self.settings)

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = Coordinator(hass, entry)
    # First refresh runs after the user consents in the configuration dialog.
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if entry.version == 1:
        data = dict(entry.data)
        for key in ('enable_comparison', 'apify_token', 'accept_comparison_cost', 'telekom', 'stiegeler'):
            data.pop(key, None)
        hass.config_entries.async_update_entry(entry, data=data, version=2)
    return entry.version == 2
