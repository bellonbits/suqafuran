"""Administrator RBAC permissions and mandatory access auditing for Visitor Intelligence."""

import logging
from fastapi import Depends, HTTPException, Request, status
from sqlmodel import Session

from app.api import deps
from app.models.audit import AuditLog
from app.models.user import User

logger = logging.getLogger(__name__)


def _check_admin_and_audit(
    request: Request,
    current_user: User,
    db: Session,
    *,
    action_label: str,
    always_audit: bool = False,
) -> User:
    if not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive account")
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required for visitor intelligence analytics",
        )

    if always_audit or request.method in ("DELETE", "PUT", "PATCH"):
        try:
            q = f"?{request.url.query}" if request.url.query else ""
            res_id = 0
            for seg in reversed(request.url.path.strip("/").split("/")):
                if seg.isdigit():
                    res_id = int(seg)
                    break
            db.add(
                AuditLog(
                    user_id=current_user.id,
                    action=action_label,
                    resource_type="analytics",
                    resource_id=res_id,
                    details=f"{request.method} {request.url.path}{q}"[:500],
                )
            )
            db.commit()
        except Exception as e:
            db.rollback()
            logger.debug(f"Failed to audit analytics admin access: {e}")

    return current_user


def require_analytics_admin(
    request: Request,
    current_user: User = Depends(deps.get_current_user),
    db: Session = Depends(deps.get_db),
) -> User:
    """General analytics endpoints — restricted to active administrators."""
    return _check_admin_and_audit(
        request,
        current_user,
        db,
        action_label=f"ANALYTICS_ADMIN_{request.method}",
        always_audit=False,
    )


def require_identity_admin(
    request: Request,
    current_user: User = Depends(deps.get_current_user),
    db: Session = Depends(deps.get_db),
) -> User:
    """Registered visitor identity & profile access — restricted and always audited."""
    return _check_admin_and_audit(
        request,
        current_user,
        db,
        action_label="ANALYTICS_IDENTITY_ACCESS",
        always_audit=True,
    )


def require_security_admin(
    request: Request,
    current_user: User = Depends(deps.get_current_user),
    db: Session = Depends(deps.get_db),
) -> User:
    """OTP & password reset security monitoring — restricted and always audited."""
    return _check_admin_and_audit(
        request,
        current_user,
        db,
        action_label="ANALYTICS_SECURITY_ACCESS",
        always_audit=True,
    )


def require_communications_admin(
    request: Request,
    current_user: User = Depends(deps.get_current_user),
    db: Session = Depends(deps.get_db),
) -> User:
    """Individual email recipient & messaging metadata reports — restricted and always audited."""
    return _check_admin_and_audit(
        request,
        current_user,
        db,
        action_label="ANALYTICS_COMMUNICATIONS_ACCESS",
        always_audit=True,
    )
