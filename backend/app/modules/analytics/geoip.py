"""Trusted Cloudflare/proxy GeoIP enrichment, User-Agent parsing, and bot filtering."""

from dataclasses import dataclass
import json
import logging
import os
import re
from typing import Dict, Optional, Tuple
from urllib.parse import urlparse
import urllib.request

from fastapi import Request
from app.utils.security_alerts import COUNTRY_NAMES, get_real_client_ip, is_private_ip

logger = logging.getLogger(__name__)

# Bounded in-memory IP geolocation cache (24h entries also cached in Redis when available)
_CITY_GEO_CACHE: Dict[str, "GeoInfo"] = {}
_CITY_GEO_CACHE_MAX = 5000


# Coarse country capital centroids (used strictly as approximate fallback when CF lat/lon absent)
COUNTRY_CENTROIDS = {
    "KE": (-1.29, 36.82),
    "SO": (2.05, 45.32),
    "ET": (9.03, 38.75),
    "DJ": (11.59, 43.15),
    "UG": (0.35, 32.58),
    "TZ": (-6.79, 39.21),
    "RW": (-1.94, 30.06),
    "BI": (-3.38, 29.36),
    "SS": (4.85, 31.58),
    "SD": (15.50, 32.56),
    "ER": (15.33, 38.93),
    "ZA": (-26.20, 28.05),
    "NG": (6.52, 3.38),
    "GH": (5.60, -0.19),
    "EG": (30.04, 31.24),
    "MA": (33.57, -7.59),
    "CD": (-4.44, 15.27),
    "ZM": (-15.39, 28.32),
    "ZW": (-17.83, 31.05),
    "MW": (-13.96, 33.77),
    "AE": (25.20, 55.27),
    "SA": (24.71, 46.68),
    "QA": (25.29, 51.53),
    "OM": (23.59, 58.38),
    "KW": (29.38, 47.98),
    "TR": (41.01, 28.98),
    "GB": (51.51, -0.13),
    "US": (39.83, -98.58),
    "CA": (43.65, -79.38),
    "SE": (59.33, 18.07),
    "NO": (59.91, 10.75),
    "DK": (55.68, 12.57),
    "FI": (60.17, 24.94),
    "NL": (52.37, 4.90),
    "DE": (52.52, 13.40),
    "FR": (48.86, 2.35),
    "IT": (41.90, 12.50),
    "ES": (40.42, -3.70),
    "CH": (47.37, 8.54),
    "BE": (50.85, 4.35),
    "IE": (53.35, -6.26),
    "AU": (-33.87, 151.21),
    "NZ": (-36.85, 174.76),
    "IN": (28.61, 77.21),
    "CN": (39.90, 116.41),
    "MY": (3.14, 101.69),
    "SG": (1.35, 103.82),
    "JP": (35.68, 139.65),
}

CF_RAY_PATTERN = re.compile(r"^[0-9a-fA-F]{16}-[A-Z]{3}$")

BOT_UA_PATTERN = re.compile(
    r"(bot|crawler|spider|slurp|bingpreview|facebookexternalhit|whatsapp|telegrambot|"
    r"headlesschrome|headless|phantomjs|playwright|puppeteer|selenium|"
    r"python-requests|go-http-client|aiohttp|httpx|urllib|libwww-perl|"
    r"curl/|wget/|scrapy|ahrefs|semrush|mj12bot|dotbot|bytespider|petalbot|"
    r"gptbot|claudebot|anthropic-ai|ccbot|applebot|duckduckbot|baiduspider|yandexbot|"
    r"sipscan|zgrab|masscan|nikto|sqlmap|nuclei|uptime|pingdom|datadog)",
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
    Trust Cloudflare geo headers when the request carries a valid CF-Ray + CF-Connecting-IP
    and arrived through our local NGINX reverse proxy.

    Note: Uvicorn runs with ``--proxy-headers`` behind NGINX (inside an isolated Docker
    network where port 8000 is never publicly exposed), so ``request.client.host`` may
    already be rewritten to the visitor's public IP while ``X-Forwarded-For`` / ``X-Real-IP``
    were injected by NGINX. We therefore validate the Cloudflare Ray ID format as well.
    """
    cf_ray = (request.headers.get("cf-ray") or "").strip()
    cf_ip = (request.headers.get("cf-connecting-ip") or "").strip()
    if not (cf_ray and cf_ip):
        return False

    client_host = request.client.host if request.client else None
    if is_private_ip(client_host):
        return True

    # Behind uvicorn --proxy-headers: NGINX sets X-Real-IP / X-Forwarded-For and Cloudflare sets a valid CF-Ray
    has_proxy_hdr = bool(request.headers.get("x-forwarded-for") or request.headers.get("x-real-ip"))
    return has_proxy_hdr and bool(CF_RAY_PATTERN.match(cf_ray))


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
        return GeoInfo(country="Local", country_code="LO", city="Unknown City", trusted_source="local")

    return GeoInfo(country="Unknown", city="Unknown City", trusted_source="none")


def enrich_city_geolocation(geo: GeoInfo, client_ip: Optional[str]) -> GeoInfo:
    """
    Server-side city-level IP geolocation enrichment (called asynchronously inside
    background telemetry workers — never blocks customer HTTP responses and NEVER
    infers a visitor's city from their registered account address).

    Resolution order:
    1. Keep trusted Cloudflare CF-IPCity / CF-Region / CF-IPLatitude if already present.
    2. Check Redis (24h TTL) & bounded in-memory cache for public IPs.
    3. Optional local MaxMind GeoLite2 .mmdb database if GEOIP_DB_PATH is configured.
    4. Cached server-side lookup via ip-api.com (skipped in testing & private IPs).
    5. Fall back explicitly to "Unknown City" rather than inventing a city.
    """
    if geo.city and geo.city != "Unknown City":
        return geo

    if not client_ip or is_private_ip(client_ip):
        return GeoInfo(
            country=geo.country,
            country_code=geo.country_code,
            region=geo.region,
            city=geo.city or "Unknown City",
            latitude=geo.latitude,
            longitude=geo.longitude,
            trusted_source=geo.trusted_source,
        )

    # 1. Fast in-memory cache
    cached = _CITY_GEO_CACHE.get(client_ip)
    if cached is not None:
        return GeoInfo(
            country=geo.country if geo.country != "Unknown" else cached.country,
            country_code=geo.country_code or cached.country_code,
            region=geo.region or cached.region,
            city=cached.city or "Unknown City",
            latitude=geo.latitude if geo.latitude is not None else cached.latitude,
            longitude=geo.longitude if geo.longitude is not None else cached.longitude,
            trusted_source=geo.trusted_source if geo.trusted_source != "none" else cached.trusted_source,
        )

    # 2. Redis 24h cache
    try:
        from app.modules.analytics.session_manager import session_manager
        r = session_manager._ensure_redis()
        if r is not None:
            raw = r.get(f"vi:geoip:{client_ip}")
            if raw:
                d = json.loads(raw)
                resolved = GeoInfo(
                    country=geo.country if geo.country != "Unknown" else d.get("country", "Unknown"),
                    country_code=geo.country_code or d.get("country_code"),
                    region=geo.region or d.get("region"),
                    city=d.get("city") or "Unknown City",
                    latitude=d.get("latitude") if d.get("latitude") is not None else geo.latitude,
                    longitude=d.get("longitude") if d.get("longitude") is not None else geo.longitude,
                    trusted_source=geo.trusted_source if geo.trusted_source != "none" else "ip_geo_cache",
                )
                if len(_CITY_GEO_CACHE) >= _CITY_GEO_CACHE_MAX:
                    _CITY_GEO_CACHE.clear()
                _CITY_GEO_CACHE[client_ip] = resolved
                return resolved
    except Exception:
        pass

    # Skip remote network lookup during automated tests
    if os.getenv("TESTING", "").lower() == "true" or os.getenv("ENVIRONMENT") == "testing":
        return GeoInfo(
            country=geo.country,
            country_code=geo.country_code,
            region=geo.region,
            city=geo.city or "Unknown City",
            latitude=geo.latitude,
            longitude=geo.longitude,
            trusted_source=geo.trusted_source,
        )

    # 3. Optional local MaxMind GeoLite2 .mmdb lookup
    mmdb_path = os.getenv("GEOIP_DB_PATH")
    if mmdb_path and os.path.exists(mmdb_path):
        try:
            import geoip2.database  # type: ignore
            with geoip2.database.Reader(mmdb_path) as reader:
                rec = reader.city(client_ip)
                cc = (rec.country.iso_code or "").upper() or geo.country_code
                c_name = COUNTRY_NAMES.get(cc, rec.country.name or geo.country) if cc else geo.country
                city_name = (rec.city.name or "").strip()[:64] or "Unknown City"
                reg_name = (rec.subdivisions.most_specific.name or "").strip()[:64] or geo.region
                lat = round(float(rec.location.latitude), 2) if rec.location.latitude is not None else geo.latitude
                lon = round(float(rec.location.longitude), 2) if rec.location.longitude is not None else geo.longitude
                resolved = GeoInfo(
                    country=c_name,
                    country_code=cc,
                    region=reg_name,
                    city=city_name,
                    latitude=lat,
                    longitude=lon,
                    trusted_source="maxmind",
                )
                _cache_geo(client_ip, resolved)
                return resolved
        except Exception as e:
            logger.debug(f"[VisitorIntelligence] MaxMind lookup failed for {client_ip}: {e}")

    # 4. Dynamic server-side IP geolocation lookup (resolves Nairobi, Mombasa, Kisumu, etc. dynamically)
    try:
        url = f"http://ip-api.com/json/{client_ip}?fields=status,country,countryCode,regionName,city,lat,lon"
        req = urllib.request.Request(url, headers={"User-Agent": "Suqafuran-CityGeoIP/1.0"})
        with urllib.request.urlopen(req, timeout=1.2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("status") == "success":
                cc = (data.get("countryCode") or "").strip().upper() or geo.country_code
                c_name = COUNTRY_NAMES.get(cc, data.get("country") or geo.country) if cc else geo.country
                city_name = (data.get("city") or "").strip()[:64] or "Unknown City"
                reg_name = (data.get("regionName") or "").strip()[:64] or geo.region
                lat = round(float(data["lat"]), 2) if data.get("lat") is not None else geo.latitude
                lon = round(float(data["lon"]), 2) if data.get("lon") is not None else geo.longitude
                if (lat is None or lon is None) and cc in COUNTRY_CENTROIDS:
                    lat, lon = COUNTRY_CENTROIDS[cc]
                resolved = GeoInfo(
                    country=c_name,
                    country_code=cc,
                    region=reg_name,
                    city=city_name,
                    latitude=lat,
                    longitude=lon,
                    trusted_source="ip_api",
                )
                _cache_geo(client_ip, resolved)
                return resolved
    except Exception as e:
        logger.debug(f"[VisitorIntelligence] IP city lookup skipped for {client_ip}: {e}")

    return GeoInfo(
        country=geo.country,
        country_code=geo.country_code,
        region=geo.region,
        city=geo.city or "Unknown City",
        latitude=geo.latitude,
        longitude=geo.longitude,
        trusted_source=geo.trusted_source,
    )


def _cache_geo(ip: str, info: GeoInfo) -> None:
    if len(_CITY_GEO_CACHE) >= _CITY_GEO_CACHE_MAX:
        _CITY_GEO_CACHE.clear()
    _CITY_GEO_CACHE[ip] = info
    try:
        from app.modules.analytics.session_manager import session_manager
        r = session_manager._ensure_redis()
        if r is not None:
            r.set(
                f"vi:geoip:{ip}",
                json.dumps({
                    "country": info.country,
                    "country_code": info.country_code,
                    "region": info.region,
                    "city": info.city,
                    "latitude": info.latitude,
                    "longitude": info.longitude,
                }),
                ex=86400,
            )
    except Exception:
        pass


SEARCH_CRAWLER_PATTERN = re.compile(
    r"(googlebot|bingbot|duckduckbot|baiduspider|yandexbot|slurp|applebot|bingpreview)",
    re.IGNORECASE,
)
SOCIAL_CRAWLER_PATTERN = re.compile(
    r"(facebookexternalhit|facebot|twitterbot|linkedinbot|whatsapp|telegrambot|discordbot|slackbot)",
    re.IGNORECASE,
)
VERIFIED_MONITOR_PATTERN = re.compile(
    r"(uptimerobot|pingdom|datadog|prometheus|grafana|cloudflare-healthchecks|statuscake|betterstack)",
    re.IGNORECASE,
)
SUSPICIOUS_BOT_PATTERN = re.compile(
    r"(headlesschrome|headless|phantomjs|playwright|puppeteer|selenium|"
    r"python-requests|go-http-client|aiohttp|httpx|urllib|libwww-perl|"
    r"curl/|wget/|scrapy|ahrefs|semrush|mj12bot|dotbot|bytespider|petalbot|"
    r"gptbot|claudebot|anthropic-ai|ccbot|sipscan|zgrab|masscan|nikto|sqlmap|nuclei)",
    re.IGNORECASE,
)


def classify_traffic_source(request: Request) -> str:
    """
    Classify request into 6 non-overlapping categories:
      1. human
      2. search_crawler
      3. social_crawler
      4. verified_monitor
      5. suspicious_bot
      6. unknown

    Never classifies every non-browser request as a bot: native Capacitor/mobile
    clients and ambiguous API clients without bot signatures map to 'human' or 'unknown'.
    """
    # Check Cloudflare Bot Management score header if available (1 = automated, >=30 = likely human)
    cf_bot_score = request.headers.get("cf-bot-score")
    if cf_bot_score and cf_bot_score.isdigit() and int(cf_bot_score) <= 10:
        return "suspicious_bot"

    ua = (request.headers.get("user-agent") or "").strip()
    if not ua:
        return "suspicious_bot"

    if VERIFIED_MONITOR_PATTERN.search(ua):
        return "verified_monitor"
    if SEARCH_CRAWLER_PATTERN.search(ua):
        return "search_crawler"
    if SOCIAL_CRAWLER_PATTERN.search(ua):
        return "social_crawler"
    if SUSPICIOUS_BOT_PATTERN.search(ua):
        return "suspicious_bot"

    u_lower = ua.lower()
    is_native_app = (
        "suqafuran" in u_lower
        or "capacitor" in u_lower
        or (request.headers.get("x-client-platform") or "").lower() in ("android", "ios")
    )
    if is_native_app:
        return "human"

    has_browser_ua = any(tok in u_lower for tok in ("mozilla/", "chrome/", "safari/", "firefox/", "edg/", "crios/"))
    if has_browser_ua and request.headers.get("accept-language"):
        return "human"

    return "unknown"


def is_suspicious_request(request: Request) -> bool:
    """Detect automated probes lacking standard browser/app signals."""
    ua = (request.headers.get("user-agent") or "").strip()
    if not ua:
        return True
    if BOT_UA_PATTERN.search(ua):
        return True
    u_lower = ua.lower()
    is_native_client = "suqafuran" in u_lower or "capacitor" in u_lower or "cfnetwork" in u_lower or "okhttp" in u_lower
    if not is_native_client and not request.headers.get("accept-language"):
        return True
    return False


def parse_user_agent(ua: Optional[str]) -> Tuple[str, str, str, bool]:
    """Return (device_type, os_name, browser_name, is_bot)."""
    if not ua or not ua.strip():
        return ("unknown", "Unknown", "Unknown", True)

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
