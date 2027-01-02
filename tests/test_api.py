import pathlib
import sys
import types
import unittest
from unittest.mock import patch, AsyncMock

path = pathlib.Path(__file__).parents[1] / "custom_components" / "festnetz_verfuegbarkeit"
package = types.ModuleType("festnetz_verfuegbarkeit")
package.__path__ = [str(path)]
sys.modules[package.__name__] = package
from festnetz_verfuegbarkeit import api, direct, alternatives, supplements, pending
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
    def test_inexio_selectable_dsl_only(self):
        base = direct.parse_inexio({"status":0,"isBookable":True,"isFttcAvailable":True})
        def card(down, up, button):
            return f"""<div class="ftth-offers__tab-content">
              <p class="ftth-offers__plan-box"><span class="ftth-offers__plan-box__label">Download bis zu</span>
                <span class="ftth-offers__plan-box__value__text">{down} MBit/s</span></p>
              <p class="ftth-offers__plan-box"><span class="ftth-offers__plan-box__label">Upload bis zu</span>
                <span class="ftth-offers__plan-box__value__text">{up} MBit/s</span></p>
              <button {button}>Tarif auswählen</button></div>"""
        def payload(html):
            return {"status":0,"_template":"Offer/GetList","html":html}
        selectable = 'data-vcr-order="123" data-vcr-psi="456"'
        generic = card(100, 20, 'data-vrc-order-group="ixdsl-100000"')
        disabled = card(100, 20, selectable + " disabled")
        lower = card(25, 2, selectable)
        higher = card(60, 15, selectable)
        self.assertEqual(direct.parse_inexio_dsl_tariffs(payload(generic + disabled), base), base)
        result = direct.parse_inexio_dsl_tariffs(payload(generic + disabled + lower), base)
        self.assertEqual((result.download_mbps, result.upload_mbps), (25, 2))
        self.assertEqual(result.evidence["speed_basis"], "selectable_tariff_maximum")
        result = direct.parse_inexio_dsl_tariffs(payload(higher + lower), base)
        self.assertEqual((result.download_mbps, result.upload_mbps), (60, 15))
        self.assertEqual(direct.parse_inexio_dsl_tariffs({"status":1}, base), base)
        fiber = direct.parse_inexio({"status":0,"isBookable":True,"isFtthAvailable":True,"isFttcAvailable":True})
        self.assertEqual(direct.parse_inexio_dsl_tariffs(payload(higher), fiber), fiber)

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
             patch.object(direct,"check_ewe",AsyncMock(return_value=[api.Result("ewe","EWE","offered","fiber",1000)])) as ewe, \
             patch.object(direct,"check_htp",AsyncMock(return_value=[api.Result("htp","htp","unknown")])) as htp, \
             patch.object(alternatives,"check_netcologne",AsyncMock(return_value=[api.Result("netcologne","NetCologne","offered","fiber",1000)])) as nc, \
             patch.object(alternatives,"check_o2",AsyncMock(return_value=[api.Result("o2","O2","offered","dsl",250)])) as o2, \
             patch.object(alternatives,"check_wilhelm",AsyncMock(return_value=[api.Result("wilhelm_tel","wilhelm.tel","not_available")])) as wt, \
             patch.object(pending,"check_public_page",AsyncMock(side_effect=lambda key:[pending.incomplete(key,"captcha_required")])) as pp, \
             patch.object(pending,"check_1und1",AsyncMock(return_value=[pending.incomplete("1und1","direct_access_http_403")])) as one, \
             patch.object(pending,"check_dns_net",AsyncMock(return_value=[pending.incomplete("dns_net","direct_access_http_403")])) as dns:
            data=await api.collect(ADDR,{"telekom":False,"stiegeler":False,"enable_comparison":True,"apify_token":"old"})
        for mock in (tel,sti,ea,dg,ix,ewe,htp,nc,o2,wt):
            mock.assert_awaited_once_with(ADDR)
        self.assertEqual(data["sources"]["telekom"],"captcha_required")
        self.assertEqual(pp.await_count,4)
        one.assert_awaited_once_with(ADDR)
        dns.assert_awaited_once_with(ADDR)
        self.assertEqual(data["sources"]["dns_net"],"direct_access_http_403")
        self.assertEqual(len(data["providers"]),16)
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

class TestHTP(unittest.TestCase):
    def test_exact_address_and_rates(self):
        row = {"ZipCode":"12345", "City":"Teststadt (Mitte)", "Street":"Teststr.",
               "Housenumber":"1", "Area":"stock", "Technology":"Kupfer",
               "Products":[{"ProductKey":"pk_surf_2026","Available":True,"BandwidthInfos":{
                   "BandwidthInfo":[{"MaxBandwidthDown":"250000","MaxBandwidthUp":"40000"}]}}]}
        result = direct.parse_htp({"success":"true","response":row}, ADDR)
        self.assertEqual((result.status,result.technology,result.download_mbps,result.upload_mbps),("offered","dsl",250,40))
        self.assertEqual(direct.parse_htp({"success":"true","response":{**row,"Housenumber":"2"}},ADDR).status,"unknown")
        self.assertEqual(direct.parse_htp({"success":"true","response":{**row,"Area":"buildup"}},ADDR).status,"not_available")
        self.assertEqual(direct.parse_htp({"success":"true","response":{**row,"Products":[]}},ADDR).status,"unknown")

class TestDirectDiagnostics(unittest.IsolatedAsyncioTestCase):
    async def test_ewe_city_missing_not_district_required(self):
        with patch.object(direct,"ewe_post",AsyncMock(return_value=[])):
            result = (await direct.check_ewe(ADDR))[0]
        self.assertEqual(result.detail,"city_not_found")
    async def test_ewe_ambiguous_district(self):
        with patch.object(direct,"ewe_post",AsyncMock(return_value=[
            {"cityName":"Teststadt","cityPart":"A"},{"cityName":"Teststadt","cityPart":"B"}])):
            result = (await direct.check_ewe(ADDR))[0]
        self.assertEqual(result.detail,"district_required")
    def test_dg_uncertain_flags(self):
        a={"houseId":"one","zipcode":"12345","city":"Teststadt","street":"Teststraße",
           "houseNumber":1,"houseNumberExtension":None,"isHappyFlow":False}
        offers=[{"provider":"DGH","bandwidth":100},{"provider":"DGH","bandwidth":300},
                {"provider":"DGH","bandwidth":500},{"provider":"DGH","bandwidth":1000}]
        payload={"address":a,"projectIsBookable":True,"offers":offers,"projectStatusGroupTitle":"Planungsphase"}
        r=direct.parse_dg(payload,ADDR,"one")
        self.assertEqual((r.status,r.detail,r.download_mbps),("not_available","address_not_bookable_online",None))
        self.assertEqual(r.evidence,{"address_confirmed":True,"is_happy_flow":False,
            "project_is_bookable":True,"retail_offer_count":4,"project_phase":"Planungsphase",
            "listed_tariff_download_mbps":[100,300,500,1000]})
        r=direct.parse_dg({**payload,"address":{**a,"isHappyFlow":True},"projectIsBookable":False},ADDR,"one")
        self.assertEqual((r.status,r.detail),("not_available","project_not_bookable"))
        r=direct.parse_dg({**payload,"address":{**a,"isHappyFlow":None}},ADDR,"one")
        self.assertEqual(r.status,"unknown")
        r=direct.parse_dg({**payload,"address":{**a,"isHappyFlow":True,"connectionScenario":"ORP_UC_E01"}},ADDR,"one")
        self.assertEqual((r.status,r.detail),("unknown","dwelling_unit_check_required"))
        r=direct.parse_dg(payload,ADDR,"other")
        self.assertEqual(r.status,"unknown")

class TestAlternatives(unittest.TestCase):
    def test_netcologne_only_exact_actual_offers(self):
        row = {"zipCode":"12345","city":"Teststadt","street":"Teststraße",
               "houseNrComplete":"1","hausLfdNr":42,"mandant":"NC","housePart":None}
        promotion = {"technology":"FTTH","promotionId":"one","maxDownload":1000,"availability":"REALIZABLE"}
        payload = {"address":row,"fallback":"NONE","landlinePromotions":[promotion]}
        result = alternatives.parse_netcologne(payload,ADDR,42)
        self.assertEqual((result.status,result.technology,result.download_mbps,result.upload_mbps),("offered","fiber",1000,None))
        self.assertEqual(alternatives.parse_netcologne(payload,ADDR,43).status,"unknown")
        self.assertEqual(alternatives.parse_netcologne({**payload,"fallback":"TECHNOLOGY"},ADDR,42).status,"unknown")
        self.assertEqual(alternatives.parse_netcologne({**payload,"landlinePromotions":[{**promotion,"availability":"PRESALE"}]},ADDR,42).status,"unknown")
        self.assertEqual(alternatives.parse_netcologne({**payload,"address":{**row,"mandant":"NA"}},ADDR,42).status,"unknown")

    def test_o2_only_fixed_line_and_no_reservations(self):
        row = {"zipCode":"12345","city":"Teststadt","street":"Teststraße","houseNumber":"1","corrected":False,"buildingParts":[]}
        tariff = {"targetGroup":"PRIVATKUNDEN","specialReservation":False,"type":"DSL","accessTechnology":"DSL",
                  "cmsTariffDescription":{"downloadBandwidthText":{"content":"250 MBit/s"},"uploadBandwidth":{"content":""}}}
        mobile = {**tariff,"type":"FMS","accessTechnology":"FMS"}
        payload = {"matchedAddress":row,"tariffOffers":[tariff,mobile],
                   "maxBandwidthForAccessTechnology":{"DSL":{"value":100,"unit":"MEGABIT_PER_SECOND"}}}
        result = alternatives.parse_o2(payload,ADDR)
        self.assertEqual((result.status,result.technology,result.download_mbps,result.upload_mbps),("offered","dsl",100,None))
        tariff_with_up = {**tariff, "tariffUploadBandWidth":"40 MBit/s"}
        capped = alternatives.parse_o2({**payload,"tariffOffers":[tariff_with_up]},ADDR)
        self.assertEqual((capped.download_mbps,capped.upload_mbps),(100,None))
        self.assertEqual(capped.evidence["tariff_upload_max_mbps"],40)
        uncapped = alternatives.parse_o2({**payload,"tariffOffers":[tariff_with_up],
            "maxBandwidthForAccessTechnology":{"DSL":{"value":250,"unit":"MEGABIT_PER_SECOND"}}},ADDR)
        self.assertEqual((uncapped.download_mbps,uncapped.upload_mbps),(250,40))
        self.assertEqual(uncapped.evidence["upload_speed_basis"],"tariff_maximum")
        self.assertEqual(alternatives.parse_o2({**payload,"matchedAddress":{**row,"corrected":True}},ADDR).status,"unknown")
        self.assertEqual(alternatives.parse_o2({**payload,"tariffOffers":[mobile]},ADDR).status,"unknown")
        self.assertEqual(alternatives.parse_o2({**payload,"tariffOffers":[{**tariff,"specialReservation":True}]},ADDR).status,"unknown")
        future = {**tariff,"accessTechnology":"FTTH","technologyAvailability":{"expansionStatus":"areaPlanned"}}
        self.assertEqual(alternatives.parse_o2({**payload,"tariffOffers":[future]},ADDR).status,"unknown")
        self.assertEqual(alternatives.parse_o2({**payload,"tariffOffers":[]},ADDR).status,"not_available")

    def test_wilhelm_only_address_result_cards(self):
        banner = '<div class="card-availability-check--success"><address>12345 Teststadt, Teststraße 1</address></div>'
        card = """<div class="card card-product"><h2 class="product__title">Test fiber</h2>
             <p class="product__attributes__entry icon--download">1.000 Mbit/s</p>
             <p class="product__attributes__entry icon--upload">500 Mbit/s</p><a href="/order-capture?x=1">Bestellen</a></div>"""
        result = alternatives.parse_wilhelm(banner+card,ADDR)
        self.assertEqual((result.status,result.technology,result.download_mbps,result.upload_mbps),("offered","fiber",1000,500))
        self.assertEqual(alternatives.parse_wilhelm(banner.replace("straße 1","straße 2")+card,ADDR).status,"unknown")
        self.assertEqual(alternatives.parse_wilhelm(banner+card.replace("/order-capture?x=1","/info"),ADDR).status,"unknown")
        self.assertEqual(alternatives.parse_wilhelm(banner.replace("--success","--failure"),ADDR).status,"not_available")

    def test_wilhelm_form_only_goes_to_availability_result(self):
        p = alternatives.WT_PREFIX
        form = f'<form class="form--availability-check" name="addresscheckform" method="post" action="/internet-telefon/suchergebnis"><input type="hidden" name="{p}[__trustedProperties]" value="test"><input type="hidden" name="{p}[addresscheckform][productType]" value="ALL"></form>'
        target, fields = alternatives.wt_form(form,ADDR)
        self.assertEqual(target,"https://www.wilhelm-tel.de/internet-telefon/suchergebnis")
        self.assertEqual(fields[f"{p}[addresscheckform][postcode]"],"12345")
        with self.assertRaises(direct.DirectError):
            alternatives.wt_form(form.replace("/internet-telefon/suchergebnis","/order-capture"),ADDR)


class TestSupplements(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timezone
        self.now = datetime(2027,1,1,tzinfo=timezone.utc)

    def test_confirmed_manual_fallback(self):
        from datetime import timedelta
        base = api.Result("vodafone","Vodafone","not_checked",detail="captcha_required")
        record = supplements.make_manual_record("offered","cable","1000","50",True,self.now)
        out = supplements.supplement(base,record,self.now)
        self.assertEqual((out.status,out.source,out.download_mbps,out.upload_mbps),("offered","manual",1000,50))
        self.assertEqual(out.evidence["manual_result"]["auto_detail"],"captcha_required")
        self.assertEqual(supplements.supplement(base,record,self.now+timedelta(days=30)).status,"not_checked")
        auto_negative = api.Result("vodafone","Vodafone","not_available",source="vodafone")
        self.assertEqual(supplements.supplement(auto_negative,record,self.now).status,"not_available")

    def test_only_matching_manual_rates(self):
        base = api.Result("o2","O2","offered","dsl",16,None,"o2")
        manual = supplements.make_manual_record("offered","dsl","16","2",True,self.now)
        out = supplements.supplement(base,manual,self.now)
        self.assertEqual((out.download_mbps,out.upload_mbps,out.source),(16,2,"o2"))
        self.assertEqual(out.evidence["manual_result"]["supplemented_fields"],["upload_mbps"])
        wrong = supplements.make_manual_record("offered","dsl","50","20",True,self.now)
        self.assertIsNone(supplements.supplement(base,wrong,self.now).upload_mbps)

    def test_validation_and_regional_reference(self):
        with self.assertRaises(ValueError):
            supplements.make_manual_record("offered","dsl","100","20",False,self.now)
        with self.assertRaises(ValueError):
            supplements.make_manual_record("not_available","dsl","100","",True,self.now)
        with self.assertRaises(ValueError):
            supplements.make_manual_record("offered","dsl","-10","",True,self.now)
        base = api.Result("dns_net","DNS:NET","not_checked",detail="direct_access_http_403")
        result = supplements.supplement(base,None,self.now)
        self.assertEqual(result.status,"not_checked")
        self.assertEqual(result.evidence["regional_reference"]["scope"],"general_information_not_address_availability")

    def test_apply_options_does_not_mutate_original(self):
        from dataclasses import asdict
        base = api.Result("pyur","PŸUR","not_checked",detail="captcha_required")
        data = {"providers":{"pyur":asdict(base)},"sources":{"pyur":"captcha_required"},"checked_at":self.now}
        record = supplements.make_manual_record("not_available",None,"","",True,self.now)
        out = api.apply_supplements(data,{"pyur":record},self.now)
        self.assertEqual(out["sources"]["pyur"],"manual")
        self.assertEqual(out["providers"]["pyur"]["status"],"not_available")
        self.assertEqual(data["providers"]["pyur"]["status"],"not_checked")
        self.assertEqual(api.apply_supplements(data,{},self.now)["providers"]["pyur"]["status"],"not_checked")


class TestPendingSources(unittest.IsolatedAsyncioTestCase):
    async def test_nc_staged_zip_lookup_negative_is_not_availability(self):
        with patch.object(alternatives,"json_get",AsyncMock(return_value={"zipCodes":[]})):
            rows,reason=await alternatives.nc_autocomplete(None,ADDR)
        self.assertIsNone(rows)
        self.assertEqual(reason,"postcode_not_in_provider_index")

    async def test_nc_staged_lookup_exact_address(self):
        row={"zipCode":"12345","city":"Teststadt","street":"Teststr.","houseNrComplete":"1","mandant":"NC","hausLfdNr":42}
        responses=[{"zipCodes":[{"zipCode":"12345","city":"Teststadt"}]},
                   {"streets":[{"street":"Teststr."}]},
                   {"houseNrs":[{"houseNrComplete":"1"}]},
                   {"addresses":[row]}]
        with patch.object(alternatives,"json_get",AsyncMock(side_effect=responses)) as get:
            result,reason=await alternatives.nc_autocomplete(None,ADDR)
        self.assertEqual(result,[row])
        self.assertEqual(get.await_count,4)
        self.assertEqual(alternatives._nc_match(result,ADDR),[row])

    def test_dns_retail_and_negative(self):
        building={"zip":"12345","city":"Teststadt","street":"Teststr.","hnr":"1"}
        item={"id":"fiber_500","tech":"FTTH","infoUrl":None,"bandwidthDownMax":500000,"bandwidthUpMax":250000}
        payload={"success":True,"building":building,"products":[item]}
        row=pending.parse_dns_products(payload,ADDR)
        self.assertEqual((row.status,row.technology,row.download_mbps,row.upload_mbps),("offered","fiber",500,250))
        self.assertEqual(pending.parse_dns_products({**payload,"products":[]},ADDR).status,"not_available")
        self.assertEqual(pending.parse_dns_products({**payload,"building":{**building,"hnr":"2"}},ADDR).status,"unknown")
        self.assertEqual(pending.parse_dns_products({**payload,"products":[{**item,"infoUrl":"/contact"}]},ADDR).status,"unknown")

    async def test_dns_denied_stops(self):
        with patch.object(pending,"json_get",AsyncMock(side_effect=direct.DirectError("http_403"))) as get:
            result=(await pending.check_dns_net(ADDR))[0]
        self.assertEqual(result.status,"not_checked")
        self.assertEqual(result.detail,"direct_access_http_403")
        self.assertEqual(get.await_count,1)
