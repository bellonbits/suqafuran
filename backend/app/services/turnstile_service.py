"""Cloudflare Turnstile server-side token verification."""

import json
import logging
import urllib.parse
import urllib.request
from typing import Optional

from fastapi import HTTPException, Request

from app.core.config import settings
from app.utils.security_alerts import get_real_client_ip

logger = logging.getLogger(__name__)

TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def _is_native_app_request(request: Optional[Request]) -> bool:
    if request is None:
        return False
    origin = (request.headers.get("origin") or "").lower()
    if origin.startswith("capacitor://") or origin.startswith("ionic://"):
        return True
    if origin == "https://localhost" or origin == "http://localhost":
        ua = (request.headers.get("user-agent") or "").lower()
        if "wv" in ua or "suqafuran" in ua or "iphone" in ua or "ipad" in ua:
            return True
    return False


def verify_turnstile_token(
    token: Optional[str],
    request: Optional[Request] = None,
) -> None:
    """
    Verify a Cloudflare Turnstile response token when TURNSTILE_SECRET_KEY is configured.
    No-ops when TURNSTILE_SECRET_KEY is unset so environments without keys continue working.
    """
    secret = (settings.TURNSTILE_SECRET_KEY or "").strip()
    if not secret:
        return

    if not token and _is_native_app_request(request):
        return

    if not token or not token.strip():
        raise HTTPException(
            status_code=400,
            detail="Please complete the security check and try again.",
        )

    payload: dict = {"secret": secret, "response": token.strip()}
    if request is not None:
        remote_ip = get_real_client_ip(request)
        if remote_ip:
            payload["remoteip"] = remote_ip

    try:
        data = urllib.parse.urlencode(payload).encode("utf-8")
        req = urllib.request.Request(
            TURNSTILE_VERIFY_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        logger.warning("Turnstile verification request failed: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Security verification service unavailable. Please try again.",
        )

    if not body.get("success"):
        logger.info("Turnstile rejected token: %s", body.get("error-codes"))
        raise HTTPException(
            status_code=400,
            detail="Security verification failed. Please refresh and try again.",
        )
