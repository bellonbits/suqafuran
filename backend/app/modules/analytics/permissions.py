"""Administrator authorization and audit logging for Visitor Intelligence endpoints."""

import logging
from fastapi import Depends, HTTPException, Request, status
from sqlmodel import Session

from app.api import deps
from app.models.audit import AuditLog
from app.models.user import User

logger = logging.getLogger(__name__)


def require_analytics_admin(
    request: Request,
    current_user: User = Depends(deps.get_current_user),
    db: Session = Depends(deps.get_db),
) -> User:
    """Restrict analytics dashboard endpoints strictly to active administrators and audit access."""
    if not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive account")
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required for visitor intelligence analytics",
        )

    # Audit administrative access for sensitive write/privacy operations (best-effort)
    if request.method in ("DELETE", "PUT", "PATCH"):
        try:
            db.add(
                AuditLog(
                    user_id=current_user.id,
                    action=f"ANALYTICS_ADMIN_{request.method}",
                    resource_type="analytics",
                    resource_id=None,
                    details=f"{request.method} {request.url.path}",
                )
            )
            db.commit()
        except Exception as e:
            db.rollback()
            logger.debug(f"Failed to audit analytics admin access: {e}")

    return current_user
