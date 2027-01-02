"""Recheck formerly static failed sources through their public interfaces.

No challenge solving, credentials, proxy rotation or cross-provider address sharing.
A reachability or postcode-only result never becomes an address-level offer.
"""
import re
import aiohttp

from . import api
from .direct import TIMEOUT, DirectError, normalize, json_get, unknown

DNS_API = "https://order.dnsnet.io/api/v2/"
ONE_ZIP = "https://www.1und1.de/frontend/vcheck/address-autocomplete/zipcodes"
PUBLIC_PAGES = {
    "vodafone": (api.CATALOG["vodafone"][1], ("avc-captcha", "mtcaptcha")),
    "pyur": (api.CATALOG["pyur"][1], ("mtcaptcha", "sicherheitscode")),
    "energis": ("https://energis.de/internet/glasfaserausbau", ("data-block-captcha", "captcha:{sitekey")),
    "m_net": ("https://www.m-net.de/privatkunden", ()),
}


def incomplete(provider, detail, **evidence):
    return api.Result(provider, api.CATALOG[provider][0], "not_checked", source=provider,
                      detail=detail, evidence={"address_confirmed": False, **evidence})


async def check_public_page(provider):
    url, markers = PUBLIC_PAGES[provider]
    # No postcode, street or house number is sent in this reachability check.
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        async with session.get(url, allow_redirects=False) as response:
            if response.status != 200:
                return [incomplete(provider, f"direct_access_http_{response.status}", method="public_page")]
            page = (await response.text(errors="replace")).casefold()
            if any(marker in page for marker in markers):
                return [incomplete(provider, "captcha_required", method="public_page")]
            return [incomplete(provider, "availability_interface_unverified", method="public_page")]


async def check_1und1(address):
    # The official frontend's first autocomplete step. If it becomes reachable,
    # postcode acceptance still does not establish a bookable subscription.
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        async with session.post(ONE_ZIP, json={"zipCodePartial": address.postcode},
                                allow_redirects=False) as response:
            if response.status != 200:
                return [incomplete("1und1", f"direct_access_http_{response.status}", method="postcode_autocomplete")]
            payload = await response.json(content_type=None)
            # Do not assume a result schema which has not been verified live.
            return [incomplete("1und1", "postcode_interface_reachable_tariffs_unverified",
                               method="postcode_autocomplete", response_is_json=isinstance(payload, (dict, list)))]


def parse_dns_products(payload, address):
    if not isinstance(payload, dict) or payload.get("success") is not True:
        return unknown("dns_net", "invalid_product_response")
    building = payload.get("building")
    if not isinstance(building, dict) or any(
        normalize(building.get(k)) != normalize(v)
        for k, v in (("zip",address.postcode), ("city",address.city), ("street",address.street),
                     ("hnr",address.house_number + address.house_number_suffix))
    ):
        return unknown("dns_net", "address_not_confirmed")
    products = payload.get("products")
    if not isinstance(products, list):
        return unknown("dns_net", "invalid_product_response")
    evidence = {"address_confirmed": True, "method": "public_shop", "retail_product_count": len(products)}
    if not products:
        return api.Result("dns_net", "DNS:NET", "not_available", source="dns_net",
                          detail="no_online_products", evidence=evidence)
    offers = []
    for item in products:
        if not isinstance(item, dict) or not item.get("id") or item.get("isEnterprise") or item.get("displayAlternate"):
            continue
        # The public storefront labels infoUrl products as inquiry rather than order.
        if "infoUrl" not in item or item.get("infoUrl") not in (False, None, ""):
            continue
        if "INQUIRY" in str(item.get("promo") or "").upper() or item.get("specialReservation") is True:
            continue
        tech = {"GPON":"fiber","P2P":"fiber","FTTH":"fiber","FTTB":"fiber",
                "FTTC":"dsl","DOCSIS":"cable"}.get(item.get("tech"))
        down, up = api.speed(item.get("bandwidthDownMax")), api.speed(item.get("bandwidthUpMax"))
        # The storefront converts these explicit kbit/s fields by dividing by 1000.
        if tech and down and up:
            offers.append(api.Result("dns_net", "DNS:NET", "offered", tech, down/1000, up/1000,
                                     "dns_net", "selectable_tariff_maximum_not_line_rate", evidence))
    return api.strongest(offers) if offers else unknown("dns_net", "no_confirmed_selectable_products", evidence)


async def check_dns_net(address):
    # Anonymous public storefront requests only. Stop on 401/403/429; no token
    # extraction, alternate credentials, login or private order endpoint.
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        try:
            streets = await json_get(session, DNS_API + "address", {"client":"webshop","zip":address.postcode})
            if not isinstance(streets, dict) or not isinstance(streets.get("streets"), list):
                return [unknown("dns_net", "invalid_address_response")]
            matches = {s for s in streets["streets"] if isinstance(s,str) and normalize(s)==normalize(address.street)}
            if len(matches) != 1:
                return [unknown("dns_net", "street_not_in_provider_index", {"postcode_lookup_completed":True})]
            street = matches.pop()
            houses = await json_get(session, DNS_API + "address",
                                    {"client":"webshop","zip":address.postcode,"street":street})
            rows = houses.get("buildings") if isinstance(houses,dict) else None
            if not isinstance(rows,list):
                return [unknown("dns_net", "invalid_building_response")]
            ids = {str(r.get("vid")) for r in rows if isinstance(r,dict)
                   and normalize(r.get("hnr"))==normalize(address.house_number + address.house_number_suffix)
                   and normalize(r.get("city"))==normalize(address.city)
                   and re.fullmatch(r"[1-9][0-9]*",str(r.get("vid")))}
            if len(ids)!=1:
                return [unknown("dns_net", "address_not_confirmed")]
            payload = await json_get(session, DNS_API + "products", {"client":"webshop","vid":ids.pop(),"type":"pk"})
            return [parse_dns_products(payload,address)]
        except DirectError as exc:
            detail = str(exc)
            if detail in ("http_401","http_403","http_429","http_503"):
                return [incomplete("dns_net", "direct_access_"+detail, method="public_shop")]
            raise
