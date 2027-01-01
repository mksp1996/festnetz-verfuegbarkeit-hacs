"""Non-address regional references and explicitly user-confirmed fallback results."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from . import api

MANUAL_TTL = timedelta(days=30)
TECHNOLOGIES = ("dsl", "fiber", "cable", "fixed_line")
# Provider-authored regional references. These never imply coverage of an address,
# nor do they establish a negative result outside a listed expansion project.
REGIONAL_REFERENCES = {
    "vodafone": ("https://www.vodafone.de/privat/internet/verfuegbarkeit-pruefen.html",
                 "Official cable, DSL and fiber address check"),
    "1und1": ("https://www.1und1.de/glasfaser/verfuegbarkeit/", "Additional official fiber check"),
    "pyur": ("https://www.pyur.com/privat/internet/glasfaser/ausbauprojekte", "Fiber expansion projects"),
    "netcologne": ("https://www.netcologne.de/privatkunden/faq/glasfaser/ausbau/ist-company-name-bei-mir-verfuegbar/",
                   "Municipal fiber expansion information"),
    "m_net": ("https://www.m-net.de/ueber-m-net/unternehmen", "Parts of Bavaria, Greater Ulm, Main-Kinzig district"),
    "ewe": ("https://www.ewe.de/internetgebiete", "Published DSL and fiber towns; non-exhaustive"),
    "dns_net": ("https://www.dns-net.de/verfuegbarkeit", "Berlin, Brandenburg, Saxony-Anhalt"),
    "htp": ("https://www.htp.net/anschlussgebiet", "Hanover, Hildesheim, Peine, Wolfenbüttel, Hameln-Pyrmont, Braunschweig"),
    "energis": ("https://energis.de/internet/glasfaserausbau", "Saarland fiber expansion"),
}


def make_manual_record(status, technology, down, up, confirmed, now=None):
    """Validate a result taken from an official address check, not a coverage map."""
    if confirmed is not True or status not in ("offered", "not_available"):
        raise ValueError("confirmation_required")
    if status == "not_available":
        if down not in (None, "") or up not in (None, ""):
            raise ValueError("invalid_manual_result")
        technology = None
    elif technology not in TECHNOLOGIES:
        raise ValueError("invalid_manual_result")
    rates = []
    for value in (down, up):
        if value in ("", None):
            rates.append(None)
            continue
        rate = api.speed(value)
        if rate is None or rate <= 0 or rate > 100000:
            raise ValueError("invalid_manual_result")
        rates.append(rate)
    now = now or datetime.now(timezone.utc)
    return {"status": status, "technology": technology, "download_mbps": rates[0],
            "upload_mbps": rates[1], "confirmed_at": now.isoformat()}


def _valid_record(record, now):
    if not isinstance(record, dict):
        return None
    try:
        when = datetime.fromisoformat(record["confirmed_at"])
        if when.tzinfo is None or not timedelta(0) <= now - when < MANUAL_TTL:
            return None
        return make_manual_record(record["status"], record.get("technology"),
                                  record.get("download_mbps"), record.get("upload_mbps"), True, when)
    except (ValueError, KeyError, TypeError, OverflowError):
        return None


def supplement(result, manual, now):
    """Prefer a current automatic decision, fill only a matching incomplete offer."""
    evidence = dict(result.evidence or {})
    incomplete = (result.status in ("unknown", "not_checked") or
                  result.status == "offered" and (result.download_mbps is None or result.upload_mbps is None))
    if incomplete:
        evidence["manual_check_url"] = api.CATALOG[result.provider][1]
        if result.provider in REGIONAL_REFERENCES:
            url, scope = REGIONAL_REFERENCES[result.provider]
            evidence["regional_reference"] = {"url": url, "description": scope,
                                              "scope": "general_information_not_address_availability"}
    record = _valid_record(manual, now)
    if record:
        manual_evidence = {"confirmed_at": record["confirmed_at"], "basis": "user_confirmed_official_address_check",
                           "auto_status": result.status, "auto_detail": result.detail}
        if result.status in ("unknown", "not_checked"):
            evidence["manual_result"] = manual_evidence
            return api.Result(result.provider, result.name, record["status"], record["technology"],
                              record["download_mbps"], record["upload_mbps"], "manual",
                              "user_confirmed_official_address_check", evidence)
        if (result.status == record["status"] == "offered"
                and result.technology == record["technology"]
                and record["download_mbps"] is not None
                and (result.download_mbps is None or result.download_mbps == record["download_mbps"])):
            # Compare the same technology and downstream tier. Do not mix a
            # different download tier's upload or overwrite automatic data.
            down = result.download_mbps if result.download_mbps is not None else record["download_mbps"]
            up = result.upload_mbps if result.upload_mbps is not None else record["upload_mbps"]
            if down != result.download_mbps or up != result.upload_mbps:
                evidence["manual_result"] = {**manual_evidence, "supplemented_fields": [
                    k for k, old, new in (("download_mbps", result.download_mbps, down),
                                          ("upload_mbps", result.upload_mbps, up)) if old != new]}
                return replace(result, download_mbps=down, upload_mbps=up, evidence=evidence,
                               detail="auto_offer_with_user_confirmed_rates")
        # Manual evidence never hides a current contradictory automatic decision.
        evidence["manual_result"] = {**manual_evidence, "used": False}
    elif manual:
        evidence["manual_result_expired_or_invalid"] = True
    return replace(result, evidence=evidence or None)
