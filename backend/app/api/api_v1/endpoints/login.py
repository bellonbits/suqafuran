from datetime import timedelta
from typing import Any
import logging
from fastapi import APIRouter, Depends, HTTPException, status, Response, Request, BackgroundTasks
from pydantic import BaseModel
from sqlmodel import Session
from app.api import deps
from app.core import security
from app.core.config import settings
from app.crud import crud_user
from app.services.kafka_producer import publish_signin_event
from app.utils.security_alerts import (
    notify_if_new_device,
    parse_user_agent_device,
    resolve_client_location,
    get_real_client_ip,
)

logger = logging.getLogger(__name__)

router = APIRouter()


class LoginRequest(BaseModel):
    email: str
    password: str
    turnstile_token: str | None = None


@router.post("/login/access-token")
async def login_access_token(
    response: Response,
    credentials: LoginRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(deps.get_db)
) -> Any:
    """
    JSON login endpoint, get an access token for future requests
    """
    from app.services.turnstile_service import verify_turnstile_token
    verify_turnstile_token(credentials.turnstile_token, request=request)

    user = crud_user.authenticate(
        db, email=credentials.email, password=credentials.password
    )
    if not user:
        raise HTTPException(status_code=400, detail="Incorrect email or password")
    elif not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    elif not user.email_verified:
        raise HTTPException(
            status_code=400,
            detail="Email not verified. Please check your inbox for the verification code."
        )

    notify_if_new_device(db, user, request, background_tasks)

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = security.create_access_token(
        user.id, expires_delta=access_token_expires
    )

    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        samesite="lax",
        secure=settings.ENVIRONMENT == "production",
    )

    dev_label = parse_user_agent_device(request.headers.get("user-agent"), request.headers.get("X-Device-Fingerprint"))
    client_ip = get_real_client_ip(request)
    loc_label = resolve_client_location(request, ip=client_ip, user=user, fingerprint_b64=request.headers.get("X-Device-Fingerprint"))

    # Publish signin event to Kafka (non-blocking)
    logger.info(f"Publishing signin event for user {user.id} ({user.email})")
    try:
        result = await publish_signin_event(
            user_id=user.id,
            email=user.email,
            auth_method="password",
            full_name=user.full_name,
            device=dev_label,
            location=loc_label,
            ip=client_ip,
        )
        logger.info(f"Signin event published: {result}")
    except Exception as e:
        logger.error(f"Failed to publish signin event: {e}", exc_info=True)

    # Link eligible prior anonymous session activity to this authenticated account
    try:
        from app.modules.analytics.identity import link_anonymous_session_to_user
        from app.modules.analytics.middleware import _derive_pseudonymous_ids
        _anon_id, _sess_id = _derive_pseudonymous_ids(request, None)
        link_anonymous_session_to_user(
            db, anonymous_id=_anon_id, session_id=_sess_id, user_id=user.id, reason="password_login"
        )
    except Exception:
        pass

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "name": user.full_name,
            "email": user.email,
        }
    }
