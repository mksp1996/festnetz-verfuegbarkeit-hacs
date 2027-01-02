"""Summary plus dynamically discovered provider entities."""
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfDataRate
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .api import CATALOG
from .device import overview_device, provider_device

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    known = set()
    async_add_entities([Summary(coordinator, entry, "available_count"), Summary(coordinator, entry, "sources"),
                        Summary(coordinator, entry, "checked_at"), Summary(coordinator, entry, "failed_count")])
    def add_new():
        providers = coordinator.data["providers"] if coordinator.data else {}
        new = []
        for key in sorted(set(providers) - known):
            known.add(key)
            new.extend(ProviderSensor(coordinator, entry, key, field, providers[key]["name"])
                       for field in ("status", "download_mbps", "upload_mbps", "technology"))
        if new:
            async_add_entities(new)
    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))

class Base(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = False
    def __init__(self, coordinator, entry, key, label):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = f"{entry.title} {label}"

class Summary(Base):
    def __init__(self, coordinator, entry, key):
        self.key = key
        super().__init__(coordinator, entry, key, {"available_count":"Anbieter mit Angebot", "sources":"Datenquellen", "checked_at":"Letzter Prüfversuch", "failed_count":"Anbieter ohne Prüfergebnis"}[key])
        self._attr_device_info = overview_device(entry)
        if key == "checked_at":
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
    @property
    def native_value(self):
        data = self.coordinator.data
        if self.key == "checked_at":
            return data["checked_at"]
        if self.key == "failed_count":
            return sum(value not in ("ok", "manual") for value in data["sources"].values())
        if self.key == "sources":
            states = list(data["sources"].values())
            return "ok" if states and all(x == "ok" for x in states) else "partial" if any(x in ("ok", "manual") for x in states) else "error"
        if not any(x in ("ok", "manual") for x in data["sources"].values()):
            return None
        return sum(row["status"] == "offered" for row in data["providers"].values())
    @property
    def extra_state_attributes(self):
        if self.key == "available_count":
            return {"providers": list(self.coordinator.data["providers"].values()),
                    "scope": "reported_offers_only_not_complete_market"}
        if self.key == "failed_count":
            data = self.coordinator.data
            return {"providers": [{"provider": key, "name": CATALOG[key][0], "reason": reason,
                                   "check_url": CATALOG[key][1]}
                                  for key, reason in data["sources"].items() if reason not in ("ok", "manual")]}
        if self.key == "sources":
            return dict(self.coordinator.data["sources"])
        return {}

class ProviderSensor(Base):
    def __init__(self, coordinator, entry, provider, field, name):
        self.provider, self.field = provider, field
        labels = {"status":"Status", "download_mbps":"Download", "upload_mbps":"Upload", "technology":"Technik"}
        super().__init__(coordinator, entry, f"{provider}_{field}", f"{name} {labels[field]}")
        self._attr_device_info = provider_device(entry, provider, name, CATALOG.get(provider, ("", None))[1])
        if field in ("download_mbps", "upload_mbps"):
            self._attr_native_unit_of_measurement = UnitOfDataRate.MEGABITS_PER_SECOND
            self._attr_device_class = SensorDeviceClass.DATA_RATE
            self._attr_state_class = SensorStateClass.MEASUREMENT
    @property
    def native_value(self):
        row = self.coordinator.data["providers"].get(self.provider)
        return row.get(self.field) if row else ("unknown" if self.field == "status" else None)
    @property
    def extra_state_attributes(self):
        row = self.coordinator.data["providers"].get(self.provider, {})
        if self.field != "status":
            if self.field in ("download_mbps", "upload_mbps"):
                return {"source": row.get("source"), "detail": row.get("detail"), "evidence": row.get("evidence")}
            return {}
        return {"source":row.get("source"), "detail":row.get("detail"),
                "evidence":row.get("evidence"), "check_url":CATALOG.get(self.provider, ("", None))[1]}
