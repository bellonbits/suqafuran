"""Unified Marketplace Intelligence API endpoints for Suqafuran Admin Portal.

Covers:
- Marketplace Overview
- Buyer Analytics
- Seller Analytics
- Platform Analytics
- OpenStreetMap Geographic Intelligence
- AI Analytics Assistant (grounded 3-part answers)
- Team Access Management & Granular Permissions
"""

import json
import logging
from typing import Any, Dict, List, Optional
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr
from sqlmodel import Session, select

from app.api import deps
from app.models.user import User
from app.models.analytics_access import AnalyticsTeamMember, AnalyticsAccessAudit
from app.services.marketplace_intelligence_service import MarketplaceIntelligenceService
from app.services.analytics_assistant_service import AnalyticsAssistantService

logger = logging.getLogger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Request/Response Schemas
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    question: str
    context: Optional[Dict[str, Any]] = None


class InviteTeamMemberRequest(BaseModel):
    email: EmailStr
    access_level: str = "viewer"  # "admin" | "viewer"
    permissions: List[str] = ["overview", "buyers", "sellers", "platform", "ga4", "assistant"]
    notes: Optional[str] = None


class UpdateTeamMemberRequest(BaseModel):
    access_level: Optional[str] = None
    permissions: Optional[List[str]] = None
    status: Optional[str] = None  # "active" | "pending" | "revoked"
    notes: Optional[str] = None


# ---------------------------------------------------------------------------
# Permission Guard Helper
# ---------------------------------------------------------------------------

def verify_dashboard_access(required_permission: str, current_user: User, db: Session):
    """Allow full access to superadmins; otherwise check AnalyticsTeamMember."""
    if getattr(current_user, "is_admin", False):
        return True

    member = db.exec(
        select(AnalyticsTeamMember).where(
            AnalyticsTeamMember.email == current_user.email,
            AnalyticsTeamMember.status == "active"
        )
    ).first()

    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to Suqafuran Marketplace Intelligence."
        )

    try:
        perms = json.loads(member.permissions)
    except Exception:
        perms = []

    if member.access_level != "admin" and required_permission not in perms:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You lack '{required_permission}' permission for this analytics dashboard."
        )

    # Record last access timestamp
    member.last_access_at = datetime.utcnow()
    db.add(member)
    db.commit()
    return True


# ---------------------------------------------------------------------------
# Business Analytics Endpoints
# ---------------------------------------------------------------------------

@router.get("/overview", response_model=Dict[str, Any])
def get_marketplace_overview(
    period: str = Query("30d", description="today, yesterday, 7d, 30d, 90d, this_month, prev_month, this_year"),
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
):
    """Retrieve unified marketplace overview KPIs, funnel, and trends."""
    verify_dashboard_access("overview", current_user, db)
    svc = MarketplaceIntelligenceService(db)
    return svc.get_overview_metrics(period=period)


@router.get("/buyers", response_model=Dict[str, Any])
def get_buyer_analytics(
    period: str = Query("30d"),
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
):
    """Retrieve buyer discovery, search queries, unmet demand, and devices."""
    verify_dashboard_access("buyers", current_user, db)
    svc = MarketplaceIntelligenceService(db)
    return svc.get_buyer_analytics(period=period)


@router.get("/sellers", response_model=Dict[str, Any])
def get_seller_analytics(
    period: str = Query("30d"),
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
):
    """Retrieve seller rankings, response times, shop tiers, and promotions."""
    verify_dashboard_access("sellers", current_user, db)
    svc = MarketplaceIntelligenceService(db)
    return svc.get_seller_analytics(period=period)


@router.get("/platform", response_model=Dict[str, Any])
def get_platform_analytics(
    period: str = Query("30d"),
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
):
    """Retrieve platform health, catalog lifecycle, and discovery channel stats."""
    verify_dashboard_access("platform", current_user, db)
    svc = MarketplaceIntelligenceService(db)
    return svc.get_platform_analytics(period=period)


@router.get("/geography", response_model=Dict[str, Any])
def get_geographic_analytics(
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
):
    """Retrieve OpenStreetMap geographic intelligence for East African hubs."""
    verify_dashboard_access("overview", current_user, db)
    svc = MarketplaceIntelligenceService(db)
    return svc.get_geographic_analytics()


# ---------------------------------------------------------------------------
# AI Analytics Assistant Endpoints
# ---------------------------------------------------------------------------

@router.post("/assistant/chat", response_model=Dict[str, Any])
def chat_with_assistant(
    request: ChatRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
):
    """Ask conversational questions to the AI assistant (What is happening? Why does it matter? What next?)."""
    verify_dashboard_access("assistant", current_user, db)
    assistant = AnalyticsAssistantService(db)
    return assistant.generate_chat_response(request.question, request.context)


@router.get("/assistant/insights", response_model=List[Dict[str, Any]])
def get_dashboard_insights(
    dashboard: str = Query("overview", description="overview, buyers, sellers, platform"),
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
):
    """Retrieve 3-5 structured actionable observations for dashboard headers."""
    verify_dashboard_access(dashboard if dashboard in ["buyers", "sellers", "platform"] else "overview", current_user, db)
    assistant = AnalyticsAssistantService(db)
    return assistant.get_dashboard_insights(dashboard_type=dashboard)


# ---------------------------------------------------------------------------
# Team Access Management Endpoints (Admin Only)
# ---------------------------------------------------------------------------

@router.get("/access", response_model=Dict[str, Any])
def get_team_access_overview(
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_superuser),
):
    """Retrieve list of team members and audit trail for access management."""
    members = db.exec(select(AnalyticsTeamMember).order_by(AnalyticsTeamMember.invited_at.desc())).all()
    audits = db.exec(select(AnalyticsAccessAudit).order_by(AnalyticsAccessAudit.created_at.desc()).limit(25)).all()

    formatted_members = []
    for m in members:
        try:
            perms = json.loads(m.permissions)
        except Exception:
            perms = []
        formatted_members.append({
            "id": m.id,
            "email": m.email,
            "access_level": m.access_level,
            "permissions": perms,
            "status": m.status,
            "invited_at": m.invited_at.isoformat() if m.invited_at else None,
            "last_access_at": m.last_access_at.isoformat() if m.last_access_at else None,
            "notes": m.notes,
        })

    formatted_audits = []
    for a in audits:
        formatted_audits.append({
            "id": a.id,
            "action": a.action,
            "target_email": a.target_email,
            "details": a.details,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        })

    return {
        "members": formatted_members,
        "audits": formatted_audits,
    }


@router.post("/access/invite", response_model=Dict[str, Any])
def invite_team_member(
    req: InviteTeamMemberRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_superuser),
):
    """Invite or grant a team member access to analytics dashboards."""
    existing = db.exec(select(AnalyticsTeamMember).where(AnalyticsTeamMember.email == req.email.lower())).first()
    if existing:
        existing.access_level = req.access_level
        existing.permissions = json.dumps(req.permissions)
        existing.status = "active"
        existing.notes = req.notes
        db.add(existing)
    else:
        # Check if user exists in User table
        user_match = db.exec(select(User).where(User.email == req.email.lower())).first()
        existing = AnalyticsTeamMember(
            email=req.email.lower(),
            user_id=user_match.id if user_match else None,
            access_level=req.access_level,
            permissions=json.dumps(req.permissions),
            status="active",
            invited_by_id=current_user.id,
            notes=req.notes,
        )
        db.add(existing)

    # Log audit
    audit = AnalyticsAccessAudit(
        action="invite_or_update",
        performed_by_id=current_user.id,
        target_email=req.email.lower(),
        details=f"Assigned level: {req.access_level}, permissions: {', '.join(req.permissions)}",
    )
    db.add(audit)
    db.commit()
    db.refresh(existing)

    return {"message": f"Access granted to {req.email}", "member_id": existing.id}


@router.patch("/access/{member_id}", response_model=Dict[str, Any])
def update_team_member(
    member_id: str,
    req: UpdateTeamMemberRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_superuser),
):
    """Update permissions, access level, or status of an analytics team member."""
    member = db.get(AnalyticsTeamMember, member_id)
    if not member:
        raise HTTPException(status_code=404, detail="Team member not found")

    if req.access_level is not None:
        member.access_level = req.access_level
    if req.permissions is not None:
        member.permissions = json.dumps(req.permissions)
    if req.status is not None:
        member.status = req.status
    if req.notes is not None:
        member.notes = req.notes

    audit = AnalyticsAccessAudit(
        action=f"status_{req.status}" if req.status else "update_permissions",
        performed_by_id=current_user.id,
        target_email=member.email,
        details=f"Updated status: {member.status}, level: {member.access_level}",
    )
    db.add(member)
    db.add(audit)
    db.commit()

    return {"message": "Team member updated successfully"}


@router.delete("/access/{member_id}", response_model=Dict[str, Any])
def remove_team_member(
    member_id: str,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_superuser),
):
    """Revoke and remove an analytics team member."""
    member = db.get(AnalyticsTeamMember, member_id)
    if not member:
        raise HTTPException(status_code=404, detail="Team member not found")

    email = member.email
    db.delete(member)

    audit = AnalyticsAccessAudit(
        action="remove_access",
        performed_by_id=current_user.id,
        target_email=email,
        details="Removed team member from analytics access",
    )
    db.add(audit)
    db.commit()

    return {"message": f"Removed {email} from analytics access"}
