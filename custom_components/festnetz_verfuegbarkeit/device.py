"""Stable virtual devices, one per provider and one for the overview."""
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN


def overview_device(entry):
    """Share one overview device across summary sensors and the refresh button."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}:overview")},
        name=f"{entry.title} Übersicht",
        manufacturer="Festnetz-Verfügbarkeit",
        model="Virtuelle Standortübersicht",
    )


def provider_device(entry, provider, name, url=None):
    """Use a stable provider key, scoped to this config entry (address)."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}:provider:{provider}")},
        name=f"{entry.title} {name}",
        manufacturer=name,
        model="Virtuelle Festnetz-Verfügbarkeitsprüfung",
        configuration_url=url,
    )
