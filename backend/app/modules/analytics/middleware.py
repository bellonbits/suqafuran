"""Analytics middleware utilities for trusted proxy validation and request metadata."""

from fastapi import Request
from app.modules.analytics.geoip import extract_geo_from_request, parse_user_agent


def get_request_telemetry_context(request: Request) -> dict:
    """Extract sanitized non-PII geo and device metadata from a FastAPI request."""
    geo = extract_geo_from_request(request)
    device_type, os_name, browser_name, is_bot = parse_user_agent(request.headers.get("user-agent"))
    return {
        "country": geo.country,
        "country_code": geo.country_code,
        "region": geo.region,
        "city": geo.city,
        "device_type": device_type,
        "os_name": os_name,
        "browser_name": browser_name,
        "is_bot": is_bot,
    }
