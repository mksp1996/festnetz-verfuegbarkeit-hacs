import pathlib
import sys
import types
import unittest
from unittest.mock import patch, AsyncMock

path = pathlib.Path(__file__).parents[1] / "custom_components" / "festnetz_verfuegbarkeit"
package = types.ModuleType("festnetz_verfuegbarkeit")
package.__path__ = [str(path)]
sys.modules[package.__name__] = package
from festnetz_verfuegbarkeit import api, direct
from festnetz_verfuegbarkeit.telekom import Address, CaptchaRequired

ADDR = Address("12345", "Teststadt", "Teststraße", "1")
class TestParse(unittest.TestCase):
    def test_speed(self):
        self.assertEqual(api.speed("150 MBit/s"), 150)
        self.assertEqual(api.speed("2,5 Mbps"), 2.5)
        for val in (True, "NaN", -1, "unknown", float("inf")):
            self.assertIsNone(api.speed(val))
    def test_stiegeler(self):
        r = api.parse_stiegeler({"services":[{"name":"FTTH","downloadMbit":"100 MBit/s","uploadMbit":"50 MBit/s"}],"suggestions":[]})
        self.assertEqual((r.status,r.download_mbps,r.upload_mbps),("offered",100,50))
        self.assertEqual(api.parse_stiegeler({"services":[],"suggestions":[]}).status,"not_available")
        self.assertEqual(api.parse_stiegeler({"services":[],"suggestions":[{}]}).status,"unknown")
    def test_easybell(self):
        a = {"zipCode":"12345","city":"Teststadt","street":"Teststr.","houseNumber":"1"}
        p = {"address":a,"canOrder":True,"errorMessages":[],"results":[
             {"line":"vdsl","carrier":"1U1","bandwidth":{"download":{"maxBandwidthMbit":"100"},"upload":{"maxBandwidthMbit":"40"}}}]}
        r=direct.parse_easybell(p,ADDR)
        self.assertEqual((r.provider,r.status,r.download_mbps,r.upload_mbps),("easybell","offered",100,40))
        self.assertEqual(direct.parse_easybell({**p,"address":{**a,"houseNumber":"2"}},ADDR).status,"unknown")
        self.assertEqual(direct.parse_easybell({**p,"canOrder":False},ADDR).status,"not_available")
    def test_dg(self):
        a={"houseId":"one","zipcode":"12345","city":"Teststadt","street":"Teststraße","houseNumber":1,"houseNumberExtension":None,"isHappyFlow":True}
        p={"address":a,"projectIsBookable":True,"offers":[{"provider":"DGH","bandwidth":"1000"}]}
        r=direct.parse_dg(p,ADDR,"one")
        self.assertEqual((r.status,r.download_mbps,r.upload_mbps),("offered",1000,None))
        self.assertEqual(direct.parse_dg(p,ADDR,"other").status,"unknown")
    def test_inexio(self):
        r=direct.parse_inexio({"status":0,"isBookable":True,"isFtthAvailable":True,"isFttcAvailable":True})
        self.assertEqual((r.status,r.technology,r.download_mbps),("offered","fiber",None))
        self.assertEqual(direct.parse_inexio({"status":0,"isBookable":False}).status,"not_available")
        self.assertEqual(direct.parse_inexio({"status":1}).status,"unknown")
    def test_pick(self):
        self.assertIsNone(direct.pick([{"id":"one","text":"a"},{"id":"two","text":"a"}],lambda x:x["text"]=="a"))
        self.assertEqual(direct.pick([{"id":"one","text":"a"}]*2,lambda x:True)["id"],"one")

class TestCollect(unittest.IsolatedAsyncioTestCase):
    async def test_all_direct_sources_and_errors(self):
        with patch.object(api,"check_telekom",AsyncMock(side_effect=CaptchaRequired("test"))) as tel, \
             patch.object(api,"check_stiegeler",AsyncMock(return_value=[api.Result("stiegeler","Stiegeler","not_available")])) as sti, \
             patch.object(direct,"check_easybell",AsyncMock(return_value=[api.Result("easybell","Easybell","offered","dsl",100,40)])) as ea, \
             patch.object(direct,"check_dg",AsyncMock(return_value=[api.Result("deutsche_glasfaser","Deutsche Glasfaser","unknown")])) as dg, \
             patch.object(direct,"check_inexio",AsyncMock(return_value=[api.Result("inexio","inexio","offered","fiber")])) as ix, \
             patch.object(direct,"check_ewe",AsyncMock(return_value=[api.Result("ewe","EWE","offered","fiber",1000)])) as ewe:
            data=await api.collect(ADDR,{"telekom":False,"stiegeler":False,"enable_comparison":True,"apify_token":"old"})
        for mock in (tel,sti,ea,dg,ix,ewe):
            mock.assert_awaited_once_with(ADDR)
        self.assertEqual(data["sources"]["telekom"],"captcha_required")
        self.assertEqual(data["providers"]["vodafone"]["status"],"not_checked")
        self.assertNotIn("check24_apify",data["sources"])
        self.assertEqual(data["providers"]["easybell"]["download_mbps"],100)

    async def test_preferred_telekom_fiber(self):
        from datetime import datetime, timezone
        from festnetz_verfuegbarkeit.telekom import Availability
        data = Availability(250000, 40000, datetime.now(timezone.utc), fiber_offered=True,
                            fiber_downstream=2000000, fiber_upstream=1000000, tmap_fiber_available=True,
                            fiber_source="tmap")
        with patch.object(api.telekom, "async_check", AsyncMock(return_value=data)):
            result = (await api.check_telekom(ADDR))[0]
        self.assertEqual((result.technology, result.download_mbps, result.upload_mbps), ("fiber", 2000, 1000))

class TestEWE(unittest.TestCase):
    def test_ewe(self):
        r=direct.parse_ewe({"products":[{"productType":"LWL","itemName":"Glasfaser 1000 Standard","priceOnRequest":False}]})
        self.assertEqual((r.status,r.download_mbps,r.upload_mbps),("offered",1000,None))
        self.assertEqual(direct.parse_ewe({"products":[],"errorCode":"NoProducts"}).status,"unknown")
        self.assertEqual(direct.parse_ewe({"products":[],"isPrePreMarketing":True}).status,"unknown")
