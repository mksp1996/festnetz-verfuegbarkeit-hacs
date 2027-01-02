"""Check grouping and stable entity IDs with minimal HA API doubles."""
import importlib
import pathlib
import sys
import types
import unittest
from unittest.mock import patch


class CoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator


class SensorEntity:
    pass


class ButtonEntity:
    pass


def mock_module(name, **attrs):
    result = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(result, key, value)
    return result


class TestDevices(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        path = pathlib.Path(__file__).parents[1] / "custom_components" / "festnetz_verfuegbarkeit"
        package = types.ModuleType("festnetz_device_test")
        package.__path__ = [str(path)]
        ha = {
            "festnetz_device_test": package,
            "homeassistant": mock_module("homeassistant"),
            "homeassistant.components": mock_module("homeassistant.components"),
            "homeassistant.components.sensor": mock_module(
                "homeassistant.components.sensor", SensorEntity=SensorEntity,
                SensorDeviceClass=types.SimpleNamespace(TIMESTAMP="timestamp", DATA_RATE="data_rate"),
                SensorStateClass=types.SimpleNamespace(MEASUREMENT="measurement")),
            "homeassistant.components.button": mock_module("homeassistant.components.button", ButtonEntity=ButtonEntity),
            "homeassistant.const": mock_module("homeassistant.const",
                UnitOfDataRate=types.SimpleNamespace(MEGABITS_PER_SECOND="Mbit/s")),
            "homeassistant.helpers": mock_module("homeassistant.helpers"),
            "homeassistant.helpers.device_registry": mock_module("homeassistant.helpers.device_registry", DeviceInfo=dict),
            "homeassistant.helpers.update_coordinator": mock_module("homeassistant.helpers.update_coordinator", CoordinatorEntity=CoordinatorEntity),
        }
        self.modules = patch.dict(sys.modules, ha)
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.sensor = importlib.import_module("festnetz_device_test.sensor")
        self.button = importlib.import_module("festnetz_device_test.button")
        self.coordinator = types.SimpleNamespace(data={"providers": {"telekom": {"name": "Telekom"}}},
                                                  async_add_listener=lambda callback: lambda: None)
        self.entry = types.SimpleNamespace(entry_id="location-a", title="Festnetz",
                                           runtime_data=self.coordinator, async_on_unload=lambda callback: None)

    async def test_grouping(self):
        entities = []
        await self.sensor.async_setup_entry(None, self.entry, entities.extend)
        await self.button.async_setup_entry(None, self.entry, entities.extend)
        groups = {}
        for entity in entities:
            device = next(iter(entity._attr_device_info["identifiers"]))
            groups.setdefault(device, set()).add(entity._attr_unique_id)
        self.assertEqual(groups, {
            ("festnetz_verfuegbarkeit", "location-a:overview"): {
                "location-a_available_count", "location-a_sources", "location-a_checked_at", "location-a_failed_count", "location-a_refresh"},
            ("festnetz_verfuegbarkeit", "location-a:provider:telekom"): {
                "location-a_telekom_status", "location-a_telekom_download_mbps",
                "location-a_telekom_upload_mbps", "location-a_telekom_technology"},
        })

    def test_device_ids_differ_by_address_and_provider(self):
        first = self.sensor.ProviderSensor(self.coordinator, self.entry, "telekom", "status", "Telekom")
        second = self.sensor.ProviderSensor(self.coordinator, self.entry, "vodafone", "status", "Vodafone")
        other_entry = types.SimpleNamespace(entry_id="location-b", title="Festnetz")
        third = self.sensor.ProviderSensor(self.coordinator, other_entry, "telekom", "status", "Telekom")
        ids = {next(iter(entity._attr_device_info["identifiers"])) for entity in (first, second, third)}
        self.assertEqual(len(ids), 3)
        self.assertEqual(first._attr_name, "Festnetz Telekom Status")
        self.assertEqual(first._attr_unique_id, "location-a_telekom_status")

    def test_failure_overview_excludes_confirmed_negative_and_manual(self):
        self.coordinator.data["sources"]={"telekom":"ok","vodafone":"captcha_required",
                                          "1und1":"direct_access_http_403","htp":"manual"}
        entity=self.sensor.Summary(self.coordinator,self.entry,"failed_count")
        self.assertEqual(entity.native_value,2)
        self.assertEqual({row["provider"] for row in entity.extra_state_attributes["providers"]},{"vodafone","1und1"})
