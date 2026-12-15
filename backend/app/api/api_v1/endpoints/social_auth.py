from typing import Any
import logging
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlmodel import Session
from authlib.integrations.starlette_client import OAuth
from app.api import deps
from app.core.config import settings
from app.core import security
from app.crud import crud_user
from app.models.user import UserVerifiedLevel
from app.models.audit import AuditLog
from app.core.metrics import USER_REGISTRATIONS_TOTAL, SUCCESSFUL_LOGINS_TOTAL
from starlette.responses import RedirectResponse

logger = logging.getLogger(__name__)
router = APIRouter()

oauth = OAuth()

# Google Client
if settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET:
    oauth.register(
        name='google',
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
        client_kwargs={
            'scope': 'openid email profile'
        }
    )

# GitHub Client
if settings.GITHUB_CLIENT_ID and settings.GITHUB_CLIENT_SECRET:
    oauth.register(
        name='github',
        client_id=settings.GITHUB_CLIENT_ID,
        client_secret=settings.GITHUB_CLIENT_SECRET,
        access_token_url='https://github.com/login/oauth/access_token',
        access_token_params=None,
        authorize_url='https://github.com/login/oauth/authorize',
        authorize_params=None,
        api_base_url='https://api.github.com/',
        client_kwargs={'scope': 'user:email'},
    )

@router.get("/login/{provider}")
async def login_social(provider: str, request: Request):
    if provider not in ['google', 'github']:
        raise HTTPException(status_code=400, detail="Invalid provider")
    
    client = oauth.create_client(provider)
    if not client:
         raise HTTPException(status_code=400, detail=f"OAuth client for {provider} not configured")

    if request.query_params.get("app") == "1" or request.query_params.get("platform") in ("android", "ios", "mobile", "capacitor"):
        request.session["oauth_app_redirect"] = "com.suqafuran.app"
    else:
        request.session.pop("oauth_app_redirect", None)

    if settings.BACKEND_URL and (settings.ENVIRONMENT == "production" or settings.BACKEND_URL.startswith("https://")):
        redirect_uri = f"{settings.BACKEND_URL.rstrip('/')}{settings.API_V1_STR}/auth/callback/{provider}"
    else:
        redirect_uri = str(request.url_for('auth_callback_provider', provider=provider))
    return await client.authorize_redirect(request, redirect_uri)

@router.get("/callback", name="auth_callback")
async def auth_callback(
    request: Request,
    response: Response,
    db: Session = Depends(deps.get_db)
) -> Any:
    # Starlette integration doesn't automatically know which client it was
    # Authlib stores state in session, so it should be fine to try both or just check session
    # However, usually we can pass provider in callback URL or rely on state
    
    # Simple way: Authlib's authorize_redirect stores state. 
    # Let's try to detect from state or just try both.
    
    # Better: Use a state-based detection if available, or just use the same callback for all
    # and Authlib handles the state validation.
    
    # We'll try to find which provider it was.
    provider = None
    if 'google' in request.query_params.get('state', ''): # Very hacky, authlib usually handles this
        provider = 'google'
    # Actually, authlib's starlette client handles this by checking the state in session.
    
    # We will try to authorize with 'google' first, then 'github' if that fails state check
    # But usually, it's better to have /auth/callback/{provider}
    
    # Let's refactor to have provider-specific callbacks for clarity
    raise HTTPException(status_code=400, detail="Use provider specific callback")

@router.get("/callback/{provider}", name="auth_callback_provider")
async def auth_callback_provider(
    provider: str,
    request: Request,
    response: Response,
    db: Session = Depends(deps.get_db)
) -> Any:
    if provider not in ['google', 'github']:
        raise HTTPException(status_code=400, detail="Invalid provider")
        
    client = oauth.create_client(provider)
    if not client:
         raise HTTPException(status_code=400, detail=f"OAuth client for {provider} not configured")

    try:
        token = await client.authorize_access_token(request)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"OAuth error: {str(e)}")

    user_info = None
    if provider == 'google':
        user_info = token.get('userinfo')
    elif provider == 'github':
        resp = await client.get('user', token=token)
        user_data = resp.json()
        
        # GitHub might not return email in /user if it's private
        email = user_data.get('email')
        if not email:
            emails_resp = await client.get('user/emails', token=token)
            emails = emails_resp.json()
            # Find primary verified email
            primary_email = next((e['email'] for e in emails if e['primary'] and e['verified']), None)
            email = primary_email or emails[0]['email']
            
        user_info = {
            'email': email,
            'name': user_data.get('name') or user_data.get('login'),
            'picture': user_data.get('avatar_url')
        }

    if not user_info or not user_info.get('email'):
        raise HTTPException(status_code=400, detail="Failed to get user info from provider")

    email = user_info['email'].strip().lower()
    full_name = user_info.get('name', '')
    
    user = crud_user.get_user_by_email(db, email=email)
    is_new_user = False
    if not user:
        is_new_user = True
        # Create new verified social user
        user = crud_user.create_social_user(
            db, 
            email=email, 
            full_name=full_name,
            provider=provider
        )
        user.email_verified = True
        user.is_active = True
        user.verified_level = UserVerifiedLevel.tier1
        db.add(user)
        db.add(AuditLog(
            user_id=user.id, action="USER_SIGNUP", resource_type="user",
            resource_id=user.id, details=f"Social signup ({provider}): {user.email}"
        ))
        db.commit()
        db.refresh(user)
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
            logger.warning(f"Failed to record social signup conversion funnel: {e}")
        USER_REGISTRATIONS_TOTAL.labels(method=f"social_{provider}").inc()
    else:
        if getattr(user, "is_suspended", False):
            raise HTTPException(status_code=403, detail="Account is suspended")
        changed = False
        if not user.email_verified:
            user.email_verified = True
            changed = True
        if not user.is_active:
            user.is_active = True
            changed = True
        if changed:
            db.add(user)
            db.commit()
            db.refresh(user)
        SUCCESSFUL_LOGINS_TOTAL.inc()

    # Issue token
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = security.create_access_token(
        user.id, expires_delta=access_token_expires
    )
    
    app_scheme = request.session.pop("oauth_app_redirect", None)
    if app_scheme:
        redirect_url = f"{app_scheme}://auth/callback?token={access_token}&provider={provider}&is_new={'1' if is_new_user else '0'}"
    else:
        frontend_url = (settings.FRONTEND_URL or "https://suqafuran.com").rstrip("/")
        redirect_url = f"{frontend_url}/auth/callback?token={access_token}&provider={provider}&is_new={'1' if is_new_user else '0'}"
    
    response = RedirectResponse(url=redirect_url)
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        expires=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        samesite="lax",
        secure=settings.ENVIRONMENT == "production",
    )
    return response
