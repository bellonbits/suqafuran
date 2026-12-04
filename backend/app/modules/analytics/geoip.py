"""Trusted Cloudflare/proxy GeoIP enrichment, User-Agent parsing, and bot filtering."""

from dataclasses import dataclass
import re
from typing import Optional, Tuple
from urllib.parse import urlparse

from fastapi import Request
from app.utils.security_alerts import COUNTRY_NAMES, get_real_client_ip, is_private_ip


# Coarse country capital centroids (used strictly as approximate fallback when CF lat/lon absent)
COUNTRY_CENTROIDS = {
    "KE": (-1.286389, 36.817223),
    "SO": (2.046934, 45.318161),
    "ET": (9.032000, 38.746900),
    "DJ": (11.588600, 43.145100),
    "UG": (0.347596, 32.582520),
    "TZ": (-6.792354, 39.208328),
    "RW": (-1.944073, 30.061885),
    "AE": (25.204849, 55.270783),
    "GB": (51.507351, -0.127758),
    "US": (39.828300, -98.579500),
}

BOT_UA_PATTERN = re.compile(
    r"(bot|crawler|spider|slurp|bingpreview|facebookexternalhit|whatsapp|telegrambot|"
    r"headlesschrome|phantomjs|python-requests|curl/|wget/|scrapy|ahrefs|semrush|uptime|pingdom|datadog)",
    re.IGNORECASE,
)

SEARCH_ENGINE_HOSTS = ("google.", "bing.", "duckduckgo.", "yahoo.", "yandex.", "baidu.")
SOCIAL_HOSTS = (
    "facebook.", "fb.", "instagram.", "t.co", "twitter.", "x.com",
    "tiktok.", "linkedin.", "youtube.", "youtu.be", "whatsapp.", "wa.me", "t.me",
)


@dataclass
class GeoInfo:
    country: str = "Unknown"
    country_code: Optional[str] = None
    region: Optional[str] = None
    city: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    trusted_source: str = "none"


def _parse_coord(raw: Optional[str], low: float, high: float) -> Optional[float]:
    if not raw:
        return None
    try:
        val = float(raw.strip())
        if low <= val <= high:
            # Round to ~1.1km precision (2 decimals) to avoid precise user tracking
            return round(val, 2)
    except (ValueError, TypeError):
        pass
    return None


def is_trusted_cloudflare_request(request: Request) -> bool:
    """
    Only trust Cloudflare geo headers when the request carries CF-Ray + CF-Connecting-IP
    and arrived through our local NGINX/Docker reverse proxy (private socket IP).
    """
    client_host = request.client.host if request.client else None
    has_cf_headers = bool(request.headers.get("cf-ray") and request.headers.get("cf-connecting-ip"))
    return has_cf_headers and is_private_ip(client_host)


def extract_geo_from_request(request: Request) -> GeoInfo:
    """
    Extract approximate geolocation from trusted Cloudflare reverse-proxy headers.
    Arbitrary client-supplied geo headers are never trusted.
    """
    if is_trusted_cloudflare_request(request):
        cc = (request.headers.get("cf-ipcountry") or "").strip().upper()
        if cc and cc not in ("XX", "T1"):
            country_name = COUNTRY_NAMES.get(cc, cc)
            region = (request.headers.get("cf-region") or "").strip()[:64] or None
            city = (request.headers.get("cf-ipcity") or "").strip()[:64] or None
            lat = _parse_coord(request.headers.get("cf-iplatitude"), -90.0, 90.0)
            lon = _parse_coord(request.headers.get("cf-iplongitude"), -180.0, 180.0)
            if (lat is None or lon is None) and cc in COUNTRY_CENTROIDS:
                lat, lon = COUNTRY_CENTROIDS[cc]
            return GeoInfo(
                country=country_name,
                country_code=cc,
                region=region,
                city=city,
                latitude=lat,
                longitude=lon,
                trusted_source="cloudflare",
            )

    # Check if IP is private (local dev/testing)
    ip = get_real_client_ip(request)
    if is_private_ip(ip):
        return GeoInfo(country="Local", country_code="LO", trusted_source="local")

    return GeoInfo(country="Unknown", trusted_source="none")


def parse_user_agent(ua: Optional[str]) -> Tuple[str, str, str, bool]:
    """Return (device_type, os_name, browser_name, is_bot)."""
    if not ua:
        return ("unknown", "Unknown", "Unknown", False)

    is_bot = bool(BOT_UA_PATTERN.search(ua))
    u = ua.lower()

    # Device type
    if "ipad" in u or "tablet" in u or ("android" in u and "mobile" not in u):
        device_type = "tablet"
    elif "mobile" in u or "iphone" in u or "android" in u or "ipod" in u:
        device_type = "mobile"
    else:
        device_type = "desktop"

    # OS
    if "iphone" in u or "ipad" in u or "ios" in u:
        os_name = "iOS"
    elif "android" in u:
        os_name = "Android"
    elif "windows" in u:
        os_name = "Windows"
    elif "mac os x" in u or "macintosh" in u:
        os_name = "macOS"
    elif "linux" in u:
        os_name = "Linux"
    else:
        os_name = "Other"

    # Browser
    if "edg/" in u or "edge/" in u:
        browser_name = "Edge"
    elif "opr/" in u or "opera" in u:
        browser_name = "Opera"
    elif "firefox/" in u or "fxios" in u:
        browser_name = "Firefox"
    elif "chrome/" in u or "crios" in u:
        browser_name = "Chrome"
    elif "safari/" in u:
        browser_name = "Safari"
    elif "capacitor" in u or "suqafuran" in u:
        browser_name = "Suqafuran App"
    else:
        browser_name = "Other"

    return (device_type, os_name, browser_name, is_bot)


def classify_traffic_channel(
    utm_source: Optional[str],
    utm_medium: Optional[str],
    referrer: Optional[str],
    own_hosts: Tuple[str, ...] = ("suqafuran.com", "www.suqafuran.com", "app.suqafuran.com"),
) -> Tuple[str, Optional[str]]:
    """Classify acquisition channel and extract normalized external referrer host."""
    medium = (utm_medium or "").strip().lower()
    source = (utm_source or "").strip().lower()

    ref_host: Optional[str] = None
    if referrer:
        try:
            parsed = urlparse(referrer)
            host = (parsed.hostname or "").lower()
            if host and host not in own_hosts:
                ref_host = host[:160]
        except Exception:
            ref_host = None

    if medium in ("cpc", "ppc", "paid", "paid_social", "display", "ads", "cpm") or "paid" in medium:
        return ("paid", ref_host)
    if medium in ("social", "organic_social") or any(s in source for s in ("facebook", "instagram", "tiktok", "whatsapp", "twitter", "x", "youtube")):
        return ("social", ref_host)
    if medium in ("email", "newsletter", "sms"):
        return (medium, ref_host)
    if medium == "organic" or any(s in source for s in ("google", "bing", "yahoo", "duckduckgo")):
        return ("organic_search", ref_host)
    if source:
        return ("campaign", ref_host)

    if ref_host:
        if any(se in ref_host for se in SEARCH_ENGINE_HOSTS):
            return ("organic_search", ref_host)
        if any(sh in ref_host for sh in SOCIAL_HOSTS):
            return ("social", ref_host)
        return ("referral", ref_host)

    return ("direct", None)
