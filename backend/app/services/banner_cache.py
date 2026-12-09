"""Redis cache and Cloudinary offload helpers for homepage banners.

Eliminates per-request PostgreSQL pooling from /api/v1/advertising/active-banners
and ensures base64/local banner images are stored in Cloudinary instead of Postgres.
"""

import base64
import json
import logging
import os
from typing import Any, Dict, List, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 60
CACHE_KEYS = (
    "sqf:active_banners:all",
    "sqf:active_banners:hero",
    "sqf:active_banners:sponsored",
)

_redis_client = None


def _get_redis():
    global _redis_client
    if _redis_client is not None:
        return _redis_client
    try:
        import redis

        url = getattr(settings, "REDIS_URL", None) or os.getenv("REDIS_URL")
        if not url:
            return None
        _redis_client = redis.Redis.from_url(url, decode_responses=True, socket_connect_timeout=1, socket_timeout=1)
        return _redis_client
    except Exception:
        return None


def _cache_key(placement: Optional[str]) -> str:
    p = (placement or "all").strip().lower()
    if p in ("hero", "sponsored", "all"):
        return f"sqf:active_banners:{p}"
    return f"sqf:active_banners:{p[:32]}"


def get_cached_active_banners(placement: Optional[str]) -> Optional[List[Dict[str, Any]]]:
    r = _get_redis()
    if r is None:
        return None
    try:
        raw = r.get(_cache_key(placement))
        if raw:
            return json.loads(raw)
    except Exception:
        pass
    return None


def set_cached_active_banners(placement: Optional[str], items: List[Dict[str, Any]]) -> None:
    r = _get_redis()
    if r is None:
        return
    try:
        r.setex(_cache_key(placement), CACHE_TTL_SECONDS, json.dumps(items))
    except Exception:
        pass


def invalidate_active_banners_cache() -> None:
    r = _get_redis()
    if r is None:
        return
    try:
        r.delete(*CACHE_KEYS)
    except Exception:
        pass


async def ensure_cloudinary_banner_url(url: Optional[str], prefix: str = "banner") -> Optional[str]:
    """Offload base64 data-URIs or local upload paths to Cloudinary when configured."""
    if not url or not isinstance(url, str):
        return url
    trimmed = url.strip()
    if not trimmed:
        return trimmed
    if "res.cloudinary.com" in trimmed:
        return trimmed

    from app.services.storage_service import CloudinaryStorage, storage_service

    if not isinstance(storage_service, CloudinaryStorage):
        return trimmed

    try:
        if trimmed.startswith("data:image/"):
            header, b64_data = trimmed.split(",", 1)
            ext = "png"
            if "/" in header and ";" in header:
                ext = header.split("/", 1)[1].split(";", 1)[0].strip().lower() or "png"
            raw_bytes = base64.b64decode(b64_data)
            cloud_url, _ = await storage_service.upload_file(raw_bytes, f"{prefix}.{ext}", high_quality=True)
            return cloud_url

        if trimmed.startswith("/api/v1/listings/images/"):
            filename = trimmed.rsplit("/", 1)[-1]
            local_path = os.path.join(settings.UPLOAD_DIR, filename)
            if os.path.isfile(local_path):
                with open(local_path, "rb") as f:
                    raw_bytes = f.read()
                cloud_url, _ = await storage_service.upload_file(raw_bytes, filename, high_quality=True)
                return cloud_url
    except Exception as exc:
        logger.warning(f"[BannerCloudinary] Could not offload banner image to Cloudinary: {exc}")

    return trimmed
