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

CATALOG = {
    "telekom": ("Telekom", "https://www.telekom.de/netz/dsl-vdsl-lte-verfuegbarkeit"),
    "vodafone": ("Vodafone", "https://www.vodafone.de/privat/internet/verfuegbarkeit-pruefen.html"),
    "1und1": ("1&1", "https://dsl.1und1.de/dsl-verfuegbarkeit"),
    "o2": ("O2", "https://www.o2online.de/e-shop/internet-festnetz"),
    "deutsche_glasfaser": ("Deutsche Glasfaser", "https://www.deutsche-glasfaser.de/"),
    "stiegeler": ("Stiegeler", "https://stiegeler.com/verfuegbarkeit-pruefen/"),
    "pyur": ("PŸUR", "https://www.pyur.com/privat/internet/verfuegbarkeit"),
    "netcologne": ("NetCologne", "https://www.netcologne.de/privatkunden/verfuegbarkeit/"),
    "m_net": ("M-net", "https://www.m-net.de/"),
    "ewe": ("EWE", "https://www.ewe.de/"),
    "dns_net": ("DNS:NET", "https://www.dns-net.de/verfuegbarkeit"),
    "htp": ("htp", "https://www.htp.net/internet-verfuegbarkeit-pruefen"),
    "wilhelm_tel": ("wilhelm.tel", "https://www.wilhelm-tel.de/privatkundinnen"),
    "inexio": ("inexio", "https://www.inexio.net/"),
    "easybell": ("Easybell", "https://www.easybell.de/"),
    "energis": ("energis", "https://energis.de/internet"),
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
    evidence: dict | None = None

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

async def collect(address, settings):
    """All supported providers run on every check; no comparison service."""
    from . import alternatives, direct, pending
    from functools import partial
    jobs = {
        "telekom": partial(check_telekom,address),
        "stiegeler": partial(check_stiegeler,address),
        "easybell": partial(direct.check_easybell,address),
        "deutsche_glasfaser": partial(direct.check_dg,address),
        "inexio": partial(direct.check_inexio,address),
        "ewe": partial(direct.check_ewe,address),
        "htp": partial(direct.check_htp,address),
        "netcologne": partial(alternatives.check_netcologne,address),
        "o2": partial(alternatives.check_o2,address),
        "wilhelm_tel": partial(alternatives.check_wilhelm,address),
        "1und1": partial(pending.check_1und1,address),
        "dns_net": partial(pending.check_dns_net,address),
        **{key:partial(pending.check_public_page,key) for key in pending.PUBLIC_PAGES},
    }

    async def run(job):
        # A single ordinary retry for transient failures; no retry for CAPTCHA,
        # access denied, throttling or a provider's negative address result.
        for attempt in range(2):
            try:
                return await job()
            except (aiohttp.ClientConnectionError, TimeoutError, direct.DirectError) as exc:
                transient = isinstance(exc,(aiohttp.ClientConnectionError,TimeoutError)) or str(exc) in (
                    "http_500","http_502","http_503","http_504")
                if attempt or not transient:
                    raise
                await asyncio.sleep(1)

    results = {key: Result(key, name, "not_checked", detail="no_verified_direct_interface")
               for key, (name, _) in CATALOG.items()}
    statuses = {key:"manual_required" for key in CATALOG if key not in jobs}
    for source, value in zip(jobs, await asyncio.gather(*(run(job) for job in jobs.values()), return_exceptions=True)):
        if isinstance(value, asyncio.CancelledError):
            raise value
        if isinstance(value, Exception):
            if isinstance(value, telekom.CaptchaRequired):
                status = "captcha_required"
            elif isinstance(value, TimeoutError):
                status = "timeout"
            elif isinstance(value,aiohttp.ClientConnectionError):
                status = "connection_error"
            elif isinstance(value,direct.DirectError) and re.fullmatch(r"[a-z0-9_]{1,70}",str(value)):
                status = str(value)
            else:
                status = "error"
            statuses[source] = status
            results[source] = Result(source, CATALOG[source][0], "unknown", source=source, detail=status)
            continue
        row = next((r for r in value if r.provider==source), None)
        if row is None:
            statuses[source] = "empty_response"
            results[source] = Result(source,CATALOG[source][0],"unknown",source=source,detail="empty_response")
            continue
        statuses[source] = "ok" if row.status in ("offered","not_available") else (row.detail or row.status)
        for row in value:
            results[row.provider] = row
    now = datetime.now(timezone.utc)
    data = {"providers": {key: asdict(value) for key, value in results.items()},
            "sources": statuses, "checked_at": now}
    return apply_supplements(data, settings.get("manual_results", {}), now)


def apply_supplements(data, manual, now=None):
    """Overlay locally stored confirmed data without repeating provider calls."""
    from .supplements import supplement
    now = now or datetime.now(timezone.utc)
    manual = manual if isinstance(manual, dict) else {}
    results = {}
    statuses = dict(data["sources"])
    for key, row in data["providers"].items():
        result = supplement(Result(**row), manual.get(key), now)
        results[key] = asdict(result)
        if result.source == "manual":
            statuses[key] = "manual"
    return {**data, "providers": results, "sources": statuses}
