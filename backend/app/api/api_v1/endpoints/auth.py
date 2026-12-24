from datetime import datetime, timedelta
from typing import Any, Optional
import logging
from fastapi import APIRouter, Depends, HTTPException, status, Response, Request, BackgroundTasks
from sqlmodel import Session, select
from sqlalchemy.exc import IntegrityError
from app.api import deps
from app.core import security
from app.core.config import settings
from app.crud import crud_user
from app.models.user import User, UserVerifiedLevel
from app.models.audit import AuditLog
from app.models.marketing_code import MarketingCode
from app.services.email_service import email_service
from app.services.africastalking_service import africastalking_service
from app.services.kafka_producer import publish_signup_event, publish_signin_event
from app.services.marketing_service import marketing_service
from app.models.marketing import EmailEventType
from app.utils.security_alerts import (
    notify_if_new_device,
    link_signup_device,
    parse_user_agent_device,
    resolve_client_location,
    get_real_client_ip,
)
from pydantic import BaseModel
from app.core.metrics import USER_REGISTRATIONS_TOTAL, SUCCESSFUL_LOGINS_TOTAL

logger = logging.getLogger(__name__)

router = APIRouter()

class RequestOtpIn(BaseModel):
    email: str
    turnstile_token: Optional[str] = None

class RequestOtpOut(BaseModel):
    success: bool
    cooldown_seconds: int = 60

class VerifyOtpIn(BaseModel):
    email: str
    otp: str

class SignupIn(BaseModel):
    full_name: str
    email: str
    password: str
    phone: Optional[str] = None
    promo_code: Optional[str] = None
    turnstile_token: Optional[str] = None

class AuthOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: Any

@router.get("/providers")
def get_auth_providers() -> Any:
    """Expose which social OAuth providers are actually configured on this backend."""
    return {
        "google": bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET),
        "github": bool(settings.GITHUB_CLIENT_ID and settings.GITHUB_CLIENT_SECRET),
        "apple": False,
    }


@router.post("/request-otp", response_model=RequestOtpOut)
@deps.limiter.limit("10/minute")
def request_otp(
    request: Request,
    payload: RequestOtpIn,
    db: Session = Depends(deps.get_db)
) -> Any:
    from app.services.turnstile_service import verify_turnstile_token
    verify_turnstile_token(payload.turnstile_token, request=request)

    from app.modules.analytics.geoip import extract_geo_from_request, parse_user_agent
    from app.modules.analytics.middleware import _derive_pseudonymous_ids, _detect_platform

    email = payload.email.strip().lower()
    geo = extract_geo_from_request(request)
    _, os_name, _, _ = parse_user_agent(request.headers.get("user-agent"))
    plat = _detect_platform(request, os_name)
    _, sess_id = _derive_pseudonymous_ids(request, None)
    existing = crud_user.get_user_by_email(db, email=email)
    success = email_service.send_verification_code(
        email,
        is_resend=True,
        purpose="login" if existing else "registration",
        platform=plat,
        country=geo.country,
        region=geo.region,
        city=geo.city,
        session_id=sess_id,
        user_id=existing.id if existing else None,
    )
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to send verification code. Please try again later."
        )
    return {"success": True, "cooldown_seconds": 60}


@router.post("/signup", response_model=RequestOtpOut)
@deps.limiter.limit("10/minute")
def signup(
    request: Request,
    payload: SignupIn,
    db: Session = Depends(deps.get_db)
) -> Any:
    from app.services.turnstile_service import verify_turnstile_token
    verify_turnstile_token(payload.turnstile_token, request=request)

    from app.modules.analytics.geoip import extract_geo_from_request, parse_user_agent
    from app.modules.analytics.middleware import _derive_pseudonymous_ids, _detect_platform

    email = payload.email.strip().lower()
    full_name = payload.full_name.strip()
    if not full_name:
        raise HTTPException(status_code=400, detail="Please enter your full name.")
    if len(payload.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")

    existing = crud_user.get_user_by_email(db, email=email)
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    if payload.phone:
        existing_phone = crud_user.get_user_by_phone(db, phone=payload.phone)
        if existing_phone:
            raise HTTPException(status_code=400, detail="An account with this phone number already exists.")

    signup_data = {"full_name": full_name, "email": email, "password": payload.password, "phone": payload.phone, "promo_code": payload.promo_code}
    stored = email_service.store_pending_signup(email, signup_data)
    if not stored:
        raise HTTPException(status_code=500, detail="Failed to store signup data. Please try again.")

    geo = extract_geo_from_request(request)
    _, os_name, _, _ = parse_user_agent(request.headers.get("user-agent"))
    plat = _detect_platform(request, os_name)
    _, sess_id = _derive_pseudonymous_ids(request, None)
    success = email_service.send_verification_code(
        email,
        purpose="registration",
        platform=plat,
        country=geo.country,
        region=geo.region,
        city=geo.city,
        session_id=sess_id,
    )
    if not success:
        email_service.delete_pending_signup(email)
        raise HTTPException(status_code=500, detail="Failed to send verification email. Please check your email address or try signing up with your phone number.")

    return {"success": True, "cooldown_seconds": 60}


@router.post("/verify-otp", response_model=AuthOut)
async def verify_otp(
    response: Response,
    payload: VerifyOtpIn,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(deps.get_db)
) -> Any:
    from app.modules.analytics.communications import record_otp_event
    from app.services.turnstile_service import verify_turnstile_token
    verify_turnstile_token(payload.turnstile_token, request=request)

    from app.modules.analytics.geoip import extract_geo_from_request, parse_user_agent
    from app.modules.analytics.identity import link_anonymous_session_to_user
    from app.modules.analytics.middleware import _derive_pseudonymous_ids, _detect_platform

    email = payload.email.strip().lower()
    otp = payload.otp.strip()
    geo = extract_geo_from_request(request)
    _, os_name, _, _ = parse_user_agent(request.headers.get("user-agent"))
    plat = _detect_platform(request, os_name)
    anon_id, sess_id = _derive_pseudonymous_ids(request, None)

    record_otp_event(
        "otp_verification_attempted",
        identifier=email,
        purpose="email_verification",
        channel="email",
        provider="resend" if settings.RESEND_API_KEY else "smtp",
        delivery_status="attempted",
        session_id=sess_id,
        platform=plat,
        country=geo.country,
        region=geo.region,
        city=geo.city,
    )
    is_valid = email_service.check_verification_code(email, otp)
    if not is_valid:
        record_otp_event(
            "otp_verification_failed",
            identifier=email,
            purpose="email_verification",
            channel="email",
            provider="resend" if settings.RESEND_API_KEY else "smtp",
            delivery_status="failed",
            failure_category="invalid_or_expired_code",
            session_id=sess_id,
            platform=plat,
            country=geo.country,
            region=geo.region,
            city=geo.city,
        )
        raise HTTPException(status_code=400, detail="Invalid or expired code")

    user = crud_user.get_user_by_email(db, email=email)

    if not user:
        signup_data = email_service.get_pending_signup(email)
        if not signup_data:
            raise HTTPException(status_code=400, detail="Signup session expired. Please sign up again.")
        try:
            user = crud_user.create_user(
                db,
                email=signup_data["email"],
                password=signup_data["password"],
                full_name=signup_data["full_name"],
                phone=signup_data.get("phone"),
            )
            user.email_verified = True
            user.phone_verified = True
            # Promote to tier1 after email verification
            user.verified_level = UserVerifiedLevel.tier1

            # Apply marketing promo code if present and valid
            promo_code_val = signup_data.get("promo_code")
            if promo_code_val:
                code_upper = promo_code_val.strip().upper()
                mc = db.exec(select(MarketingCode).where(MarketingCode.code == code_upper)).first()
                if mc and mc.is_active and (mc.max_uses is None or mc.uses_count < mc.max_uses):
                    user.referral_code = code_upper
                    mc.uses_count += 1
                    db.add(mc)

            db.add(user)
            db.add(AuditLog(
                user_id=user.id, action="USER_SIGNUP", resource_type="user",
                resource_id=user.id,
                details=f"New user: {user.full_name} ({user.email})" + (f" via promo: {user.referral_code}" if user.referral_code else "")
            ))
            db.commit()
            db.refresh(user)
            link_signup_device(db, user, request)

            # Send signup email via marketing automation
            try:
                await marketing_service.send_event_email(
                    session=db,
                    user_id=user.id,
                    event_type=EmailEventType.SIGNUP,
                    context={
                        "first_name": user.full_name.split()[0] if user.full_name else "User",
                        "complete_profile_link": f"{settings.FRONTEND_URL}/settings/profile",
                        "create_shop_link": f"{settings.FRONTEND_URL}/shops/create",
                        "post_listing_link": f"{settings.FRONTEND_URL}/dashboard/listings",
                        "download_app_link": "https://suqafuran.com/app"
                    }
                )
            except Exception as e:
                logger.warning(f"Failed to send signup marketing email: {e}")

            # Send welcome email
            email_service.send_welcome_email(user.email, user.full_name, user.id)

            # Publish signup event to Kafka (non-blocking)
            try:
                await publish_signup_event(
                    user_id=user.id,
                    email=user.email,
                    phone=user.phone,
                    promo_code=user.referral_code,
                )
            except Exception as e:
                logger.warning(f"Failed to publish signup event: {e}")

            # Track business metric & conversion funnel
            try:
                from app.models.analytics import ConversionFunnel
                db.add(ConversionFunnel(
                    user_id=user.id,
                    signup_at=datetime.utcnow(),
                    current_stage="signup",
                ))
                db.commit()
            except Exception as e:
                db.rollback()
                logger.warning(f"Failed to record signup conversion funnel: {e}")

            USER_REGISTRATIONS_TOTAL.labels(method="email_otp").inc()
        except IntegrityError as e:
            db.rollback()
            email_service.delete_pending_signup(email)
            if "ix_user_phone" in str(e.orig):
                raise HTTPException(status_code=400, detail="An account with this phone number already exists.")
            raise HTTPException(status_code=400, detail="Account creation failed. Please try again.")
        email_service.delete_pending_signup(email)
    else:
        user.email_verified = True
        user.phone_verified = True
        user.verified_level = UserVerifiedLevel.tier1
        db.add(user)
        db.add(AuditLog(
            user_id=user.id, action="USER_LOGIN", resource_type="user",
            resource_id=user.id, details=f"User {user.full_name} logged in via email OTP"
        ))
        db.commit()
        db.refresh(user)

        notify_if_new_device(db, user, request, background_tasks)

        dev_label = parse_user_agent_device(request.headers.get("user-agent"), request.headers.get("X-Device-Fingerprint"))
        client_ip = get_real_client_ip(request)
        loc_label = resolve_client_location(request, ip=client_ip, user=user, fingerprint_b64=request.headers.get("X-Device-Fingerprint"))

        # Publish signin event to Kafka (non-blocking)
        logger.info(f"Publishing signin event for user {user.id} ({user.email})")
        try:
            result = await publish_signin_event(
                user_id=user.id,
                email=user.email,
                auth_method="email_otp",
                full_name=user.full_name,
                device=dev_label,
                location=loc_label,
                ip=client_ip,
            )
            logger.info(f"Signin event published: {result}")
        except Exception as e:
            logger.error(f"Failed to publish signin event: {e}", exc_info=True)

        # Track business metric
        SUCCESSFUL_LOGINS_TOTAL.inc()

    # Record verified OTP telemetry & link prior anonymous session to authenticated user
    record_otp_event(
        "otp_verification_succeeded",
        identifier=email,
        purpose="registration",
        channel="email",
        provider="resend" if settings.RESEND_API_KEY else "smtp",
        delivery_status="verified",
        user_id=user.id,
        session_id=sess_id,
        platform=plat,
        country=geo.country,
        region=geo.region,
        city=geo.city,
    )
    link_anonymous_session_to_user(
        db, anonymous_id=anon_id, session_id=sess_id, user_id=user.id, reason="email_otp_verified"
    )

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = security.create_access_token(user.id, expires_delta=access_token_expires)

    response.set_cookie(
        key="access_token", value=access_token, httponly=True,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        samesite="lax", secure=settings.ENVIRONMENT == "production",
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {"id": user.id, "name": user.full_name, "email": user.email}
    }


# ─── Phone OTP (Africa's Talking SMS) ───────────────────────────────────────

class RequestPhoneOtpIn(BaseModel):
    phone: str
    turnstile_token: Optional[str] = None

class SignupPhoneIn(BaseModel):
    full_name: str
    phone: str
    promo_code: str | None = None
    turnstile_token: Optional[str] = None

class VerifyPhoneOtpIn(BaseModel):
    phone: str
    otp: str


@router.post("/signup-phone", response_model=RequestOtpOut)
@deps.limiter.limit("10/minute")
def signup_phone(
    request: Request,
    payload: SignupPhoneIn,
    db: Session = Depends(deps.get_db),
) -> Any:
    from app.services.turnstile_service import verify_turnstile_token
    verify_turnstile_token(payload.turnstile_token, request=request)
    try:
        phone = africastalking_service.normalize_phone(payload.phone)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid phone number format. Please enter a valid mobile number (e.g. 0712345678).")

    existing = db.exec(select(User).where(User.phone == phone)).first()
    if existing:
        raise HTTPException(status_code=400, detail="An account with this phone number already exists.")

    signup_data = {"full_name": payload.full_name.strip(), "phone": phone, "promo_code": payload.promo_code}
    stored = africastalking_service.store_pending_signup(phone, signup_data)
    if not stored:
        raise HTTPException(status_code=500, detail="Failed to store signup session. Please try again.")
    from app.services.turnstile_service import verify_turnstile_token
    verify_turnstile_token(payload.turnstile_token, request=request)

    from app.modules.analytics.geoip import extract_geo_from_request, parse_user_agent
    from app.modules.analytics.middleware import _derive_pseudonymous_ids, _detect_platform
    geo = extract_geo_from_request(request)
    _, os_name, _, _ = parse_user_agent(request.headers.get("user-agent"))
    _, sess_id = _derive_pseudonymous_ids(request, None)
    success = africastalking_service.send_verification_code(
        phone,
        purpose="registration",
        platform=_detect_platform(request, os_name),
        country=geo.country,
        region=geo.region,
        city=geo.city,
        session_id=sess_id,
    )
    if not success:
        raise HTTPException(status_code=500, detail="Failed to send SMS verification code. Please check your phone number or sign up with email.")
    return {"success": True, "cooldown_seconds": 60}


@router.post("/request-phone-otp", response_model=RequestOtpOut)
@deps.limiter.limit("10/minute")
def request_phone_otp(
    request: Request,
    payload: RequestPhoneOtpIn,
    db: Session = Depends(deps.get_db),
) -> Any:
    from app.services.turnstile_service import verify_turnstile_token
    verify_turnstile_token(payload.turnstile_token, request=request)
    try:
        phone = africastalking_service.normalize_phone(payload.phone)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid phone number format.")

    from app.services.turnstile_service import verify_turnstile_token
    verify_turnstile_token(payload.turnstile_token, request=request)

    from app.modules.analytics.geoip import extract_geo_from_request, parse_user_agent
    from app.modules.analytics.middleware import _derive_pseudonymous_ids, _detect_platform
    geo = extract_geo_from_request(request)
    _, os_name, _, _ = parse_user_agent(request.headers.get("user-agent"))
    _, sess_id = _derive_pseudonymous_ids(request, None)
    existing = db.exec(select(User).where(User.phone == phone)).first()
    success = africastalking_service.send_verification_code(
        phone,
        is_resend=True,
        purpose="login" if existing else "phone_verification",
        platform=_detect_platform(request, os_name),
        country=geo.country,
        region=geo.region,
        city=geo.city,
        session_id=sess_id,
        user_id=existing.id if existing else None,
    )
    if not success:
        raise HTTPException(status_code=500, detail="Failed to send SMS. Please try again.")
    return {"success": True, "cooldown_seconds": 60}


@router.post("/verify-phone-otp", response_model=AuthOut)
async def verify_phone_otp(
    response: Response,
    payload: VerifyPhoneOtpIn,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(deps.get_db),
) -> Any:
    from app.modules.analytics.communications import record_otp_event
    from app.services.turnstile_service import verify_turnstile_token
    verify_turnstile_token(payload.turnstile_token, request=request)

    from app.modules.analytics.geoip import extract_geo_from_request, parse_user_agent
    from app.modules.analytics.identity import link_anonymous_session_to_user
    from app.modules.analytics.middleware import _derive_pseudonymous_ids, _detect_platform

    try:
        phone = africastalking_service.normalize_phone(payload.phone)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid phone number format.")

    geo = extract_geo_from_request(request)
    _, os_name, _, _ = parse_user_agent(request.headers.get("user-agent"))
    plat = _detect_platform(request, os_name)
    anon_id, sess_id = _derive_pseudonymous_ids(request, None)
    record_otp_event(
        "otp_verification_attempted",
        identifier=phone,
        purpose="phone_verification",
        channel="sms",
        provider="africastalking",
        delivery_status="attempted",
        session_id=sess_id,
        platform=plat,
        country=geo.country,
        region=geo.region,
        city=geo.city,
    )
    is_valid = africastalking_service.check_verification_code(phone, payload.otp.strip())
    if not is_valid:
        record_otp_event(
            "otp_verification_failed",
            identifier=phone,
            purpose="phone_verification",
            channel="sms",
            provider="africastalking",
            delivery_status="failed",
            failure_category="invalid_or_expired_code",
            session_id=sess_id,
            platform=plat,
            country=geo.country,
            region=geo.region,
            city=geo.city,
        )
        raise HTTPException(status_code=400, detail="Invalid or expired code.")

    user = db.exec(select(User).where(User.phone == phone)).first()

    if not user:
        # Check for a pending phone signup
        signup_data = africastalking_service.get_pending_signup(phone)
        if not signup_data:
            raise HTTPException(
                status_code=404,
                detail="No account found with this number. Please sign up first."
            )
        try:
            import secrets as _secrets
            phone_digits = phone.lstrip("+")
            placeholder_email = f"sms_{phone_digits}@suqafuran.local"
            user = crud_user.create_user(
                db,
                email=placeholder_email,
                password=_secrets.token_hex(24),
                full_name=signup_data["full_name"],
                phone=phone,
            )
            user.phone_verified = True
            # Promote to tier1 after phone verification
            user.verified_level = UserVerifiedLevel.tier1

            promo_code_val = signup_data.get("promo_code")
            if promo_code_val:
                code_upper = promo_code_val.strip().upper()
                mc = db.exec(select(MarketingCode).where(MarketingCode.code == code_upper)).first()
                if mc and mc.is_active and (mc.max_uses is None or mc.uses_count < mc.max_uses):
                    user.referral_code = code_upper
                    mc.uses_count += 1
                    db.add(mc)

            db.add(user)
            db.add(AuditLog(
                user_id=user.id, action="USER_SIGNUP", resource_type="user",
                resource_id=user.id, details=f"Phone signup: {phone}"
            ))
            db.commit()
            db.refresh(user)
            link_signup_device(db, user, request)
            africastalking_service.delete_pending_signup(phone)

            # Publish signup event to Kafka (non-blocking)
            try:
                await publish_signup_event(
                    user_id=user.id,
                    email=user.email,
                    phone=user.phone,
                    promo_code=user.referral_code,
                )
            except Exception as e:
                logger.warning(f"Failed to publish signup event: {e}")

            try:
                from app.models.analytics import ConversionFunnel
                db.add(ConversionFunnel(
                    user_id=user.id,
                    signup_at=datetime.utcnow(),
                    current_stage="signup",
                ))
                db.commit()
            except Exception as e:
                db.rollback()
                logger.warning(f"Failed to record phone signup conversion funnel: {e}")

            USER_REGISTRATIONS_TOTAL.labels(method="phone_otp").inc()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=400, detail="Account creation failed. Please try again.")
    else:
        user.phone_verified = True
        db.add(user)
        db.add(AuditLog(
            user_id=user.id, action="USER_LOGIN", resource_type="user",
            resource_id=user.id, details=f"Phone OTP login: {phone}"
        ))
        db.commit()
        db.refresh(user)

        notify_if_new_device(db, user, request, background_tasks)

        dev_label = parse_user_agent_device(request.headers.get("user-agent"), request.headers.get("X-Device-Fingerprint"))
        client_ip = get_real_client_ip(request)
        loc_label = resolve_client_location(request, ip=client_ip, user=user, fingerprint_b64=request.headers.get("X-Device-Fingerprint"))

        # Publish signin event to Kafka (non-blocking)
        try:
            await publish_signin_event(
                user_id=user.id,
                email=user.email,
                auth_method="phone_otp",
                full_name=user.full_name,
                device=dev_label,
                location=loc_label,
                ip=client_ip,
            )
        except Exception as e:
            logger.warning(f"Failed to publish signin event: {e}")

        SUCCESSFUL_LOGINS_TOTAL.inc()

    record_otp_event(
        "otp_verification_succeeded",
        identifier=phone,
        purpose="phone_verification",
        channel="sms",
        provider="africastalking",
        delivery_status="verified",
        user_id=user.id,
        session_id=sess_id,
        platform=plat,
        country=geo.country,
        region=geo.region,
        city=geo.city,
    )
    link_anonymous_session_to_user(
        db, anonymous_id=anon_id, session_id=sess_id, user_id=user.id, reason="phone_otp_verified"
    )

    access_token = security.create_access_token(
        user.id, expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    response.set_cookie(
        key="access_token", value=access_token, httponly=True,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        expires=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        samesite="lax", secure=settings.ENVIRONMENT == "production",
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {"id": user.id, "name": user.full_name, "email": user.email, "verified_level": user.verified_level}
    }
