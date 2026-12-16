"""IP -> location with a fallback chain: provider A, then provider B, then no location at all.

Enrichment is a nice-to-have, so it must never fail a submission: every provider gets a short
timeout, every error is caught, and "nobody answered" simply means the row is stored without geo.
"""
import hashlib
import ipaddress
import logging
from dataclasses import dataclass

import httpx

from app.config import get_settings

log = logging.getLogger("geo")


@dataclass
class Geo:
    country: str
    country_code: str
    city: str
    provider: str


class ProviderDown(Exception):
    pass


class IpApi:
    """ip-api.com: free, no key, 45 requests/minute. The free tier is plain HTTP."""
    name = "ip-api"

    def lookup(self, ip: str, client: httpx.Client) -> Geo:
        r = client.get(f"http://ip-api.com/json/{ip}", params={"fields": "status,message,country,countryCode,city"})
        r.raise_for_status()
        d = r.json()
        if d.get("status") != "success":
            raise ProviderDown(d.get("message", "lookup failed"))
        return Geo(d["country"], d["countryCode"], d.get("city", ""), self.name)


class IpapiCo:
    """ipapi.co: free tier of about 1,000 lookups a day, no key."""
    name = "ipapi"

    def lookup(self, ip: str, client: httpx.Client) -> Geo:
        r = client.get(f"https://ipapi.co/{ip}/json/", headers={"User-Agent": "widget-platform/1.0"})
        r.raise_for_status()
        d = r.json()
        if d.get("error") or not d.get("country_name"):
            raise ProviderDown(d.get("reason", "lookup failed"))
        return Geo(d["country_name"], d.get("country_code", ""), d.get("city", ""), self.name)


MOCK_PLACES = [
    ("Malaysia", "MY", "Kuching"), ("Bangladesh", "BD", "Dhaka"), ("Singapore", "SG", "Singapore"),
    ("Australia", "AU", "Melbourne"), ("United Kingdom", "GB", "London"), ("Germany", "DE", "Berlin"),
]


class Mock:
    """Deterministic stand-in: the same IP always maps to the same place. No network."""

    def __init__(self, name: str):
        self.name = name

    def lookup(self, ip: str, client: httpx.Client) -> Geo:
        idx = int(hashlib.sha256(ip.encode()).hexdigest(), 16) % len(MOCK_PLACES)
        country, code, city = MOCK_PLACES[idx]
        return Geo(country, code, city, self.name)


REGISTRY = {"ip-api": IpApi, "ipapi": IpapiCo}


def build_providers(names: list[str]) -> list:
    return [Mock(n) if n.startswith("mock") else REGISTRY[n]() for n in names]


def lookup_ip(ip: str | None) -> str | None:
    """The IP we actually look up. Private/loopback addresses have no location; use GEO_DEV_IP in dev."""
    if not ip:
        return None
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if addr.is_private or addr.is_loopback or addr.is_link_local:
        return get_settings().geo_dev_ip or None
    return ip


def enrich(ip: str | None, down: set[int] = frozenset(), providers: list | None = None) -> Geo | None:
    """Try each provider in order. `down` holds positions forced off by the chaos switches (0 = A, 1 = B)."""
    target = lookup_ip(ip)
    if target is None:
        return None
    settings = get_settings()
    providers = providers if providers is not None else build_providers(settings.geo_provider_list)
    with httpx.Client(timeout=settings.geo_timeout_seconds) as client:
        for position, provider in enumerate(providers):
            try:
                if position in down:
                    raise ProviderDown("switched off (chaos)")
                geo = provider.lookup(target, client)
                log.info("%s answered", provider.name)
                return geo
            except Exception as exc:  # any failure (timeout, 5xx, bad JSON) means: try the next one
                log.warning("%s failed (%s), trying next provider", provider.name, type(exc).__name__)
    log.warning("all providers failed, storing without location")
    return None
