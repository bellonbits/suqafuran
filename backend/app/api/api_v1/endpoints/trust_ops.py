from typing import Any, Dict, List, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.api import deps
from app.models.user import User
from app.models.fraud import FraudEvent, RiskHistory
from app.models.trust import Report
from app.models.listing import Listing
from app.models.device import Device, UserDeviceLink

router = APIRouter()

class CreateReportRequest(BaseModel):
    reported_user_id: Optional[int] = None
    listing_id: Optional[int] = None
    reason: str
    description: Optional[str] = None
    risk_score: Optional[int] = 0

@router.get("/fraud-events", response_model=List[Dict[str, Any]])
def read_fraud_events(
    db: Session = Depends(deps.get_db),
    skip: int = 0,
    limit: int = 100,
    current_user: User = Depends(deps.get_current_active_admin),
) -> Any:
    """
    Retrieve all automated fraud detection events, enriched with original account,
    linked accounts, and exact offense details across device, message, listing, and user targets.
    """
    events = db.query(FraudEvent).order_by(FraudEvent.created_at.desc()).offset(skip).limit(limit).all()

    device_ids = list({
        int(e.target_id)
        for e in events
        if e.target_type == "device" and str(e.target_id).isdigit()
    })
    numeric_user_ids = {
        int(e.target_id)
        for e in events
        if e.target_type in ("user", "message") and str(e.target_id).isdigit()
    }
    listing_or_owner_ids = list({
        int(e.target_id)
        for e in events
        if e.target_type == "listing" and str(e.target_id).isdigit()
    })

    listings_by_id: Dict[int, Listing] = {}
    if listing_or_owner_ids:
        for lst in db.query(Listing).filter(Listing.id.in_(listing_or_owner_ids)).all():
            listings_by_id[lst.id] = lst
            if getattr(lst, "owner_id", None):
                numeric_user_ids.add(lst.owner_id)

    for e in events:
        if e.target_type == "listing":
            edata = e.event_data if isinstance(e.event_data, dict) else {}
            if isinstance(edata.get("seller_id"), int):
                numeric_user_ids.add(edata["seller_id"])
            elif str(e.target_id).isdigit() and int(e.target_id) not in listings_by_id:
                # moderation_service.analyze_listing stores owner.id as target_id
                numeric_user_ids.add(int(e.target_id))

    devices_by_id: Dict[int, Device] = {}
    device_accounts: Dict[int, List[Dict[str, Any]]] = {}
    if device_ids:
        for dev in db.query(Device).filter(Device.id.in_(device_ids)).all():
            devices_by_id[dev.id] = dev
        links = (
            db.query(UserDeviceLink, User)
            .join(User, User.id == UserDeviceLink.user_id)
            .filter(UserDeviceLink.device_id.in_(device_ids))
            .order_by(UserDeviceLink.created_at.asc(), UserDeviceLink.id.asc())
            .all()
        )
        for link, usr in links:
            display_name = (usr.full_name or "").strip() or usr.email
            entries = device_accounts.setdefault(link.device_id, [])
            entries.append({
                "id": usr.id,
                "full_name": display_name,
                "email": usr.email,
                "is_original": len(entries) == 0,
                "linked_at": link.created_at.isoformat() if link.created_at else None,
            })

    users_by_id: Dict[int, User] = {}
    if numeric_user_ids:
        for usr in db.query(User).filter(User.id.in_(list(numeric_user_ids))).all():
            users_by_id[usr.id] = usr

    results: List[Dict[str, Any]] = []
    for e in events:
        ttype = e.target_type.value if hasattr(e.target_type, "value") else e.target_type
        edata = e.event_data if isinstance(e.event_data, dict) else {}
        item: Dict[str, Any] = {
            "id": e.id,
            "target_type": ttype,
            "target_id": e.target_id,
            "rule_name": e.rule_name,
            "risk_score": e.risk_score,
            "confidence": e.confidence,
            "event_data": edata,
            "status": e.status,
            "created_at": e.created_at,
            "original_user_id": None,
            "original_user_name": None,
            "original_user_email": None,
            "linked_accounts": [],
            "target_user_name": None,
            "target_user_email": None,
            "listing_title": None,
            "device_fingerprint": None,
            "offense_details": None,
        }

        if ttype == "device" and str(e.target_id).isdigit():
            dev_id = int(e.target_id)
            dev = devices_by_id.get(dev_id)
            if dev and dev.fingerprint_hash:
                item["device_fingerprint"] = dev.fingerprint_hash[:12]
            accounts = device_accounts.get(dev_id, [])
            triggered_ids = set(edata.get("user_ids") or [])
            enriched_accounts = [
                {**acc, "triggered_event": acc["id"] in triggered_ids}
                for acc in accounts
            ]
            if enriched_accounts:
                orig = enriched_accounts[0]
                item["original_user_id"] = orig["id"]
                item["original_user_name"] = orig["full_name"]
                item["original_user_email"] = orig["email"]
                item["linked_accounts"] = enriched_accounts
                triggered_names = [a["full_name"] for a in enriched_accounts if a.get("triggered_event")]
                if triggered_names:
                    item["offense_details"] = (
                        f"Shared device #{dev_id} with {len(enriched_accounts)} accounts; "
                        f"triggered when {', '.join(triggered_names)} linked."
                    )
                else:
                    item["offense_details"] = (
                        f"Shared device #{dev_id} across {len(enriched_accounts)} accounts."
                    )

        elif ttype == "message":
            usr = users_by_id.get(int(e.target_id)) if str(e.target_id).isdigit() else None
            if usr:
                item["target_user_name"] = (usr.full_name or "").strip() or usr.email
                item["target_user_email"] = usr.email
            snippet = edata.get("content_snippet")
            if snippet:
                item["offense_details"] = f'Message content: "{snippet}"'

        elif ttype == "listing":
            lst = listings_by_id.get(int(e.target_id)) if str(e.target_id).isdigit() else None
            seller_id = edata.get("seller_id")
            if not seller_id and lst:
                seller_id = getattr(lst, "owner_id", None)
            if not seller_id and str(e.target_id).isdigit():
                seller_id = int(e.target_id)
            usr = users_by_id.get(seller_id) if isinstance(seller_id, int) else None
            if usr:
                item["target_user_name"] = (usr.full_name or "").strip() or usr.email
                item["target_user_email"] = usr.email
            item["listing_title"] = edata.get("title") or (getattr(lst, "title_en", None) or getattr(lst, "title_so", None) if lst else None)
            flags = edata.get("flags") or []
            if flags:
                item["offense_details"] = f"Triggered signals: {', '.join(str(f) for f in flags)}"

        elif ttype == "user" and str(e.target_id).isdigit():
            usr = users_by_id.get(int(e.target_id))
            if usr:
                item["target_user_name"] = (usr.full_name or "").strip() or usr.email
                item["target_user_email"] = usr.email

        results.append(item)

    return results

@router.post("/reports")
def create_report(
    report_in: CreateReportRequest,
    request: Request,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    Submit a fraud or safety report against a shop owner, user, or product listing.
    """
    client_ip = request.client.host if request.client else None
    
    reported_user_id = report_in.reported_user_id
    if not reported_user_id and report_in.listing_id:
        listing = db.query(Listing).filter(Listing.id == report_in.listing_id).first()
        if listing:
            reported_user_id = getattr(listing, 'owner_id', None) or getattr(listing, 'user_id', None)
    
    report = Report(
        reporter_id=current_user.id,
        reported_user_id=reported_user_id,
        listing_id=report_in.listing_id,
        reason=report_in.reason,
        description=report_in.description,
        risk_score=report_in.risk_score or 0,
        reporter_ip=client_ip,
        status="pending",
        created_at=datetime.utcnow()
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return {"status": "success", "report_id": report.id, "message": "Report submitted successfully"}

@router.get("/reports")
def read_reports(
    db: Session = Depends(deps.get_db),
    status: Optional[str] = None,
    limit: int = 200,
    current_user: User = Depends(deps.get_current_active_admin),
) -> Any:
    """
    Retrieve community reports for moderation with rich user and listing details.
    """
    query = db.query(Report)
    if status and status.lower() not in ("all", ""):
        query = query.filter(Report.status == status)
    reports = query.order_by(Report.created_at.desc()).limit(limit).all()
    
    result = []
    for r in reports:
        reported_user = db.query(User).filter(User.id == r.reported_user_id).first() if r.reported_user_id else None
        reporter = db.query(User).filter(User.id == r.reporter_id).first() if r.reporter_id else None
        listing = db.query(Listing).filter(Listing.id == r.listing_id).first() if r.listing_id else None
        
        result.append({
            "id": r.id,
            "listing_id": r.listing_id,
            "listing_title": listing.title if listing else None,
            "reported_user_id": r.reported_user_id,
            "reported_user_name": reported_user.full_name or reported_user.username if reported_user else (f"User #{r.reported_user_id}" if r.reported_user_id else "Unknown"),
            "reported_user_email": reported_user.email if reported_user else None,
            "reported_user_phone": reported_user.phone_number if reported_user else None,
            "reported_user_is_suspended": getattr(reported_user, "is_suspended", False) if reported_user else False,
            "reporter_id": r.reporter_id,
            "reporter_name": reporter.full_name or reporter.username if reporter else (f"User #{r.reporter_id}" if r.reporter_id else "Anonymous"),
            "reporter_email": reporter.email if reporter else None,
            "reason": r.reason,
            "description": r.description,
            "status": r.status,
            "admin_note": r.admin_note,
            "admin_action": r.admin_action,
            "risk_score": r.risk_score or 0,
            "reporter_ip": r.reporter_ip,
            "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        })
    return result

@router.get("/user-risk/{user_id}")
def get_user_risk_profile(
    user_id: int,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_admin),
) -> Any:
    """
    Get a comprehensive risk profile for a user, including linked devices and history.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
        
    devices = db.query(Device).join(UserDeviceLink).filter(UserDeviceLink.user_id == user_id).all()
    history = db.query(RiskHistory).filter(RiskHistory.user_id == user_id).order_by(RiskHistory.created_at.desc()).all()
    
    # Find other users on these same devices
    device_ids = [d.id for d in devices]
    linked_users = db.query(User).join(UserDeviceLink).filter(
        UserDeviceLink.device_id.in_(device_ids),
        UserDeviceLink.user_id != user_id
    ).all()

    return {
        "user_trust_score": user.trust_score,
        "trust_level": user.trust_level,
        "is_flagged": user.is_flagged,
        "devices": devices,
        "linked_users": linked_users,
        "risk_history": history
    }

@router.post("/moderate-report/{report_id}")
def moderate_report(
    report_id: int,
    action: str, # dismiss, warn, ban, remove_listing
    note: str,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_admin),
) -> Any:
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    
    report.status = action
    report.admin_note = note
    report.admin_action = action
    report.resolved_at = datetime.utcnow()
    
    if action == "ban":
        user = db.query(User).filter(User.id == report.reported_user_id).first()
        if user:
            user.is_suspended = True
            user.is_flagged = True
            db.add(user)
    elif action == "warn":
        user = db.query(User).filter(User.id == report.reported_user_id).first()
        if user:
            user.is_flagged = True
            db.add(user)
    elif action == "remove_listing":
        if report.listing_id:
            listing = db.query(Listing).filter(Listing.id == report.listing_id).first()
            if listing:
                listing.is_active = False
                db.add(listing)
    elif action == "dismiss":
        report.status = "dismissed"
            
    db.add(report)
    db.commit()
    return {"status": "success", "action": action, "report_id": report_id}

@router.post("/fraud-events/{event_id}/action")
def action_fraud_event(
    event_id: int,
    action: str = Query(..., regex="^(dismiss|investigate|actioned|suspend_target)$"),
    note: Optional[str] = None,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_admin),
) -> Any:
    """
    Action or dismiss an automated fraud detection event.
    """
    event = db.query(FraudEvent).filter(FraudEvent.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="Fraud event not found")
    
    if action == "dismiss":
        event.status = "dismissed"
    elif action == "investigate":
        event.status = "investigated"
    elif action == "actioned":
        event.status = "actioned"
    elif action == "suspend_target":
        event.status = "actioned"
        if event.target_type == "user" and str(event.target_id).isdigit():
            user = db.query(User).filter(User.id == int(event.target_id)).first()
            if user:
                user.is_suspended = True
                user.is_flagged = True
                db.add(user)
        elif event.target_type == "listing" and str(event.target_id).isdigit():
            listing = db.query(Listing).filter(Listing.id == int(event.target_id)).first()
            if listing:
                listing.is_active = False
                db.add(listing)
                
    db.add(event)
    db.commit()
    return {"status": "success", "event_id": event_id, "new_status": event.status}
