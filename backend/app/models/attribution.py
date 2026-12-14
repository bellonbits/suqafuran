from datetime import datetime
from typing import Optional
import uuid
from sqlmodel import Field, SQLModel


def _gen_uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


class LeadRecord(SQLModel, table=True):
    __tablename__ = "lead_record"

    id: Optional[int] = Field(default=None, primary_key=True)
    lead_uid: str = Field(default_factory=lambda: _gen_uid("LD"), unique=True, index=True)
    buyer_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    seller_id: int = Field(foreign_key="user.id", index=True)
    product_id: int = Field(foreign_key="listing.id", index=True)
    contact_channel: str = Field(index=True)  # internal_message | whatsapp | phone
    referral_source: Optional[str] = Field(default="direct")
    session_id: Optional[str] = Field(default=None, index=True)
    lead_status: str = Field(default="initiated", index=True)  # initiated | follow_up_sent | buyer_responded | seller_reported | closed
    follow_up_scheduled_at: Optional[datetime] = Field(default=None)
    follow_up_sent_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class SaleAttribution(SQLModel, table=True):
    __tablename__ = "sale_attribution"

    id: Optional[int] = Field(default=None, primary_key=True)
    attribution_uid: str = Field(default_factory=lambda: _gen_uid("SA"), unique=True, index=True)
    lead_id: Optional[int] = Field(default=None, foreign_key="lead_record.id", index=True)
    product_id: int = Field(foreign_key="listing.id", index=True)
    seller_id: int = Field(foreign_key="user.id", index=True)
    buyer_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    origin: str = Field(default="suqafuran", index=True)  # suqafuran | external
    asking_price: Optional[float] = Field(default=None)
    seller_reported_price: Optional[float] = Field(default=None)
    currency: str = Field(default="KES")
    seller_outcome: Optional[str] = Field(default=None)  # sold | cancelled
    buyer_outcome: Optional[str] = Field(default=None)  # purchased | not_purchased | negotiating | prefer_not_to_disclose
    classification: str = Field(default="unverified", index=True)
    # mutually_confirmed | seller_reported_only | buyer_reported_only | disputed | unverified | cancelled
    seller_reported_at: Optional[datetime] = Field(default=None)
    buyer_confirmed_at: Optional[datetime] = Field(default=None)
    notes: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class AttributionAuditLog(SQLModel, table=True):
    __tablename__ = "attribution_audit_log"

    id: Optional[int] = Field(default=None, primary_key=True)
    attribution_id: int = Field(foreign_key="sale_attribution.id", index=True)
    actor_id: Optional[int] = Field(default=None, foreign_key="user.id")
    actor_role: str = Field(default="system")  # buyer | seller | admin | system
    action: str
    previous_state: Optional[str] = Field(default=None)
    new_state: Optional[str] = Field(default=None)
    details: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class AttributionAnomalyFlag(SQLModel, table=True):
    __tablename__ = "attribution_anomaly_flag"

    id: Optional[int] = Field(default=None, primary_key=True)
    attribution_id: Optional[int] = Field(default=None, foreign_key="sale_attribution.id", index=True)
    lead_id: Optional[int] = Field(default=None, foreign_key="lead_record.id", index=True)
    seller_id: int = Field(foreign_key="user.id", index=True)
    buyer_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    anomaly_type: str = Field(index=True)
    # duplicate_transaction | price_discrepancy | inconsistent_reporting | unusual_confirmation_pattern | suspicious_relationship
    severity: str = Field(default="medium")  # low | medium | high
    description: str
    status: str = Field(default="pending_review", index=True)  # pending_review | dismissed | confirmed_fraud
    reviewed_by: Optional[int] = Field(default=None, foreign_key="user.id")
    reviewed_at: Optional[datetime] = Field(default=None)
    resolution_notes: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class FollowUpPreference(SQLModel, table=True):
    __tablename__ = "follow_up_preference"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True, index=True)
    allow_follow_ups: bool = Field(default=True)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
