import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import patch, AsyncMock

# Isolate API modules from the HA-only package initializer.
path = pathlib.Path(__file__).parents[1] / "custom_components" / "festnetz_verfuegbarkeit"
package = types.ModuleType("festnetz_verfuegbarkeit")
package.__path__ = [str(path)]
sys.modules[package.__name__] = package
from festnetz_verfuegbarkeit import api
from festnetz_verfuegbarkeit.telekom import Address, CaptchaRequired

ADDR = Address("12345", "Teststadt", "Testweg", "1")

class TestParse(unittest.TestCase):
    def test_speed(self):
        self.assertEqual(api.speed("150 MBit/s"), 150)
        self.assertEqual(api.speed("2,5 Mbps"), 2.5)
        for val in (True, "NaN", -1, "unknown", float("inf")):
            self.assertIsNone(api.speed(val))

    def test_stiegeler(self):
        result = api.parse_stiegeler({"services":[{"name":"FTTH", "downloadMbit":"100 MBit/s","uploadMbit":"50 MBit/s"},
                  {"name":"DSL","downloadMbit":"200 MBit/s","uploadMbit":"10 MBit/s"}], "suggestions":[]})
        self.assertEqual((result.download_mbps, result.upload_mbps, result.technology), (200,10,"dsl"))
        self.assertEqual(api.parse_stiegeler({"services":[], "suggestions":[]}).status, "not_available")
        self.assertEqual(api.parse_stiegeler({"services":[], "suggestions":[{}]}).status, "unknown")
        with self.assertRaises(ValueError):
            api.parse_stiegeler({})

    def test_comparison(self):
        base = {"zip":"12345","city":"Teststadt","provider":"Vodafone", "isLTE5G":False}
        payload = [{**base, "speedMbit":"100", "tariffName":"DSL"}, {**base,"speedMbit":"1000", "tariffName":"Kabel"},
                   {**base,"provider":"O2","isLTE5G":True,"speedMbit":"9999"},
                   {**base,"provider":"Other","zip":"98765","speedMbit":"1000"}]
        rows = api.parse_comparison(payload, ADDR)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].technology, rows[0].download_mbps, rows[0].upload_mbps), ("cable",1000,None))

class TestCollect(unittest.IsolatedAsyncioTestCase):
    async def test_source_error_and_unknown(self):
        with patch.object(api, "check_telekom", AsyncMock(side_effect=CaptchaRequired("test"))):
            result = await api.collect(ADDR, {"telekom":True})
        self.assertEqual(result["sources"]["telekom"], "captcha_required")
        self.assertEqual(result["providers"]["telekom"]["status"], "unknown")
        self.assertEqual(result["providers"]["vodafone"]["status"], "not_checked")

    async def test_comparison_opt_in(self):
        mock = AsyncMock(return_value=[api.Result("new_isp", "New ISP","offered","fiber",500,None,"check24_apify")])
        with patch.object(api, "check_comparison", mock):
            await api.collect(ADDR, {"telekom":False,"apify_token":"test"})
            mock.assert_not_awaited()
            result = await api.collect(ADDR, {"telekom":False,"enable_comparison":True,"apify_token":"test"})
        self.assertEqual(result["providers"]["new_isp"]["status"], "offered")
        self.assertEqual(result["providers"]["1und1"]["status"], "not_checked")

class TestTelekom(unittest.IsolatedAsyncioTestCase):
    async def test_preferred_fiber_bandwidth(self):
        from datetime import datetime, timezone
        from festnetz_verfuegbarkeit.telekom import Availability
        data = Availability(250000, 40000, datetime.now(timezone.utc), fiber_offered=True,
                            fiber_downstream=2000000, fiber_upstream=1000000, tmap_fiber_available=True,
                            fiber_source="tmap")
        with patch.object(api.telekom, "async_check", AsyncMock(return_value=data)):
            result = (await api.check_telekom(ADDR))[0]
        self.assertEqual((result.technology, result.download_mbps, result.upload_mbps), ("fiber", 2000, 1000))
