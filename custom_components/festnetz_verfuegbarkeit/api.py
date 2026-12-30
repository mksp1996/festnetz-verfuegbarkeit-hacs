"""Read-only, isolated availability sources; no result is inferred from coverage."""
import asyncio
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import math
import re
import unicodedata
import aiohttp

from . import telekom

STIEGELER = "https://stiegeler.com/wp-json/stiegeler-order/v1/availability"
APIFY = "https://api.apify.com/v2/actors/mou_s~check24-dsl-internet-vergleich/run-sync-get-dataset-items"

CATALOG = {
    "telekom": ("Telekom", "https://www.telekom.de/netz/dsl-vdsl-lte-verfuegbarkeit"),
    "vodafone": ("Vodafone", "https://www.vodafone.de/privat/internet.html"),
    "1und1": ("1&1", "https://dsl.1und1.de/dsl-verfuegbarkeit"),
    "o2": ("O2", "https://www.o2online.de/internet-festnetz/"),
    "deutsche_glasfaser": ("Deutsche Glasfaser", "https://www.deutsche-glasfaser.de/"),
    "stiegeler": ("Stiegeler", "https://stiegeler.com/verfuegbarkeit-pruefen/"),
    "pyur": ("PŸUR", "https://www.pyur.com/"),
    "netcologne": ("NetCologne", "https://www.netcologne.de/"),
    "m_net": ("M-net", "https://www.m-net.de/"),
    "ewe": ("EWE", "https://www.ewe.de/"),
    "dns_net": ("DNS:NET", "https://www.dns-net.de/"),
    "htp": ("htp", "https://www.htp.net/"),
    "wilhelm_tel": ("wilhelm.tel", "https://www.wilhelm-tel.de/"),
    "inexio": ("inexio", "https://www.inexio.net/"),
    "energis": ("energis", "https://www.energis.de/"),
}

@dataclass(frozen=True)
class Result:
    provider: str
    name: str
    status: str
    technology: str | None = None
    download_mbps: float | None = None
    upload_mbps: float | None = None
    source: str | None = None
    detail: str | None = None

def provider_id(name):
    key = unicodedata.normalize("NFKD", name.casefold())
    key = "".join(c for c in key if not unicodedata.combining(c))
    key = re.sub(r"[^a-z0-9]+", "_", key).strip("_")
    return {"1_1": "1und1", "1_und_1": "1und1", "deutsche_telekom": "telekom",
            "telekom_deutschland": "telekom", "telefonica": "o2",
            "o2_telefonica": "o2", "pyur": "pyur", "mnet": "m_net",
            "vodafone_kabel": "vodafone"}.get(key, key)

def speed(value):
    """Parse explicit Mbps values; unknown is not zero."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        match = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(?:(?:m(?:bit|bps)(?:/s)?))?\s*", value, re.I)
        if not match:
            return None
        value = float(match[1].replace(",", "."))
    if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return None
    return float(value)

def strongest(rows):
    return max(rows, key=lambda x: (x.download_mbps or 0, x.upload_mbps or 0))

def parse_stiegeler(payload):
    name = "Stiegeler"
    if not isinstance(payload, dict) or not isinstance(payload.get("services"), list) or not isinstance(payload.get("suggestions"), list):
        raise ValueError("Invalid response")
    if payload["suggestions"]:
        return Result("stiegeler", name, "unknown", source="stiegeler", detail="ambiguous_address")
    if not payload["services"]:
        return Result("stiegeler", name, "not_available", source="stiegeler")
    rows = []
    for service in payload["services"]:
        if not isinstance(service, dict):
            raise ValueError("Invalid tariff")
        tariff = str(service.get("name", "")).casefold()
        down = speed(service.get("downloadMbit"))
        up = speed(service.get("uploadMbit"))
        tech = "fiber" if any(k in tariff for k in ("ftth", "glasfaser")) else "dsl" if "dsl" in tariff else "fixed_line"
        rows.append(Result("stiegeler", name, "offered", tech, down, up, "stiegeler"))
    return strongest(rows)

async def check_stiegeler(address):
    params = {"postcode": address.postcode, "city": address.city, "street": address.street,
              "housenumber": address.house_number, "housenumberExtension": address.house_number_suffix}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        async with session.get(STIEGELER, params=params, allow_redirects=False) as response:
            if response.status != 200:
                raise ValueError("HTTP failure")
            return [parse_stiegeler(await response.json(content_type=None))]

async def check_telekom(address):
    data = await telekom.async_check(address)
    if data.preferred_technology == "fiber":
        result = Result("telekom", "Telekom", "offered", "fiber",
                        data.preferred_mbps("downstream"), data.preferred_mbps("upstream"),
                        "telekom_" + data.fiber_source, data.fiber_status)
    elif data.downstream > 0:
        result = Result("telekom", "Telekom", "offered", "fixed_line",
                        data.mbps("downstream"), data.mbps("upstream"), "telekom_ace", data.fiber_status)
    else:
        status = "not_available" if data.fiber_offered is False and data.tmap_status == "no_available_fiber" else "unknown"
        result = Result("telekom", "Telekom", status, source="telekom_ace", detail=data.fiber_status)
    return [result]

def parse_comparison(payload, address):
    """Only explicit fixed-line tariffs in results for the requested city/ZIP.
    The Actor is external; its response has no street/building ID to cross-check.
    Absence of an offer never proves unavailability.
    """
    if not isinstance(payload, list):
        raise ValueError("Invalid comparison data")
    rows = {}
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("Invalid tariff")
        if str(item.get("zip", "")) != address.postcode or str(item.get("city", "")).strip().casefold() != address.city.casefold():
            continue
        if item.get("isLTE5G") is not False:
            continue
        name = item.get("provider")
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            continue
        key = provider_id(name)
        if not key:
            continue
        down = speed(item.get("speedMbit"))
        if down is None or down <= 0:
            continue
        tariff = str(item.get("tariffName", "")).casefold()
        tech = ("fiber" if item.get("isGlasfaser") is True
                else "cable" if any(k in tariff for k in ("kabel", "cable"))
                else "dsl" if "dsl" in tariff else "fixed_line")
        result = Result(key, CATALOG.get(key, (name.strip(),))[0], "offered", tech, down,
                        None, "check24_apify", "external_comparison_not_independently_address_verified")
        if key not in rows:
            rows[key] = result
        else:
            rows[key] = strongest([rows[key], result])
    return list(rows.values())

async def check_comparison(address, token):
    request = {"addresses": [{"zip": address.postcode, "city": address.city, "street": address.street,
                              "streetNumber": address.house_number + address.house_number_suffix}],
               "customerType": "new", "maxResultsPerAddress": 0}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=180)) as session:
        async with session.post(APIFY, json=request, headers={"Authorization": "Bearer " + token},
                                allow_redirects=False) as response:
            if response.status not in (200, 201):
                raise ValueError("Comparison HTTP failure")
            return parse_comparison(await response.json(content_type=None), address)

async def collect(address, settings):
    jobs = {}
    if settings.get("telekom", True):
        jobs["telekom"] = check_telekom(address)
    if settings.get("stiegeler", False):
        jobs["stiegeler"] = check_stiegeler(address)
    if settings.get("enable_comparison") and settings.get("apify_token"):
        jobs["check24_apify"] = check_comparison(address, settings["apify_token"])
    results = {key: Result(key, name, "not_checked", detail="no_enabled_automatic_source")
               for key, (name, _) in CATALOG.items()}
    statuses = {}
    for source, value in zip(jobs, await asyncio.gather(*jobs.values(), return_exceptions=True)):
        if isinstance(value, Exception):
            statuses[source] = "captcha_required" if isinstance(value, telekom.CaptchaRequired) else "error"
            if source in results:
                results[source] = Result(source, CATALOG[source][0], "unknown", source=source, detail=statuses[source])
            continue
        statuses[source] = "ok"
        for row in value:
            existing = results.get(row.provider)
            if existing and existing.status == "offered":
                if row.status == "offered":
                    # Preserve both directions from the chosen tariff. Prefer direct data on ties.
                    if (row.download_mbps or 0) > (existing.download_mbps or 0):
                        results[row.provider] = row
                continue
            if row.status == "offered" or not existing or existing.status == "not_checked" or source != "check24_apify":
                results[row.provider] = row
    return {"providers": {key: asdict(value) for key, value in results.items()},
            "sources": statuses, "checked_at": datetime.now(timezone.utc)}
