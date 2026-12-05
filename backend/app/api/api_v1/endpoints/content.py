from typing import Any, List, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session
from app.api import deps
from app.crud import crud_content
from app.models.site_content import SiteContent, SiteContentRead, SiteContentUpdate
from app.models.user import User

router = APIRouter()


@router.get("/", response_model=Dict[str, Dict[str, str]])
def read_content_overrides(
    db: Session = Depends(deps.get_db),
) -> Any:
    """
    Retrieve all site content as a dictionary for i18next overrides.
    Returns: { "en": { "key": "val" }, "so": { "key": "val" } }
    """
    contents = crud_content.get_site_content(db)
    overrides = {
        "en": {},
        "so": {}
    }
    for item in contents:
        if item.value_en:
            overrides["en"][item.key] = item.value_en
        if item.value_so:
            overrides["so"][item.key] = item.value_so
    return overrides


@router.get("/all", response_model=List[SiteContentRead])
def read_all_content(
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_admin_user),
) -> Any:
    """
    Retrieve all site content (Admin only).
    """
    return crud_content.get_site_content(db)


@router.patch("/{key}", response_model=SiteContentRead)
def update_content(
    *,
    db: Session = Depends(deps.get_db),
    key: str,
    content_in: SiteContentUpdate,
    current_user: User = Depends(deps.get_current_admin_user),
) -> Any:
    """
    Update site content by key (Admin only).
    """
    db_obj = crud_content.get_content_by_key(db, key=key)
    if not db_obj:
        raise HTTPException(status_code=404, detail="Content key not found")
    return crud_content.update_site_content(db=db, db_obj=db_obj, content_in=content_in)


@router.post("/sync", response_model=Dict[str, int])
def sync_content(
    *,
    db: Session = Depends(deps.get_db),
    content_map: Dict[str, Dict[str, str]], # { "key": { "en": "...", "so": "..." } }
    page_group: str = "general",
    current_user: User = Depends(deps.get_current_admin_user),
) -> Any:
    """
    Bulk import/sync content keys from a map (Admin only).
    """
    count = 0
    for key, values in content_map.items():
        db_obj = crud_content.get_content_by_key(db, key=key)
        if db_obj:
            # Update existing
            crud_content.update_site_content(
                db=db, 
                db_obj=db_obj, 
                content_in=SiteContentUpdate(
                    value_en=values.get("en"), 
                    value_so=values.get("so")
                )
            )
        else:
            # Create new
            crud_content.create_site_content(
                db=db,
                content_in=SiteContent(
                    key=key,
                    value_en=values.get("en", ""),
                    value_so=values.get("so"),
                    page_group=page_group
                )
            )
        count += 1
    return {"synced": count}


@router.get("/version")
def read_system_version() -> Any:
    """
    Retrieve the latest platform app versions and store URLs.
    """
    return {
        "latest_android_version": "1.6.3",
        "latest_ios_version": "1.6.3",
        "android_store_url": "https://play.google.com/store/apps/details?id=com.suqafuran.app",
        "ios_store_url": "https://apps.apple.com/app/suqafuran/id1669472390"
    }


@router.get("/email/track-open")
def track_email_open(token: str, request: Request, db: Session = Depends(deps.get_db)) -> Any:
    """
    Tracks email open rate via a transparent pixel.
    Captures IP, User Agent, and handles duplicate opens safely without double-triggering.
    """
    from app.models.email_log import EmailLog
    from datetime import datetime
    import base64
    from fastapi.responses import Response
    import json

    client_ip = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "unknown")

    log_entry = db.query(EmailLog).filter(EmailLog.tracking_token == token).first()
    if log_entry:
        # Check current status and update opened timestamp if not already opened/clicked
        meta = {}
        if log_entry.metadata_json:
            try:
                meta = json.loads(log_entry.metadata_json)
            except Exception:
                meta = {}
        
        # Track active hits and IPs in metadata list
        if "hits" not in meta:
            meta["hits"] = []
        meta["hits"].append({
            "timestamp": datetime.utcnow().isoformat(),
            "ip": client_ip,
            "user_agent": user_agent,
            "action": "open"
        })
        log_entry.metadata_json = json.dumps(meta)

        if log_entry.status not in ["opened", "clicked", "unsubscribed"]:
            log_entry.status = "opened"
            log_entry.opened_at = datetime.utcnow()
        
        db.add(log_entry)
        db.commit()

        # Mirror into unified Email Communication Intelligence (marking automated scanners/Apple MPP)
        try:
            from app.modules.analytics.communications import (
                classify_email_scope_and_category,
                detect_email_scanner,
                record_email_event,
            )
            from app.modules.analytics.geoip import extract_geo_from_request

            geo = extract_geo_from_request(request)
            scope, category = classify_email_scope_and_category(log_entry.email_type, log_entry.campaign_id)
            record_email_event(
                "opened",
                email_scope=scope,
                email_category=category,
                provider=(log_entry.provider_used or "resend").lower(),
                user_id=log_entry.user_id,
                recipient_email=log_entry.email,
                tracking_token=token,
                campaign_id=log_entry.campaign_id,
                email_subject=log_entry.subject,
                is_automated_scanner=detect_email_scanner(user_agent),
                country=geo.country,
                city=geo.city,
                db=db,
            )
        except Exception:
            pass

    # Tiny 1x1 transparent GIF
    pixel_data = base64.b64decode(b"R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
    return Response(content=pixel_data, media_type="image/gif")


@router.get("/email/track-click")
def track_email_click(
    token: str,
    r: Optional[str] = None,
    redirect_url: Optional[str] = None,
    url: Optional[str] = None,
    request: Request = None,
    db: Session = Depends(deps.get_db)
) -> Any:
    """
    Tracks email clicks (CTR) and safely redirects user to target destination.
    Accepts base64url-encoded `r` parameter (Cloudflare WAF-safe) or legacy `redirect_url`.
    """
    import base64
    from urllib.parse import urlparse
    from app.models.email_log import EmailLog
    from app.core.config import settings
    from datetime import datetime
    from fastapi.responses import RedirectResponse
    import json

    client_ip = request.client.host if request and request.client else "unknown"
    user_agent = request.headers.get("user-agent", "unknown") if request else "unknown"

    # 1. Resolve target destination safely
    target_url = None
    if r:
        try:
            padded = r + "=" * ((4 - len(r) % 4) % 4)
            target_url = base64.urlsafe_b64decode(padded.encode()).decode("utf-8")
        except Exception:
            target_url = None

    if not target_url and redirect_url:
        # Check if redirect_url itself was passed base64 encoded or plaintext
        if not (redirect_url.startswith("http://") or redirect_url.startswith("https://") or redirect_url.startswith("/")):
            try:
                padded = redirect_url + "=" * ((4 - len(redirect_url) % 4) % 4)
                decoded = base64.urlsafe_b64decode(padded.encode()).decode("utf-8")
                if decoded.startswith("http://") or decoded.startswith("https://") or decoded.startswith("/"):
                    target_url = decoded
            except Exception:
                pass
        if not target_url:
            target_url = redirect_url

    if not target_url and url:
        target_url = url

    if not target_url:
        target_url = settings.FRONTEND_URL or "https://suqafuran.com"

    # 2. Prevent Open Redirect vulnerabilities to untrusted third-party domains
    allowed_domains = {"suqafuran.com", "app.suqafuran.com", "shops.suqafuran.com", "localhost"}
    try:
        parsed = urlparse(target_url)
        if not parsed.netloc and target_url.startswith("/"):
            target_url = f"{(settings.FRONTEND_URL or 'https://suqafuran.com').rstrip('/')}{target_url}"
        elif parsed.netloc:
            host = parsed.netloc.split(":")[0].lower()
            if not any(host == d or host.endswith(f".{d}") for d in allowed_domains):
                target_url = settings.FRONTEND_URL or "https://suqafuran.com"
    except Exception:
        target_url = settings.FRONTEND_URL or "https://suqafuran.com"

    # 3. Update EmailLog CTR status
    log_entry = db.query(EmailLog).filter(EmailLog.tracking_token == token).first()
    if log_entry:
        meta = {}
        if log_entry.metadata_json:
            try:
                meta = json.loads(log_entry.metadata_json)
            except Exception:
                meta = {}

        if "hits" not in meta:
            meta["hits"] = []
        meta["hits"].append({
            "timestamp": datetime.utcnow().isoformat(),
            "ip": client_ip,
            "user_agent": user_agent,
            "action": "click",
            "redirect_url": target_url
        })
        log_entry.metadata_json = json.dumps(meta)

        if log_entry.status != "unsubscribed":
            log_entry.status = "clicked"
            if not log_entry.clicked_at:
                log_entry.clicked_at = datetime.utcnow()
            if not log_entry.opened_at:
                log_entry.opened_at = datetime.utcnow()

        db.add(log_entry)
        db.commit()

        # Mirror into unified Email Communication Intelligence (with scanner filtering)
        try:
            from app.modules.analytics.communications import (
                classify_email_scope_and_category,
                detect_email_scanner,
                record_email_event,
            )
            from app.modules.analytics.geoip import extract_geo_from_request

            geo = extract_geo_from_request(request) if request else None
            scope, category = classify_email_scope_and_category(log_entry.email_type, log_entry.campaign_id)
            record_email_event(
                "clicked",
                email_scope=scope,
                email_category=category,
                provider=(log_entry.provider_used or "resend").lower(),
                user_id=log_entry.user_id,
                recipient_email=log_entry.email,
                tracking_token=token,
                campaign_id=log_entry.campaign_id,
                email_subject=log_entry.subject,
                is_automated_scanner=detect_email_scanner(user_agent),
                link_url=target_url[:300] if target_url else None,
                country=geo.country if geo else "Unknown",
                city=geo.city if geo else "Unknown City",
                db=db,
            )
        except Exception:
            pass

    return RedirectResponse(url=target_url)


@router.get("/email/unsubscribe")
@router.post("/email/unsubscribe")
def unsubscribe_email(
    token: str,
    request: Request,
    db: Session = Depends(deps.get_db)
) -> Any:
    """
    Handles recipient-specific, tokenized unsubscribe requests.
    Supports both browser clicks (GET) and RFC 8058 one-click client headers (POST).
    Safely marks EmailLog and updates EmailPreference to prevent any future marketing sends.
    """
    from datetime import datetime
    from fastapi.responses import HTMLResponse, JSONResponse
    from sqlmodel import select
    from app.models.email_log import EmailLog
    from app.models.marketing import EmailPreference
    from app.models.notification_preferences import NotificationPreferences
    from app.models.user import User

    log_entry = db.exec(select(EmailLog).where(EmailLog.tracking_token == token)).first()
    
    email_display = "your email address"
    if log_entry:
        email_display = log_entry.email or email_display
        log_entry.status = "unsubscribed"
        db.add(log_entry)

        try:
            from app.modules.analytics.communications import (
                classify_email_scope_and_category,
                record_email_event,
            )
            from app.modules.analytics.geoip import extract_geo_from_request

            geo = extract_geo_from_request(request)
            scope, category = classify_email_scope_and_category(log_entry.email_type, log_entry.campaign_id)
            record_email_event(
                "unsubscribed",
                email_scope=scope,
                email_category=category,
                provider=(log_entry.provider_used or "resend").lower(),
                user_id=log_entry.user_id,
                recipient_email=log_entry.email,
                tracking_token=token,
                campaign_id=log_entry.campaign_id,
                email_subject=log_entry.subject,
                country=geo.country,
                city=geo.city,
                db=db,
            )
        except Exception:
            pass

        # Resolve user
        user = None
        if log_entry.user_id:
            user = db.get(User, log_entry.user_id)
        if not user and log_entry.email:
            user = db.exec(select(User).where(User.email == log_entry.email)).first()

        if user:
            # Update marketing preferences
            pref = db.exec(select(EmailPreference).where(EmailPreference.user_id == user.id)).first()
            if not pref:
                pref = EmailPreference(user_id=user.id)
            pref.promotional_emails = False
            pref.marketplace_digest = False
            pref.seller_tips = False
            pref.seasonal_campaigns = False
            pref.updated_at = datetime.utcnow()
            db.add(pref)

            # Update notification preferences
            notif = db.exec(select(NotificationPreferences).where(NotificationPreferences.user_id == user.id)).first()
            if notif:
                notif.email_offers = False
                notif.email_listings = False
                db.add(notif)

        db.commit()

    if request.method == "POST":
        return JSONResponse(
            content={"status": "unsubscribed", "message": f"Successfully unsubscribed {email_display}"},
            status_code=200
        )

    # Branded HTML confirmation page
    html_page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Unsubscribed — Suqafuran</title>
  <style>
    body {{
      margin: 0;
      padding: 40px 20px;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      background-color: #F4F6F8;
      color: #0F172A;
      display: flex;
      justify-content: center;
      align-items: center;
      min-height: 80vh;
    }}
    .card {{
      background: #FFFFFF;
      max-width: 480px;
      width: 100%;
      padding: 40px 32px;
      border-radius: 16px;
      box-shadow: 0 4px 20px rgba(0,0,0,0.06);
      border: 1px solid #E2E8F0;
      text-align: center;
    }}
    .logo {{
      max-width: 150px;
      margin-bottom: 24px;
    }}
    .icon {{
      font-size: 40px;
      margin-bottom: 16px;
    }}
    h1 {{
      font-size: 22px;
      font-weight: 800;
      margin: 0 0 12px 0;
      color: #0F172A;
    }}
    p {{
      font-size: 14px;
      line-height: 1.6;
      color: #475569;
      margin: 0 0 24px 0;
    }}
    .btn {{
      display: inline-block;
      background-color: #00BFFF;
      color: #FFFFFF;
      text-decoration: none;
      font-weight: 700;
      font-size: 14px;
      padding: 12px 24px;
      border-radius: 8px;
    }}
    .btn:hover {{
      background-color: #0095D4;
    }}
    .footer-text {{
      margin-top: 24px;
      font-size: 12px;
      color: #94A3B8;
    }}
  </style>
</head>
<body>
  <div class="card">
    <img src="https://suqafuran.com/icon1.png" alt="Suqafuran" class="logo" />
    <div class="icon" style="color: #10B981; font-size: 28px; line-height: 1;">&#10003;</div>
    <h1>You've Been Unsubscribed</h1>
    <p>
      <strong>{email_display}</strong> will no longer receive marketing, promotional, or weekly digest emails from Suqafuran.
    </p>
    <p style="font-size: 13px; color: #64748B;">
      Important transactional emails (like security alerts, login verification, and direct buyer messages) will still be delivered when you use the marketplace.
    </p>
    <a href="https://suqafuran.com" class="btn">Return to Suqafuran</a>
    <div class="footer-text">
      Made a mistake? You can re-enable marketing updates anytime in your <a href="https://suqafuran.com/settings/notifications" style="color: #0095D4;">account settings</a>.
    </div>
  </div>
</body>
</html>"""
    return HTMLResponse(content=html_page, status_code=200)

