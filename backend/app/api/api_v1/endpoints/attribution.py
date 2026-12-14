from datetime import datetime, timedelta
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import Session, select

from app.api import deps
from app.db.session import engine
from app.models.attribution import (
    AttributionAnomalyFlag,
    AttributionAuditLog,
    FollowUpPreference,
    LeadRecord,
    SaleAttribution,
)
from app.models.listing import Listing
from app.models.notification import Notification
from app.models.user import User

router = APIRouter()

# Ensure attribution tables exist without requiring a separate manual migration
try:
    from sqlmodel import SQLModel
    SQLModel.metadata.create_all(
        engine,
        tables=[
            LeadRecord.__table__,
            SaleAttribution.__table__,
            AttributionAuditLog.__table__,
            AttributionAnomalyFlag.__table__,
            FollowUpPreference.__table__,
        ],
    )
except Exception as _e:
    print(f"Attribution table init warning: {_e}")


# ── Schemas ──────────────────────────────────────────────────────────────────

class LeadCreateRequest(BaseModel):
    product_id: int
    seller_id: Optional[int] = None
    contact_channel: str  # internal_message | whatsapp | phone
    referral_source: Optional[str] = "direct"
    session_id: Optional[str] = None


class BuyerFollowUpSubmit(BaseModel):
    outcome: str  # purchased | not_purchased | negotiating | prefer_not_to_disclose
    notes: Optional[str] = None


class SellerSaleReportRequest(BaseModel):
    product_id: int
    origin: str = "suqafuran"  # suqafuran | external
    final_price: Optional[float] = None
    lead_id: Optional[int] = None
    mark_listing_sold: bool = True
    notes: Optional[str] = None


class FollowUpPreferenceUpdate(BaseModel):
    allow_follow_ups: bool


class AnomalyReviewRequest(BaseModel):
    status: str  # dismissed | confirmed_fraud
    resolution_notes: Optional[str] = None


# ── Helpers ──────────────────────────────────────────────────────────────────

VALID_CHANNELS = {"internal_message", "whatsapp", "phone"}
VALID_BUYER_OUTCOMES = {"purchased", "not_purchased", "negotiating", "prefer_not_to_disclose"}


def _compute_classification(seller_outcome: Optional[str], buyer_outcome: Optional[str]) -> str:
    if seller_outcome == "cancelled":
        return "cancelled"
    if seller_outcome == "sold" and buyer_outcome == "purchased":
        return "mutually_confirmed"
    if seller_outcome == "sold" and buyer_outcome == "not_purchased":
        return "disputed"
    if seller_outcome == "sold":
        return "seller_reported_only"
    if buyer_outcome == "purchased":
        return "buyer_reported_only"
    return "unverified"


def _log_audit(
    db: Session,
    attribution_id: int,
    actor_id: Optional[int],
    actor_role: str,
    action: str,
    previous_state: Optional[str],
    new_state: Optional[str],
    details: Optional[str] = None,
) -> None:
    log = AttributionAuditLog(
        attribution_id=attribution_id,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        previous_state=previous_state,
        new_state=new_state,
        details=details,
    )
    db.add(log)


def _flag_anomaly(
    db: Session,
    seller_id: int,
    anomaly_type: str,
    severity: str,
    description: str,
    attribution_id: Optional[int] = None,
    lead_id: Optional[int] = None,
    buyer_id: Optional[int] = None,
) -> None:
    # Avoid duplicate pending flags of the exact same type on the same attribution
    if attribution_id is not None:
        existing = db.exec(
            select(AttributionAnomalyFlag).where(
                AttributionAnomalyFlag.attribution_id == attribution_id,
                AttributionAnomalyFlag.anomaly_type == anomaly_type,
                AttributionAnomalyFlag.status == "pending_review",
            )
        ).first()
        if existing:
            return

    flag = AttributionAnomalyFlag(
        attribution_id=attribution_id,
        lead_id=lead_id,
        seller_id=seller_id,
        buyer_id=buyer_id,
        anomaly_type=anomaly_type,
        severity=severity,
        description=description,
    )
    db.add(flag)


def _run_anomaly_checks(db: Session, attr: SaleAttribution, lead: Optional[LeadRecord] = None) -> None:
    # 1. Self-confirmation / suspicious buyer-seller relationship
    if attr.buyer_id and attr.buyer_id == attr.seller_id:
        _flag_anomaly(
            db,
            seller_id=attr.seller_id,
            buyer_id=attr.buyer_id,
            attribution_id=attr.id,
            lead_id=attr.lead_id,
            anomaly_type="suspicious_relationship",
            severity="high",
            description="Buyer and seller accounts are identical on this transaction.",
        )

    # 2. Disputed / inconsistent reporting
    if attr.classification == "disputed":
        _flag_anomaly(
            db,
            seller_id=attr.seller_id,
            buyer_id=attr.buyer_id,
            attribution_id=attr.id,
            lead_id=attr.lead_id,
            anomaly_type="inconsistent_reporting",
            severity="medium",
            description="Seller reported item as sold, but buyer reported they did not purchase it.",
        )

    # 3. Abnormal selling-price discrepancy (>50% difference vs asking price)
    if attr.asking_price and attr.asking_price > 0 and attr.seller_reported_price is not None:
        ratio = attr.seller_reported_price / attr.asking_price
        if ratio < 0.5 or ratio > 1.5:
            _flag_anomaly(
                db,
                seller_id=attr.seller_id,
                buyer_id=attr.buyer_id,
                attribution_id=attr.id,
                lead_id=attr.lead_id,
                anomaly_type="price_discrepancy",
                severity="medium",
                description=(
                    f"Reported final price ({attr.currency} {attr.seller_reported_price:,.0f}) "
                    f"differs significantly from asking price ({attr.currency} {attr.asking_price:,.0f})."
                ),
            )

    # 4. Duplicate sold attributions for same product
    dup_count = len(
        db.exec(
            select(SaleAttribution).where(
                SaleAttribution.product_id == attr.product_id,
                SaleAttribution.seller_outcome == "sold",
                SaleAttribution.classification != "cancelled",
            )
        ).all()
    )
    if dup_count > 1:
        _flag_anomaly(
            db,
            seller_id=attr.seller_id,
            buyer_id=attr.buyer_id,
            attribution_id=attr.id,
            lead_id=attr.lead_id,
            anomaly_type="duplicate_transaction",
            severity="high",
            description=f"Multiple ({dup_count}) sold reports recorded for listing #{attr.product_id}.",
        )

    # 5. Unusual confirmation patterns (same buyer-seller pair >= 3 times in 24h, or <60s confirm)
    if attr.buyer_id:
        since = datetime.utcnow() - timedelta(hours=24)
        pair_recent = db.exec(
            select(SaleAttribution).where(
                SaleAttribution.seller_id == attr.seller_id,
                SaleAttribution.buyer_id == attr.buyer_id,
                SaleAttribution.created_at >= since,
            )
        ).all()
        if len(pair_recent) >= 3:
            _flag_anomaly(
                db,
                seller_id=attr.seller_id,
                buyer_id=attr.buyer_id,
                attribution_id=attr.id,
                lead_id=attr.lead_id,
                anomaly_type="unusual_confirmation_pattern",
                severity="medium",
                description="3 or more transactions logged between the same buyer and seller within 24 hours.",
            )

    if lead and attr.buyer_confirmed_at and lead.created_at:
        if (attr.buyer_confirmed_at - lead.created_at).total_seconds() < 60:
            _flag_anomaly(
                db,
                seller_id=attr.seller_id,
                buyer_id=attr.buyer_id,
                attribution_id=attr.id,
                lead_id=lead.id,
                anomaly_type="unusual_confirmation_pattern",
                severity="low",
                description="Purchase confirmed less than 60 seconds after initial lead contact.",
            )


# ── 1. Automatic Lead Tracking ───────────────────────────────────────────────

@router.post("/leads")
def create_lead(
    payload: LeadCreateRequest,
    db: Session = Depends(deps.get_db),
    current_user: Optional[User] = Depends(deps.get_current_user_optional),
) -> Any:
    channel = payload.contact_channel.strip().lower()
    if channel not in VALID_CHANNELS:
        raise HTTPException(status_code=400, detail="Invalid contact_channel")

    listing = db.get(Listing, payload.product_id)
    if not listing:
        raise HTTPException(status_code=404, detail="Product not found")

    seller_id = payload.seller_id or listing.owner_id
    buyer_id = current_user.id if current_user else None

    # Deduplicate within 30 minutes for same actor + product + channel
    window_start = datetime.utcnow() - timedelta(minutes=30)
    dedup_query = select(LeadRecord).where(
        LeadRecord.product_id == payload.product_id,
        LeadRecord.contact_channel == channel,
        LeadRecord.created_at >= window_start,
    )
    if buyer_id is not None:
        dedup_query = dedup_query.where(LeadRecord.buyer_id == buyer_id)
    elif payload.session_id:
        dedup_query = dedup_query.where(LeadRecord.session_id == payload.session_id)
    else:
        dedup_query = None

    if dedup_query is not None:
        existing = db.exec(dedup_query).first()
        if existing:
            return {
                "lead_id": existing.id,
                "lead_uid": existing.lead_uid,
                "deduplicated": True,
                "lead_status": existing.lead_status,
            }

    now = datetime.utcnow()
    lead = LeadRecord(
        buyer_id=buyer_id,
        seller_id=seller_id,
        product_id=payload.product_id,
        contact_channel=channel,
        referral_source=(payload.referral_source or "direct")[:100],
        session_id=(payload.session_id or "")[:128] or None,
        lead_status="initiated",
        follow_up_scheduled_at=now + timedelta(hours=24) if buyer_id else None,
        created_at=now,
        updated_at=now,
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)

    return {
        "lead_id": lead.id,
        "lead_uid": lead.lead_uid,
        "deduplicated": False,
        "lead_status": lead.lead_status,
    }


# ── 2. Buyer Follow-up System & Privacy Preferences ─────────────────────────

@router.get("/buyer/preferences")
def get_buyer_follow_up_preferences(
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    pref = db.exec(
        select(FollowUpPreference).where(FollowUpPreference.user_id == current_user.id)
    ).first()
    return {"allow_follow_ups": pref.allow_follow_ups if pref else True}


@router.put("/buyer/preferences")
def update_buyer_follow_up_preferences(
    payload: FollowUpPreferenceUpdate,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    pref = db.exec(
        select(FollowUpPreference).where(FollowUpPreference.user_id == current_user.id)
    ).first()
    if not pref:
        pref = FollowUpPreference(user_id=current_user.id, allow_follow_ups=payload.allow_follow_ups)
    else:
        pref.allow_follow_ups = payload.allow_follow_ups
        pref.updated_at = datetime.utcnow()
    db.add(pref)
    db.commit()
    return {"allow_follow_ups": pref.allow_follow_ups}


@router.get("/buyer/follow-ups")
def get_buyer_follow_ups(
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    pref = db.exec(
        select(FollowUpPreference).where(FollowUpPreference.user_id == current_user.id)
    ).first()
    if pref and not pref.allow_follow_ups:
        return {"opted_out": True, "follow_ups": []}

    leads = db.exec(
        select(LeadRecord)
        .where(
            LeadRecord.buyer_id == current_user.id,
            LeadRecord.lead_status.in_(["initiated", "follow_up_sent", "seller_reported"]),
        )
        .order_by(LeadRecord.created_at.desc())
        .limit(20)
    ).all()

    results = []
    for lead in leads:
        attr = db.exec(
            select(SaleAttribution).where(SaleAttribution.lead_id == lead.id)
        ).first()
        if attr and attr.buyer_outcome:
            continue
        listing = db.get(Listing, lead.product_id)
        seller = db.get(User, lead.seller_id)
        results.append({
            "lead_id": lead.id,
            "lead_uid": lead.lead_uid,
            "product_id": lead.product_id,
            "product_title": listing.title_en if listing else f"Listing #{lead.product_id}",
            "product_image": listing.images[0] if (listing and listing.images) else None,
            "asking_price": listing.price if listing else None,
            "currency": listing.currency if listing else "KES",
            "seller_name": (seller.business_name or seller.full_name) if seller else "Seller",
            "contact_channel": lead.contact_channel,
            "contacted_at": lead.created_at.isoformat(),
            "seller_reported_sold": bool(attr and attr.seller_outcome == "sold"),
        })

    return {"opted_out": False, "follow_ups": results}


@router.post("/buyer/follow-ups/{lead_id}")
def submit_buyer_follow_up(
    lead_id: int,
    payload: BuyerFollowUpSubmit,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    outcome = payload.outcome.strip().lower()
    if outcome not in VALID_BUYER_OUTCOMES:
        raise HTTPException(status_code=400, detail="Invalid follow-up outcome")

    lead = db.get(LeadRecord, lead_id)
    if not lead or lead.buyer_id != current_user.id:
        raise HTTPException(status_code=404, detail="Lead not found")

    listing = db.get(Listing, lead.product_id)
    attr = db.exec(select(SaleAttribution).where(SaleAttribution.lead_id == lead.id)).first()
    now = datetime.utcnow()

    if not attr:
        # Also check if seller already reported a sale on this product without linking lead_id
        attr = db.exec(
            select(SaleAttribution).where(
                SaleAttribution.product_id == lead.product_id,
                SaleAttribution.seller_id == lead.seller_id,
                SaleAttribution.buyer_id.is_(None),
            )
        ).first()
        if attr:
            attr.lead_id = lead.id
            attr.buyer_id = current_user.id

    prev_class = attr.classification if attr else None
    if not attr:
        attr = SaleAttribution(
            lead_id=lead.id,
            product_id=lead.product_id,
            seller_id=lead.seller_id,
            buyer_id=current_user.id,
            origin="suqafuran",
            asking_price=listing.price if listing else None,
            currency=listing.currency if listing else "KES",
            buyer_outcome=outcome,
            buyer_confirmed_at=now,
            notes=payload.notes,
        )
    else:
        attr.buyer_outcome = outcome
        attr.buyer_confirmed_at = now
        if payload.notes:
            attr.notes = payload.notes

    attr.classification = _compute_classification(attr.seller_outcome, attr.buyer_outcome)
    attr.updated_at = now
    db.add(attr)
    db.commit()
    db.refresh(attr)

    lead.lead_status = "buyer_responded"
    lead.updated_at = now
    db.add(lead)

    _log_audit(
        db,
        attribution_id=attr.id,
        actor_id=current_user.id,
        actor_role="buyer",
        action=f"buyer_follow_up:{outcome}",
        previous_state=prev_class,
        new_state=attr.classification,
        details=payload.notes,
    )
    _run_anomaly_checks(db, attr, lead)
    db.commit()

    return {
        "attribution_uid": attr.attribution_uid,
        "classification": attr.classification,
        "buyer_outcome": attr.buyer_outcome,
    }


# ── 3. Seller Sales Reporting & Incentives ───────────────────────────────────

@router.get("/seller/leads")
def get_seller_leads(
    product_id: Optional[int] = None,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    query = select(LeadRecord).where(LeadRecord.seller_id == current_user.id)
    if product_id is not None:
        query = query.where(LeadRecord.product_id == product_id)
    leads = db.exec(query.order_by(LeadRecord.created_at.desc()).limit(50)).all()

    items = []
    for lead in leads:
        listing = db.get(Listing, lead.product_id)
        buyer = db.get(User, lead.buyer_id) if lead.buyer_id else None
        # Privacy: expose only first name/initial, never buyer phone/email
        buyer_label = "Anonymous Visitor"
        if buyer and buyer.full_name:
            parts = buyer.full_name.strip().split()
            buyer_label = f"{parts[0]} {parts[1][0]}." if len(parts) > 1 else parts[0]

        items.append({
            "id": lead.id,
            "lead_uid": lead.lead_uid,
            "product_id": lead.product_id,
            "product_title": listing.title_en if listing else f"Listing #{lead.product_id}",
            "buyer_label": buyer_label,
            "contact_channel": lead.contact_channel,
            "lead_status": lead.lead_status,
            "created_at": lead.created_at.isoformat(),
        })
    return {"leads": items}


@router.post("/seller/report-sale")
def seller_report_sale(
    payload: SellerSaleReportRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    listing = db.get(Listing, payload.product_id)
    if not listing:
        raise HTTPException(status_code=404, detail="Product not found")
    if listing.owner_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to report sales for this product")

    origin = payload.origin.strip().lower()
    if origin not in {"suqafuran", "external"}:
        raise HTTPException(status_code=400, detail="Origin must be 'suqafuran' or 'external'")

    lead = db.get(LeadRecord, payload.lead_id) if payload.lead_id else None
    if lead and lead.seller_id != listing.owner_id:
        raise HTTPException(status_code=400, detail="Lead does not belong to this seller")

    # Prevent duplicate seller report for the same lead or active sold listing
    if lead:
        existing_by_lead = db.exec(
            select(SaleAttribution).where(
                SaleAttribution.lead_id == lead.id,
                SaleAttribution.seller_outcome == "sold",
            )
        ).first()
        if existing_by_lead:
            raise HTTPException(status_code=400, detail="A sale has already been reported for this lead")

    existing_by_product = db.exec(
        select(SaleAttribution).where(
            SaleAttribution.product_id == payload.product_id,
            SaleAttribution.seller_outcome == "sold",
            SaleAttribution.classification != "cancelled",
        )
    ).first()
    if existing_by_product:
        raise HTTPException(status_code=400, detail="This product has already been reported as sold")

    now = datetime.utcnow()
    # Check if buyer already submitted a follow-up for this lead or product
    attr = None
    if lead:
        attr = db.exec(select(SaleAttribution).where(SaleAttribution.lead_id == lead.id)).first()

    prev_class = attr.classification if attr else None
    if not attr:
        attr = SaleAttribution(
            lead_id=lead.id if lead else None,
            product_id=listing.id,
            seller_id=listing.owner_id,
            buyer_id=lead.buyer_id if lead else None,
            origin=origin,
            asking_price=listing.price,
            seller_reported_price=payload.final_price if payload.final_price is not None else listing.price,
            currency=listing.currency or "KES",
            seller_outcome="sold",
            seller_reported_at=now,
            notes=payload.notes,
        )
    else:
        attr.origin = origin
        attr.seller_outcome = "sold"
        attr.seller_reported_price = payload.final_price if payload.final_price is not None else listing.price
        attr.seller_reported_at = now
        if payload.notes:
            attr.notes = payload.notes

    attr.classification = _compute_classification(attr.seller_outcome, attr.buyer_outcome)
    attr.updated_at = now
    db.add(attr)

    if lead:
        lead.lead_status = "seller_reported"
        lead.updated_at = now
        db.add(lead)

    if payload.mark_listing_sold:
        listing.is_sold = True
        listing.status = "sold"
        db.add(listing)

    db.commit()
    db.refresh(attr)

    _log_audit(
        db,
        attribution_id=attr.id,
        actor_id=current_user.id,
        actor_role="seller",
        action=f"seller_reported_sold:{origin}",
        previous_state=prev_class,
        new_state=attr.classification,
        details=f"final_price={attr.seller_reported_price}",
    )
    _run_anomaly_checks(db, attr, lead)
    db.commit()

    return {
        "attribution_id": attr.id,
        "attribution_uid": attr.attribution_uid,
        "classification": attr.classification,
        "origin": attr.origin,
    }


@router.get("/seller/insights")
def get_seller_attribution_insights(
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    leads = db.exec(select(LeadRecord).where(LeadRecord.seller_id == current_user.id)).all()
    attributions = db.exec(select(SaleAttribution).where(SaleAttribution.seller_id == current_user.id)).all()

    total_leads = len(leads)
    reported_sales = [a for a in attributions if a.seller_outcome == "sold"]
    mutually_confirmed = [a for a in attributions if a.classification == "mutually_confirmed"]
    disputed = [a for a in attributions if a.classification == "disputed"]

    # Reporting rate rewards sellers for reporting outcomes; never penalizes for buyer non-response
    reporting_rate = round((len(reported_sales) / total_leads) * 100, 1) if total_leads > 0 else 0.0
    verified_value = sum((a.seller_reported_price or a.asking_price or 0.0) for a in mutually_confirmed)
    reported_value = sum((a.seller_reported_price or a.asking_price or 0.0) for a in reported_sales)

    if len(mutually_confirmed) >= 5 and len(disputed) == 0:
        reliability_tier = "Trusted Verified Seller"
    elif len(mutually_confirmed) >= 1 or (len(reported_sales) >= 2 and len(disputed) == 0):
        reliability_tier = "Verified Partner"
    else:
        reliability_tier = "Active Seller"

    return {
        "total_leads": total_leads,
        "channels": {
            "internal_message": sum(1 for l in leads if l.contact_channel == "internal_message"),
            "whatsapp": sum(1 for l in leads if l.contact_channel == "whatsapp"),
            "phone": sum(1 for l in leads if l.contact_channel == "phone"),
        },
        "seller_reported_sales": len(reported_sales),
        "mutually_confirmed_sales": len(mutually_confirmed),
        "seller_reporting_rate": reporting_rate,
        "verified_transaction_value": round(verified_value, 2),
        "reported_transaction_value": round(reported_value, 2),
        "reliability_tier": reliability_tier,
        "promo_eligible": len(mutually_confirmed) >= 1 or len(reported_sales) >= 3,
    }


# ── 4. Automated Follow-up Notification Dispatcher ───────────────────────────

@router.post("/follow-ups/dispatch")
def dispatch_due_follow_ups(
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    if not (current_user.is_admin or current_user.is_agent):
        raise HTTPException(status_code=403, detail="Admin or agent access required")

    now = datetime.utcnow()
    due_leads = db.exec(
        select(LeadRecord).where(
            LeadRecord.buyer_id.is_not(None),
            LeadRecord.lead_status == "initiated",
            LeadRecord.follow_up_scheduled_at <= now,
        )
    ).all()

    sent_count = 0
    for lead in due_leads:
        pref = db.exec(
            select(FollowUpPreference).where(FollowUpPreference.user_id == lead.buyer_id)
        ).first()
        if pref and not pref.allow_follow_ups:
            lead.lead_status = "closed"
            db.add(lead)
            continue

        listing = db.get(Listing, lead.product_id)
        title = listing.title_en if listing else f"Listing #{lead.product_id}"
        notif = Notification(
            user_id=lead.buyer_id,
            title="Quick check-in on your Suqafuran inquiry",
            message=f"Did you end up purchasing '{title}'? Share a 1-tap update in your Account.",
            type="follow_up",
            is_read=False,
        )
        db.add(notif)
        lead.lead_status = "follow_up_sent"
        lead.follow_up_sent_at = now
        lead.updated_at = now
        db.add(lead)
        sent_count += 1

    db.commit()
    return {"dispatched": sent_count}


# ── 5. Admin Attribution & Fraud Review Dashboard ────────────────────────────

@router.get("/admin/dashboard")
def get_admin_attribution_dashboard(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    if not (current_user.is_admin or current_user.is_agent):
        raise HTTPException(status_code=403, detail="Admin access required")

    since = datetime.utcnow() - timedelta(days=days)
    leads = db.exec(select(LeadRecord).where(LeadRecord.created_at >= since)).all()
    attributions = db.exec(select(SaleAttribution).where(SaleAttribution.created_at >= since)).all()
    anomalies = db.exec(
        select(AttributionAnomalyFlag).order_by(AttributionAnomalyFlag.created_at.desc()).limit(50)
    ).all()
    audit_logs = db.exec(
        select(AttributionAuditLog).order_by(AttributionAuditLog.created_at.desc()).limit(50)
    ).all()

    unique_leads = len(leads)
    internal_messages = sum(1 for l in leads if l.contact_channel == "internal_message")
    whatsapp_clicks = sum(1 for l in leads if l.contact_channel == "whatsapp")
    phone_clicks = sum(1 for l in leads if l.contact_channel == "phone")

    seller_reported = sum(1 for a in attributions if a.seller_outcome == "sold")
    buyer_reported = sum(1 for a in attributions if a.buyer_outcome == "purchased")
    mutually_confirmed = sum(1 for a in attributions if a.classification == "mutually_confirmed")
    disputed = sum(1 for a in attributions if a.classification == "disputed")
    unverified = sum(1 for a in attributions if a.classification == "unverified")
    cancelled = sum(1 for a in attributions if a.classification == "cancelled")

    verified_value = sum(
        (a.seller_reported_price or a.asking_price or 0.0)
        for a in attributions
        if a.classification == "mutually_confirmed"
    )
    reported_value = sum(
        (a.seller_reported_price or a.asking_price or 0.0)
        for a in attributions
        if a.seller_outcome == "sold" and a.classification != "cancelled"
    )
    # Conservative estimated value: verified + 50% weight on unconfirmed seller-reported/buyer-reported
    estimated_value = verified_value + 0.5 * sum(
        (a.seller_reported_price or a.asking_price or 0.0)
        for a in attributions
        if a.classification in {"seller_reported_only", "buyer_reported_only"}
    )

    seller_reporting_rate = round((seller_reported / unique_leads) * 100, 1) if unique_leads > 0 else 0.0
    lead_to_reported_conv = round((seller_reported / unique_leads) * 100, 1) if unique_leads > 0 else 0.0
    lead_to_confirmed_conv = round((mutually_confirmed / unique_leads) * 100, 1) if unique_leads > 0 else 0.0

    recent_attributions = []
    for a in sorted(attributions, key=lambda x: x.created_at, reverse=True)[:30]:
        listing = db.get(Listing, a.product_id)
        seller = db.get(User, a.seller_id)
        recent_attributions.append({
            "id": a.id,
            "attribution_uid": a.attribution_uid,
            "product_id": a.product_id,
            "product_title": listing.title_en if listing else f"Listing #{a.product_id}",
            "seller_name": (seller.business_name or seller.full_name) if seller else f"Seller #{a.seller_id}",
            "origin": a.origin,
            "asking_price": a.asking_price,
            "seller_reported_price": a.seller_reported_price,
            "currency": a.currency,
            "seller_outcome": a.seller_outcome,
            "buyer_outcome": a.buyer_outcome,
            "classification": a.classification,
            "created_at": a.created_at.isoformat(),
        })

    return {
        "window_days": days,
        "metrics": {
            "unique_leads": unique_leads,
            "product_contact_clicks": unique_leads,
            "internal_messages": internal_messages,
            "whatsapp_clicks": whatsapp_clicks,
            "phone_clicks": phone_clicks,
            "seller_reported_sales": seller_reported,
            "buyer_reported_sales": buyer_reported,
            "mutually_confirmed_sales": mutually_confirmed,
            "disputed_sales": disputed,
            "unverified_outcomes": unverified,
            "cancelled_sales": cancelled,
            "verified_transaction_value": round(verified_value, 2),
            "reported_transaction_value": round(reported_value, 2),
            "estimated_transaction_value": round(estimated_value, 2),
            "seller_reporting_rate": seller_reporting_rate,
            "lead_to_reported_sale_conversion": lead_to_reported_conv,
            "lead_to_confirmed_sale_conversion": lead_to_confirmed_conv,
        },
        "recent_attributions": recent_attributions,
        "anomalies": [
            {
                "id": f.id,
                "attribution_id": f.attribution_id,
                "seller_id": f.seller_id,
                "buyer_id": f.buyer_id,
                "anomaly_type": f.anomaly_type,
                "severity": f.severity,
                "description": f.description,
                "status": f.status,
                "resolution_notes": f.resolution_notes,
                "created_at": f.created_at.isoformat(),
            }
            for f in anomalies
        ],
        "audit_logs": [
            {
                "id": log.id,
                "attribution_id": log.attribution_id,
                "actor_role": log.actor_role,
                "action": log.action,
                "previous_state": log.previous_state,
                "new_state": log.new_state,
                "details": log.details,
                "created_at": log.created_at.isoformat(),
            }
            for log in audit_logs
        ],
    }


@router.patch("/admin/anomalies/{flag_id}")
def review_anomaly_flag(
    flag_id: int,
    payload: AnomalyReviewRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    if not (current_user.is_admin or current_user.is_agent):
        raise HTTPException(status_code=403, detail="Admin access required")

    if payload.status not in {"dismissed", "confirmed_fraud"}:
        raise HTTPException(status_code=400, detail="Status must be 'dismissed' or 'confirmed_fraud'")

    flag = db.get(AttributionAnomalyFlag, flag_id)
    if not flag:
        raise HTTPException(status_code=404, detail="Anomaly flag not found")

    flag.status = payload.status
    flag.reviewed_by = current_user.id
    flag.reviewed_at = datetime.utcnow()
    flag.resolution_notes = payload.resolution_notes
    db.add(flag)

    if flag.attribution_id:
        attr = db.get(SaleAttribution, flag.attribution_id)
        if attr:
            prev_class = attr.classification
            if payload.status == "confirmed_fraud":
                attr.classification = "cancelled"
                attr.updated_at = datetime.utcnow()
                db.add(attr)
            _log_audit(
                db,
                attribution_id=attr.id,
                actor_id=current_user.id,
                actor_role="admin",
                action=f"anomaly_review:{payload.status}",
                previous_state=prev_class,
                new_state=attr.classification,
                details=payload.resolution_notes,
            )

    db.commit()
    return {"id": flag.id, "status": flag.status}
