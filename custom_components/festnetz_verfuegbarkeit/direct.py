"""Read-only public provider checks; never bypass interactive challenges.

All address matching is exact after normalization of common spelling variants.
A missing address is unknown, not proof that no service exists.
"""
import re
import unicodedata

import aiohttp

from . import api

EASYBELL = "https://www.easybell.de/api/provider-availabilities/TAL"
DG = "https://www.deutsche-glasfaser.de"
INEXIO = "https://www.inexio.net/"
INEXIO_DSL = INEXIO + "dsl-tarife"
INEXIO_DSL_LIST_ID = "447"
TIMEOUT = aiohttp.ClientTimeout(total=18)


class DirectError(Exception):
    """Sanitized technical failure; no address or request URL in log output."""


def normalize(value):
    text = unicodedata.normalize("NFKC", str(value or "")).casefold().strip()
    text = re.sub(r"str\.(?=\s|$)", "strasse", text)
    text = re.sub(r"straße(?=\s|$)", "strasse", text)
    return re.sub(r"\s+", "", text)


def pick(items, predicate):
    if not isinstance(items, list):
        raise DirectError("invalid_address_list")
    matches = [item for item in items if isinstance(item, dict) and predicate(item)]
    if not matches:
        return None
    ids = {str(item.get("id")) for item in matches if item.get("id") is not None}
    if len(ids) != 1 or any(item.get("id") is None for item in matches):
        return None
    return matches[0]


def unknown(provider, detail="address_not_confirmed", evidence=None):
    return api.Result(provider, api.CATALOG[provider][0], "unknown", source=provider, detail=detail, evidence=evidence)


async def json_get(session, url, params):
    async with session.get(url, params=params, allow_redirects=False) as response:
        if response.status in (401, 403, 429, 500, 502, 503, 504):
            raise DirectError(f"http_{response.status}")
        if response.status != 200:
            raise DirectError(f"http_{response.status}")
        return await response.json(content_type=None)


def parse_easybell(payload, address):
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise DirectError("invalid_response")
    returned = payload.get("address")
    if not isinstance(returned, dict) or (
        normalize(returned.get("zipCode")) != normalize(address.postcode)
        or normalize(returned.get("city")) != normalize(address.city)
        or normalize(returned.get("street")) != normalize(address.street)
        or normalize(returned.get("houseNumber")) != normalize(address.house_number + address.house_number_suffix)
    ):
        return unknown("easybell")
    if payload.get("errorMessages"):
        return unknown("easybell", "provider_error")
    if payload.get("canOrder") is False:
        return api.Result("easybell", "Easybell", "not_available", source="easybell")
    if payload.get("canOrder") is not True:
        return unknown("easybell", "invalid_order_flag")
    rows = []
    for item in payload["results"]:
        if not isinstance(item, dict):
            continue
        line = str(item.get("line", "")).casefold()
        if line in ("ftth", "fttb", "fiber", "glasfaser"):
            tech = "fiber"
        elif line in ("vdsl", "adsl", "annexj", "annexb"):
            tech = "dsl"
        else:
            continue
        bandwidth = item.get("bandwidth")
        if not isinstance(bandwidth, dict):
            continue
        d, u = bandwidth.get("download"), bandwidth.get("upload")
        down = api.speed(d.get("maxBandwidthMbit")) if isinstance(d, dict) else None
        up = api.speed(u.get("maxBandwidthMbit")) if isinstance(u, dict) else None
        if down is not None and down > 0:
            rows.append(api.Result("easybell", "Easybell", "offered", tech, down, up, "easybell"))
    # Carrier codes are wholesale data, not proof that the carrier's retail brand is available.
    return api.strongest(rows) if rows else unknown("easybell", "no_recognized_fixed_line_tariff")


async def check_easybell(address):
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        payload = await json_get(session, EASYBELL, {"exact_address": "true", "zip_code": address.postcode,
            "city": address.city, "street": address.street, "house_number": address.house_number + address.house_number_suffix})
    return [parse_easybell(payload, address)]


def parse_dg(payload, address, house_id):
    if not isinstance(payload, dict) or not isinstance(payload.get("offers"), list):
        raise DirectError("invalid_response")
    a = payload.get("address")
    if not isinstance(a, dict) or a.get("houseId") != house_id or (
        normalize(a.get("zipcode")) != normalize(address.postcode)
        or normalize(a.get("city")) != normalize(address.city)
        or normalize(a.get("street")) != normalize(address.street)
        or normalize(a.get("houseNumber")) != normalize(address.house_number)
        or normalize(a.get("houseNumberExtension")) != normalize(address.house_number_suffix)
    ):
        return unknown("deutsche_glasfaser")
    evidence = {
        "address_confirmed": True,
        "is_happy_flow": a.get("isHappyFlow") if isinstance(a.get("isHappyFlow"), bool) else None,
        "project_is_bookable": payload.get("projectIsBookable") if isinstance(payload.get("projectIsBookable"), bool) else None,
        "retail_offer_count": sum(isinstance(item, dict) and item.get("provider") == "DGH" for item in payload["offers"]),
    }
    # Listed project tariffs are informative, even when the address cannot be ordered.
    # Never promote these numeric values to the availability sensors without bookability.
    listed_downloads = {api.speed(item.get("bandwidth")) for item in payload["offers"]
                        if isinstance(item, dict) and item.get("provider") == "DGH"}
    evidence["listed_tariff_download_mbps"] = sorted(v for v in listed_downloads if v is not None and v > 0)
    # The public residential wizard treats a non-bookable project OR a negative
    # address flow as an unavailable online order, independently of tariff cards.
    # This says nothing about a physical connection or future construction.
    phase = payload.get("projectStatusGroupTitle")
    if phase in ("Vorbereitung", "Nachfragebündelung", "In Prüfung", "Planungsphase",
                 "Bauphase", "Inbetriebnahme", "Netz aktiv"):
        evidence["project_phase"] = phase
    if payload.get("projectIsBookable") is False:
        return api.Result("deutsche_glasfaser", "Deutsche Glasfaser", "not_available",
                          source="deutsche_glasfaser", detail="project_not_bookable", evidence=evidence)
    if a.get("isHappyFlow") is False:
        return api.Result("deutsche_glasfaser", "Deutsche Glasfaser", "not_available",
                          source="deutsche_glasfaser", detail="address_not_bookable_online", evidence=evidence)
    if a.get("isHappyFlow") is not True or payload.get("projectIsBookable") is not True:
        return unknown("deutsche_glasfaser", "bookability_unclear", evidence)
    if a.get("connectionScenario") == "ORP_UC_E01":
        return unknown("deutsche_glasfaser", "dwelling_unit_check_required", evidence)
    rows = []
    for item in payload["offers"]:
        if not isinstance(item, dict) or item.get("provider") != "DGH":
            continue
        down = api.speed(item.get("bandwidth"))
        if down is not None and down > 0:
            rows.append(api.Result("deutsche_glasfaser", "Deutsche Glasfaser", "offered", "fiber", down,
                                  None, "deutsche_glasfaser", "upload_not_provided", evidence))
    return api.strongest(rows) if rows else unknown("deutsche_glasfaser", "no_recognized_tariff", evidence)


async def check_dg(address):
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        c = await json_get(session, DG + "/api/ac/city", {"query": address.postcode})
        city = pick(c.get("items"), lambda x: normalize(x.get("zipcode")) == normalize(address.postcode)
                    and normalize(x.get("city")) == normalize(address.city))
        if not city:
            return [unknown("deutsche_glasfaser")]
        s = await json_get(session, DG + "/api/ac/street", {"zipcode": address.postcode, "city_id": city["id"]})
        street = pick(s.get("items"), lambda x: normalize(x.get("name")) == normalize(address.street))
        if not street:
            return [unknown("deutsche_glasfaser")]
        h = await json_get(session, DG + "/api/ac/street-nr", {"street_id": street["id"]})
        house = pick(h.get("items"), lambda x: normalize(x.get("houseNumber")) == normalize(address.house_number)
                     and normalize(x.get("houseNumberExtension")) == normalize(address.house_number_suffix))
        if not house:
            return [unknown("deutsche_glasfaser")]
        payload = await json_get(session, DG + "/api/dg/offer-list", {"provider": "DGH", "houseId": house["id"]})
        return [parse_dg(payload, address, house["id"])]


def parse_inexio(payload):
    if not isinstance(payload, dict) or payload.get("status") != 0:
        return unknown("inexio", "invalid_response")
    if payload.get("isBookable") is False:
        return api.Result("inexio", "inexio", "not_available", source="inexio")
    if payload.get("isBookable") is not True:
        return unknown("inexio", "bookability_unclear")
    technology = "fiber" if payload.get("isFtthAvailable") is True else (
        "dsl" if payload.get("isFttcAvailable") is True else "fixed_line")
    # The modal contains promotional maximums, not necessarily address-specific rates.
    return api.Result("inexio", "inexio", "offered", technology, None, None, "inexio",
                      "address_specific_speed_not_provided")


def parse_inexio_dsl_tariffs(payload, availability):
    """Read the highest actually selectable DSL tariff, not the general tariff catalog."""
    if availability.status != "offered" or availability.technology != "dsl":
        return availability
    if not isinstance(payload, dict) or payload.get("status") != 0 or payload.get("_template") != "Offer/GetList":
        return availability
    html = payload.get("html")
    if not isinstance(html, str):
        return availability
    # Reuse the lightweight HTML reader; the import is local to avoid a module cycle.
    from .alternatives import Tree, rate_text
    offers = []
    for card in Tree(html).root.nodes("div", "ftth-offers__tab-content"):
        # The refreshed DSL-list click target is generated only for selectable tariffs.
        # Never visit that target or start an order.
        buttons = [b for b in card.nodes("button") if b.attrs.get("data-vcr-order")
                   and b.attrs.get("data-vcr-psi") and "disabled" not in b.attrs
                   and b.attrs.get("aria-disabled") != "true"]
        if not buttons:
            continue
        rates = {"Download bis zu": set(), "Upload bis zu": set()}
        for box in card.nodes("p", "ftth-offers__plan-box"):
            labels = list(box.nodes("span", "ftth-offers__plan-box__label"))
            values = list(box.nodes("span", "ftth-offers__plan-box__value__text"))
            if len(labels) != 1 or len(values) != 1:
                continue
            label = " ".join(labels[0].text().split())
            value = rate_text(values[0].text())
            if label in rates and value is not None and value > 0:
                rates[label].add(value)
        down, up = rates["Download bis zu"], rates["Upload bis zu"]
        if len(down) != 1 or len(up) > 1:
            continue
        offers.append(api.Result(
            "inexio", "inexio", "offered", "dsl", next(iter(down)), next(iter(up), None),
            "inexio", "address_specific_tariff_maximum_not_line_rate",
            {"address_confirmed": True, "speed_basis": "selectable_tariff_maximum"}))
    return api.strongest(offers) if offers else availability


async def check_inexio(address):
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        async with session.get(INEXIO, allow_redirects=False) as response:
            if response.status != 200:
                raise DirectError("session_http_error")
            await response.read()
        async def query(url=INEXIO, **kwargs):
            params = {"type": "5000", **{f"tx_a3bvcheck_vcheck[{k}]": v for k, v in kwargs.items()}}
            return await json_get(session, url, params)
        async def choose(action, field, value, **known):
            data = await query(controller="Ajax", action=action, **{field: value}, **known)
            if data.get("status") != 0 or not isinstance(data.get("items"), dict):
                raise DirectError("invalid_address_response")
            item = pick(data["items"].get("results"), lambda x: normalize(x.get("text")) == normalize(value))
            return item["id"] if item else None
        z = await choose("suggestZip", "zip", address.postcode)
        if z is None:
            return [unknown("inexio")]
        c = await choose("suggestCity", "city", address.city, zip=z)
        if c is None:
            return [unknown("inexio")]
        s = await choose("suggestStreet", "street", address.street, zip=z, city=c)
        if s is None:
            return [unknown("inexio")]
        n = await choose("suggestNumber", "number", address.house_number + address.house_number_suffix, zip=z, city=c, street=s)
        if n is None:
            return [unknown("inexio")]
        # Sets only the selected address in the anonymous availability session, not an order.
        result = await query(controller="Ajax", action="setAddress", zip=z, city=c, street=s, number=n)
        if result.get("status") not in (0, 6):
            return [unknown("inexio", "address_selection_failed")]
        availability = parse_inexio(await query(controller="Modal", action="get"))
        if availability.status == "offered" and availability.technology == "dsl":
            try:
                tariffs = await query(INEXIO_DSL, controller="Offer", action="getList", id=INEXIO_DSL_LIST_ID)
                availability = parse_inexio_dsl_tariffs(tariffs, availability)
            except (DirectError, aiohttp.ClientError, TimeoutError, ValueError):
                # The verified availability remains useful if tariff retrieval fails.
                pass
        return [availability]

EWE = "https://www.ewe.de/api/ratecalculatorinternet/"
EWE_CONFIG = "{39928999-36A4-4DA7-92D9-09B914CAC8C3}"


async def ewe_post(session, action, data):
    import json
    async with session.post(EWE + action, data=json.dumps(data),
                            headers={"Content-Type": "text/plain;charset=UTF-8"},
                            allow_redirects=False) as response:
        if response.status in (401, 403, 429):
            raise DirectError(f"http_{response.status}")
        if response.status != 200:
            raise DirectError(f"http_{response.status}")
        return await response.json(content_type=None)


def parse_ewe(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("products"), list):
        return unknown("ewe", "invalid_response")
    if payload.get("isPrePreMarketing") is True:
        return unknown("ewe", "premarketing_only")
    rows = []
    for product in payload["products"]:
        if not isinstance(product, dict) or product.get("priceOnRequest") is not False:
            continue
        ptype = product.get("productType")
        name = product.get("itemName")
        if not isinstance(name, str) or ptype not in ("LWL", "DSL"):
            continue
        # The provider's displayed retail product names explicitly include Mbps.
        match = re.match(r"^(Glasfaser|DSL)\s+(\d+(?:\.\d{3})*)\b", name, re.I)
        if not match:
            continue
        down = api.speed(match[2].replace(".", ""))
        if down and down > 0:
            rows.append(api.Result("ewe", "EWE", "offered", "fiber" if ptype == "LWL" else "dsl",
                                   down, None, "ewe", "offer_not_activation_guarantee"))
    if rows:
        return api.strongest(rows)
    # No house ID or echoed address in the ranking response: absence is inconclusive.
    return unknown("ewe", "no_address_confirmed_offer")


async def check_ewe(address):
    async with aiohttp.ClientSession(timeout=TIMEOUT) as session:
        cities = await ewe_post(session, "getcities", {"zipCode": address.postcode})
        if not isinstance(cities, list):
            return [unknown("ewe")]
        matches = [c for c in cities if isinstance(c, dict) and normalize(c.get("cityName")) == normalize(address.city)]
        if not matches:
            return [unknown("ewe", "city_not_found", {"postcode_lookup_completed":True, "city_candidate_count":len(cities)})]
        if address.district:
            matches = [c for c in matches if normalize(c.get("cityPart")) == normalize(address.district)]
        else:
            generic = [c for c in matches if not c.get("cityPart")]
            if generic:
                matches = generic
        if not matches:
            return [unknown("ewe", "district_not_found")]
        if len({str(c.get("cityPart") or "") for c in matches}) != 1:
            return [unknown("ewe", "district_required")]
        city = matches[0]
        street_query = re.sub(r"(?:straße|strasse|str\.)$", "", address.street, flags=re.I).strip() or address.street
        streets = await ewe_post(session, "getstreets", {"zipCode": address.postcode,
                                  "cityName": city["cityName"], "streetName": street_query})
        if not isinstance(streets, list):
            return [unknown("ewe")]
        names = {s["streetName"] for s in streets if isinstance(s, dict) and isinstance(s.get("streetName"), str)
                 and normalize(s["streetName"]) == normalize(address.street)}
        if len(names) != 1:
            return [unknown("ewe")]
        payload = await ewe_post(session, "getranking", {"zipCode": address.postcode,
                                  "cityName": city["cityName"], "cityPart": city.get("cityPart") or "",
                                  "streetName": names.pop(), "houseNumber": address.house_number + address.house_number_suffix,
                                  "configItemId": EWE_CONFIG})
        return [parse_ewe(payload)]


HTP = "https://www.htp.net/internet-verfuegbarkeit-pruefen/ajax.call"


def htp_city(value):
    # The street lookup uses the municipality; the response may append a district.
    return normalize(str(value or "").split(" (", 1)[0])


def parse_htp(payload, address):
    if not isinstance(payload, dict) or payload.get("success") != "true":
        return unknown("htp", "address_not_confirmed")
    row = payload.get("response")
    if not isinstance(row, dict) or (
        normalize(row.get("ZipCode")) != normalize(address.postcode)
        or htp_city(row.get("City")) != normalize(address.city)
        or normalize(row.get("Street")) != normalize(address.street)
        or normalize(row.get("Housenumber")) != normalize(address.house_number + address.house_number_suffix)
    ):
        return unknown("htp")
    area = row.get("Area")
    if area == "buildup":
        return api.Result("htp", "htp", "not_available", source="htp", detail="network_under_construction")
    if area != "stock":
        if row.get("Message") == "Es stehen keine Bandbreiten zur Verfügung.":
            return api.Result("htp", "htp", "not_available", source="htp", detail="no_bandwidth")
        return unknown("htp", "bookability_unclear")
    products = row.get("Products")
    if not isinstance(products, list):
        return unknown("htp", "invalid_response")
    technology = normalize(row.get("Technology"))
    tech = "fiber" if technology in ("glasfaser", "ftth", "fttb") else (
        "dsl" if technology in ("kupfer", "dsl", "vdsl") else "fixed_line")
    offers = []
    for product in products:
        if not isinstance(product, dict) or product.get("Available") is not True:
            continue
        if not str(product.get("ProductKey", "")).startswith("pk_surf"):
            continue
        info = product.get("BandwidthInfos")
        tiers = info.get("BandwidthInfo") if isinstance(info, dict) else None
        if not isinstance(tiers, list):
            continue
        for tier in tiers:
            if not isinstance(tier, dict):
                continue
            # The public order form uses these explicit rates in kbit/s.
            down = api.speed(tier.get("MaxBandwidthDown"))
            up = api.speed(tier.get("MaxBandwidthUp"))
            if down and down > 0:
                offers.append(api.Result("htp", "htp", "offered", tech, down / 1000,
                                         up / 1000 if up is not None else None, "htp"))
    return api.strongest(offers) if offers else unknown("htp", "no_recognized_tariff")


async def check_htp(address):
    async with aiohttp.ClientSession(timeout=TIMEOUT, headers={"X-Requested-With": "XMLHttpRequest"}) as session:
        async def query(mode, **kwargs):
            return await json_get(session, HTP, {
                "nameSpace": "tx_auwhtp_ajaxavailabilitycheck" + ("zip" if mode == "Zip" else "address"),
                "route": "availabilityCheck" + mode,
                **{f"requestParameter[{k}]": v for k, v in kwargs.items()},
            })
        result = await query("Zip", zip=address.postcode)
        if not isinstance(result, dict):
            return [unknown("htp", "invalid_response")]
        if result.get("success") == "false":
            return [unknown("htp", "postcode_unknown_or_not_served", {"postcode_lookup_completed":True, "postcode_recognized":False, "address_confirmed":False})]
        response = result.get("response")
        streets = response.get("streets") if isinstance(response, dict) else None
        if result.get("success") != "true" or not isinstance(streets, list):
            return [unknown("htp", "invalid_response")]
        matches = set()
        for street in streets:
            if not isinstance(street, str):
                continue
            match = re.fullmatch(r"(.+) \(([^()]+)\)", street)
            if match and normalize(match[1]) == normalize(address.street) and normalize(match[2]) == normalize(address.city):
                matches.add(street)
        if len(matches) != 1:
            return [unknown("htp")]
        payload = await query("Number", zip=address.postcode, street=matches.pop(),
                              number=address.house_number + address.house_number_suffix)
        return [parse_htp(payload, address)]
