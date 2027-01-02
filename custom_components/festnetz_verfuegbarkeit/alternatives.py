"""Additional public retail checks. No order placement or challenge bypass."""
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import aiohttp

from . import api
from .direct import DirectError, TIMEOUT, json_get, normalize, unknown

NC = "https://www.netcologne.de/api/"
O2 = "https://www.o2online.de/e-shop/home-tariffs"
O2_PAGE = "https://www.o2online.de/e-shop/internet-festnetz"
WT = "https://www.wilhelm-tel.de/privatkundinnen"
WT_PREFIX = "tx_wilhelmtelproductcheckform_productresults"


def exact(row, address, *, zip_key, city_key, street_key, number_key):
    return isinstance(row, dict) and all(
        normalize(row.get(key)) == normalize(value)
        for key, value in ((zip_key, address.postcode), (city_key, address.city),
                           (street_key, address.street),
                           (number_key, address.house_number + address.house_number_suffix))
    )


def parse_netcologne(payload, address, house_id):
    if not isinstance(payload, dict):
        return unknown("netcologne", "invalid_response")
    row = payload.get("address")
    if not exact(row, address, zip_key="zipCode", city_key="city", street_key="street",
                 number_key="houseNrComplete") or row.get("hausLfdNr") != house_id or row.get("mandant") != "NC":
        return unknown("netcologne")
    if row.get("housePart") or (address.district and normalize(row.get("district")) != normalize(address.district)):
        return unknown("netcologne", "building_part_or_district_unclear")
    promotions = payload.get("landlinePromotions")
    if not isinstance(promotions, list) or payload.get("fallback") != "NONE":
        return unknown("netcologne", "fallback_or_invalid_response")
    mapping = {"FTTH": "fiber", "FTTB": "fiber", "FTTH_BSA_L2": "fiber",
               "FTTH_BSA_L2_DG": "fiber", "FTTH_BSA_L2_WCO": "fiber",
               "VDSL2_FTTB": "fiber", "GFAST": "fixed_line", "CABLE": "cable",
               "DSL": "dsl", "VDSL": "dsl", "ADSL": "dsl", "VDSL2": "dsl"}
    offers = []
    for item in promotions:
        if not isinstance(item, dict) or item.get("availability") not in (
            "AVAILABLE", "REALIZABLE", "AVAILABLE_INSTALL_GFAST", "REALIZABLE_INSTALL_GFAST"
        ):
            continue
        tech = mapping.get(item.get("technology"))
        down = api.speed(item.get("maxDownload"))
        if tech and down and item.get("promotionId"):
            offers.append(api.Result("netcologne", "NetCologne", "offered", tech, down, None,
                                     "netcologne", "upload_not_provided"))
    if offers:
        return api.strongest(offers)
    info = payload.get("objectInformation")
    if not promotions and isinstance(info, dict) and info.get("status") == "OUT_OF_AREA":
        return api.Result("netcologne", "NetCologne", "not_available", source="netcologne")
    return unknown("netcologne", "no_confirmed_current_retail_tariff")


def _nc_match(rows, address):
    if not isinstance(rows, list):
        return []
    return [r for r in rows if exact(r, address, zip_key="zipCode", city_key="city",
                     street_key="street", number_key="houseNrComplete") and r.get("mandant") == "NC"
                   and (not address.district or normalize(r.get("district")) == normalize(address.district))]


async def nc_autocomplete(session, address):
    """Use the same staged public address index as the retail form."""
    params = {"source":"NC_1", "zipCodePartial":address.postcode}
    z = await json_get(session, NC + "addresses/zipCodes", params)
    cities = z.get("zipCodes") if isinstance(z,dict) else None
    if not isinstance(cities,list):
        return None, "invalid_postcode_response"
    exact_zip = [r for r in cities if isinstance(r,dict) and normalize(r.get("zipCode"))==normalize(address.postcode)]
    if not exact_zip:
        return None, "postcode_not_in_provider_index"
    names = {r["city"] for r in exact_zip if isinstance(r.get("city"),str)
             and normalize(r["city"]) == normalize(address.city)}
    if len(names)!=1:
        return None, "city_not_in_provider_index"
    city = names.pop()
    base = {"source":"NC_1","zipCode":address.postcode,"city":city}
    prefix = re.sub(r"(?:straße|strasse|str\.)$", "",address.street,flags=re.I).strip() or address.street
    streets = await json_get(session, NC + "addresses/streets", {**base,"streetPartial":prefix})
    rows = streets.get("streets") if isinstance(streets,dict) else None
    if not isinstance(rows,list):
        return None, "invalid_street_response"
    names = {r["street"] for r in rows if isinstance(r,dict) and isinstance(r.get("street"),str)
             and normalize(r["street"])==normalize(address.street)}
    if len(names)!=1:
        return None, "street_not_in_provider_index"
    street = names.pop()
    number = address.house_number + address.house_number_suffix
    houses = await json_get(session, NC + "addresses/houseNumbers",{**base,"street":street,"houseNrPartial":number})
    rows = houses.get("houseNrs") if isinstance(houses,dict) else None
    if not isinstance(rows,list):
        return None, "invalid_house_response"
    numbers = {str(r["houseNrComplete"]) for r in rows if isinstance(r,dict) and r.get("houseNrComplete") is not None
               and normalize(r["houseNrComplete"])==normalize(number)}
    if len(numbers)!=1:
        return None, "house_not_in_provider_index"
    response = await json_get(session, NC+"addresses",{**base,"street":street,"houseNr":numbers.pop()})
    return response.get("addresses") if isinstance(response,dict) else None, "address_not_confirmed"


async def check_netcologne(address):
    headers = {"X-NetCologne-Global-Correlation-ID": str(uuid4()),
               "X-NetCologne-AC-Business-Unit": "PK"}
    async with aiohttp.ClientSession(timeout=TIMEOUT, headers=headers) as session:
        p = await json_get(session, NC + "addresses", {"source": "NC_1", "zipCode": address.postcode,
            "city": address.city, "street": address.street,
            "houseNr": address.house_number + address.house_number_suffix})
        rows = p.get("addresses") if isinstance(p, dict) else None
        if not isinstance(rows, list):
            return [unknown("netcologne", "invalid_response")]
        matches = _nc_match(rows,address)
        if not matches:
            rows, reason = await nc_autocomplete(session,address)
            matches = _nc_match(rows,address)
            if not matches:
                return [unknown("netcologne", reason, {"method":"staged_provider_address_index",
                                                      "address_confirmed":False})]
        if len(matches) != 1 or matches[0].get("housePart"):
            return [unknown("netcologne", "ambiguous_building_part")]
        house_id = matches[0].get("hausLfdNr")
        if not isinstance(house_id, int) or isinstance(house_id, bool) or house_id <= 0:
            return [unknown("netcologne", "invalid_address_id")]
        payload = await json_get(session, NC + "availability", {"hausLfdNr": house_id})
        return [parse_netcologne(payload, address, house_id)]


def rate_text(value):
    """Read an explicit Mbit/s or Gbit/s label; distinguish German thousands."""
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"\s*(\d+(?:\.\d{3})*(?:,\d+)?)\s*([MG])bit/s\s*", value, re.I)
    if not match:
        return None
    return float(match[1].replace(".", "").replace(",", ".")) * (1000 if match[2].upper() == "G" else 1)


def parse_o2(payload, address):
    if not isinstance(payload, dict):
        return unknown("o2", "invalid_response")
    row = payload.get("matchedAddress")
    if not exact(row, address, zip_key="zipCode", city_key="city", street_key="street", number_key="houseNumber"):
        return unknown("o2")
    if row.get("corrected") is not False:
        return unknown("o2", "address_confirmation_required")
    offers = payload.get("tariffOffers")
    if not isinstance(offers, list):
        return unknown("o2", "invalid_response")
    found = []
    for offer in offers:
        if not isinstance(offer, dict) or offer.get("targetGroup") != "PRIVATKUNDEN" or offer.get("specialReservation") is not False:
            continue
        tech = {"DSL": "dsl", "COAX": "cable", "FTTH": "fiber"}.get(offer.get("accessTechnology"))
        # No mobile/fixed wireless, business, presale or reservation products.
        if not tech or offer.get("type") != "DSL":
            continue
        if tech == "fiber":
            state = offer.get("technologyAvailability")
            if row.get("buildingParts"):
                continue
            if state is not None and (not isinstance(state, dict) or
                state.get("expansionStatus") not in ("ready", "homesConnected", "homesPrepared", "prepared")):
                continue
        desc = offer.get("cmsTariffDescription")
        if not isinstance(desc, dict):
            continue
        download = desc.get("downloadBandwidthText")
        upload = desc.get("uploadBandwidth")
        down = rate_text(download.get("content")) if isinstance(download, dict) else None
        up = rate_text(upload.get("content")) if isinstance(upload, dict) else None
        # The public order response supplies a second, explicit tariff rate field.
        tariff_up = rate_text(offer.get("tariffUploadBandWidth"))
        if up is None or up <= 0:
            up = tariff_up
        nominal_down = down
        cap = None
        # The address-specific maximum can be lower than the tariff headline.
        maxima = payload.get("maxBandwidthForAccessTechnology")
        maximum = maxima.get(offer["accessTechnology"]) if isinstance(maxima, dict) else None
        if isinstance(maximum, dict):
            amount = api.speed(maximum.get("value"))
            unit = maximum.get("unit")
            if amount is not None and unit in ("MEGABIT_PER_SECOND", "KILOBIT_PER_SECOND", "GIGABIT_PER_SECOND"):
                cap = amount * {"MEGABIT_PER_SECOND":1, "KILOBIT_PER_SECOND":0.001, "GIGABIT_PER_SECOND":1000}[unit]
                if down is not None:
                    down = min(down, cap)
        if down and down > 0:
            evidence = {"address_confirmed": True, "tariff_download_max_mbps": nominal_down,
                        "tariff_upload_max_mbps": up}
            if cap is not None:
                evidence["address_download_max_mbps"] = cap
            # A capped downstream does not establish a corresponding upstream.
            # Keep the provider's advertised upstream visible, but do not claim
            # it as an address-specific speed in this case.
            capped = cap is not None and nominal_down is not None and cap < nominal_down
            if capped and up is not None:
                detail = "address_upload_not_provided_tariff_max_in_evidence"
                up = None
            elif up is not None:
                detail = "tariff_upload_maximum_not_line_rate"
                evidence["upload_speed_basis"] = "tariff_maximum"
            else:
                detail = "upload_not_provided"
            found.append(api.Result("o2", "O2", "offered", tech, down, up, "o2", detail, evidence))
    if found:
        # Keep equal capped rates associated with the closest advertised tier.
        return max(found, key=lambda x: (x.download_mbps, x.upload_mbps or 0,
                   -(x.evidence.get("tariff_download_max_mbps") or float("inf"))))
    if not offers and not row.get("buildingParts"):
        return api.Result("o2", "O2", "not_available", source="o2", detail="no_retail_offers")
    return unknown("o2", "no_confirmed_fixed_line_tariff")


async def check_o2(address):
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        async with session.get(O2_PAGE, allow_redirects=False) as response:
            if response.status != 200:
                raise DirectError(f"http_{response.status}")
            await response.read()
        # Initialize the anonymous public tariff-check session.
        await json_get(session, O2 + "/rest/availability/page", {})
        body = {"address": {"city": address.city, "street": address.street, "zipCode": address.postcode,
                "houseNumber": address.house_number + address.house_number_suffix,
                "corrected": False, "buildingParts": [None]},
                "personInHousehold": "", "usageTypes": [], "pathName": "/e-shop/internet-festnetz"}
        async with session.post(O2 + "/rest/availability/check", params={"shopContext": "o2shop"},
                                json=body, allow_redirects=False) as response:
            if response.status != 200:
                raise DirectError(f"http_{response.status}")
            return [parse_o2(await response.json(content_type=None), address)]


class Node:
    def __init__(self, tag, attrs=()):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []

    def has(self, cls):
        return cls in (self.attrs.get("class") or "").split()

    def nodes(self, tag=None, cls=None):
        for child in self.children:
            if isinstance(child, Node):
                if (tag is None or child.tag == tag) and (cls is None or child.has(cls)):
                    yield child
                yield from child.nodes(tag, cls)

    def text(self):
        return "".join(x.text() if isinstance(x, Node) else x for x in self.children)


class Tree(HTMLParser):
    VOID = {"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}

    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def wt_form(page, address):
    root = Tree(page).root
    forms = [f for f in root.nodes("form", "form--availability-check")
             if f.attrs.get("name") == "addresscheckform"]
    if len(forms) != 1:
        raise DirectError("availability_form_not_found")
    form = forms[0]
    target = urljoin(WT, form.attrs.get("action") or "")
    url = urlsplit(target)
    if (url.scheme, url.netloc, url.path) != ("https", "www.wilhelm-tel.de", "/internet-telefon/suchergebnis") or form.attrs.get("method", "").lower() != "post":
        raise DirectError("unexpected_form_action")
    # Use the site's current public form hidden fields. Never follow order or subscription links.
    fields = {n.attrs["name"]: n.attrs.get("value") or "" for n in form.nodes("input")
              if n.attrs.get("name", "").startswith(WT_PREFIX + "[") and n.attrs.get("type") == "hidden"}
    if not fields.get(WT_PREFIX + "[__trustedProperties]") or fields.get(WT_PREFIX + "[addresscheckform][productType]") != "ALL":
        raise DirectError("unexpected_form_fields")
    for key, value in (("postcode", address.postcode), ("city", address.city), ("street", address.street),
                       ("number", address.house_number + address.house_number_suffix)):
        fields[f"{WT_PREFIX}[addresscheckform][{key}]"] = value
    return target, fields


def parse_wilhelm(page, address):
    root = Tree(page).root
    banners = [(node, status) for status in ("success", "failure")
               for node in root.nodes("div", f"card-availability-check--{status}")]
    if len(banners) != 1:
        return unknown("wilhelm_tel", "result_banner_not_found")
    banner, status = banners[0]
    addresses = list(banner.nodes("address"))
    expected = normalize(f"{address.postcode} {address.city} {address.street} {address.house_number}{address.house_number_suffix}")
    if len(addresses) != 1 or normalize(addresses[0].text().replace(",", "")) != expected:
        return unknown("wilhelm_tel")
    if status == "failure":
        return api.Result("wilhelm_tel", "wilhelm.tel", "not_available", source="wilhelm_tel")
    offers = []
    for card in root.nodes("div", "card-product"):
        titles = list(card.nodes("h2", "product__title"))
        downs = list(card.nodes("p", "icon--download"))
        ups = list(card.nodes("p", "icon--upload"))
        # A retail order link on the result card, not merely a generic advertised tariff.
        links = [a for a in card.nodes("a") if a.attrs.get("href", "").startswith("/order-capture?")]
        if len(titles) != 1 or len(downs) != 1 or len(ups) > 1 or not links:
            continue
        title = titles[0].text().casefold()
        down = rate_text(downs[0].text())
        up = rate_text(ups[0].text()) if ups else None
        if down and down > 0:
            tech = "fiber" if "fiber" in title or "glasfaser" in title else "fixed_line"
            offers.append(api.Result("wilhelm_tel", "wilhelm.tel", "offered", tech, down, up, "wilhelm_tel"))
    return api.strongest(offers) if offers else unknown("wilhelm_tel", "no_recognized_retail_tariff")


async def check_wilhelm(address):
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        async with session.get(WT, allow_redirects=False) as response:
            if response.status != 200:
                raise DirectError(f"http_{response.status}")
            target, fields = wt_form(await response.text(), address)
        async with session.post(target, data=fields, allow_redirects=False) as response:
            if response.status == 200:
                return [parse_wilhelm(await response.text(), address)]
            if response.status not in (302, 303):
                raise DirectError(f"http_{response.status}")
            location = urljoin(target, response.headers.get("Location", ""))
            u = urlsplit(location)
            if (u.scheme, u.netloc, u.path) != ("https", "www.wilhelm-tel.de", "/internet-telefon/suchergebnis"):
                raise DirectError("unexpected_result_redirect")
        # A regular form-result redirect; never follow checkout or third-party URLs.
        async with session.get(location, allow_redirects=False) as response:
            if response.status != 200:
                raise DirectError(f"http_{response.status}")
            return [parse_wilhelm(await response.text(), address)]
