"""Analytics team access models and audit logging."""

from sqlmodel import SQLModel, Field
from datetime import datetime
from typing import Optional
from uuid import uuid4


class AnalyticsTeamMember(SQLModel, table=True):
    """Team members with granted access to analytics dashboards."""

    __tablename__ = "analytics_team_member"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    email: str = Field(unique=True, index=True)
    user_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    access_level: str = Field(default="viewer", index=True)  # "admin" | "viewer"
    permissions: str = Field(default='["overview","buyers","sellers","platform","ga4","assistant"]')  # JSON list
    status: str = Field(default="active", index=True)  # "active" | "pending" | "revoked"
    invited_by_id: Optional[int] = Field(default=None, foreign_key="user.id")
    invited_at: datetime = Field(default_factory=datetime.utcnow)
    last_access_at: Optional[datetime] = None
    notes: Optional[str] = None


class AnalyticsAccessAudit(SQLModel, table=True):
    """Audit trail for changes made to analytics team access and permissions."""

    __tablename__ = "analytics_access_audit"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    action: str = Field(index=True)  # "invite", "update_permissions", "revoke", "re-activate", "delete"
    performed_by_id: Optional[int] = Field(default=None, foreign_key="user.id")
    target_email: str = Field(index=True)
    details: Optional[str] = None  # JSON details or description
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
