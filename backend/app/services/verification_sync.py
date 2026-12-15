"""
Authoritative verification state synchronization and publishing permission checks.

Source of truth for identity verification:
- `VerificationRequest` (latest record by created_at, id)
- Only an explicitly `approved` VerificationRequest (not `failed`) grants
  `User.is_verified = True` and identity-verified badges.
- `email_verified` and `phone_verified` are contact verification flags and are
  kept distinct from identity verification (`is_verified`).
"""
from datetime import datetime
from typing import Optional, Tuple
from sqlmodel import Session, select

from app.models.user import User, UserVerifiedLevel
from app.models.verification import VerificationRequest, VerificationStatus
from app.models.subscription_features import IdentityVerification
from app.models.business import Business


IDENTITY_TIER_LEVELS = {
    UserVerifiedLevel.id,
    UserVerifiedLevel.tier2,
    UserVerifiedLevel.tier3,
    UserVerifiedLevel.premium,
    UserVerifiedLevel.trusted,
}


def get_latest_verification_request(
    db: Session, user_id: int
) -> Optional[VerificationRequest]:
    """Return the most recent VerificationRequest for a user, if any."""
    return db.exec(
        select(VerificationRequest)
        .where(VerificationRequest.user_id == user_id)
        .order_by(VerificationRequest.created_at.desc(), VerificationRequest.id.desc())
    ).first()


def is_identity_verified_from_request(req: Optional[VerificationRequest]) -> bool:
    """
    Only an explicitly APPROVED VerificationRequest whose auto_verification_status
    is not 'failed' grants identity-verified status.
    """
    if req is None:
        return False
    if req.status != VerificationStatus.APPROVED:
        return False
    if (req.auto_verification_status or "").strip().lower() == "failed":
        return False
    return True


def get_effective_verification_status(db: Session, user: User) -> str:
    """
    Return the authoritative verification status string for a user:
    'approved' | 'pending' | 'rejected' | 'failed' | 'not_submitted'
    """
    latest = get_latest_verification_request(db, user.id)
    if latest is None:
        return "approved" if user.is_verified else "not_submitted"

    auto_status = (latest.auto_verification_status or "").strip().lower()
    if latest.status == VerificationStatus.REJECTED:
        return "rejected"
    if auto_status == "failed":
        return "failed"
    if latest.status == VerificationStatus.APPROVED:
        return "approved"
    if latest.status == VerificationStatus.PENDING:
        return "pending"
    return "not_submitted"


def _downgrade_verified_level(user: User) -> UserVerifiedLevel:
    """Return appropriate non-identity verification level based on contact verification."""
    if user.verified_level in IDENTITY_TIER_LEVELS or user.verified_level == UserVerifiedLevel.guest:
        if user.email_verified or user.phone_verified:
            return UserVerifiedLevel.tier1
        return UserVerifiedLevel.guest
    return user.verified_level


def _approved_tier_level(req: VerificationRequest) -> UserVerifiedLevel:
    tier = (req.tier or "").strip().lower()
    if tier == "premium":
        return UserVerifiedLevel.premium
    if tier == "tier3":
        return UserVerifiedLevel.tier3
    return UserVerifiedLevel.tier2


def sync_user_verification_state(
    db: Session,
    user_id: int,
    *,
    commit: bool = False,
) -> Optional[User]:
    """
    Synchronize User.is_verified, User.verified_level, IdentityVerification,
    Business.is_verified, and Seller.verification_status from the authoritative
    latest VerificationRequest.
    """
    user = db.get(User, user_id)
    if not user:
        return None

    latest = get_latest_verification_request(db, user_id)
    approved = is_identity_verified_from_request(latest)
    effective_status = get_effective_verification_status(db, user) if latest else "not_submitted"

    if approved and latest is not None:
        user.is_verified = True
        user.verified_level = _approved_tier_level(latest)
    else:
        user.is_verified = False
        user.verified_level = _downgrade_verified_level(user)

    user.updated_at = datetime.utcnow()
    db.add(user)

    # Sync IdentityVerification if record exists
    identity_verif = db.exec(
        select(IdentityVerification).where(IdentityVerification.seller_id == user_id)
    ).first()
    if identity_verif:
        if approved and latest is not None:
            identity_verif.status = "approved"
            identity_verif.rejection_reason = None
            identity_verif.verified_at = identity_verif.verified_at or datetime.utcnow()
        elif effective_status in ("rejected", "failed"):
            identity_verif.status = "rejected"
            identity_verif.rejection_reason = latest.notes if latest else "Verification rejected"
            identity_verif.verified_at = None
        elif effective_status == "pending":
            identity_verif.status = "pending"
            identity_verif.verified_at = None
        else:
            identity_verif.status = "not_started"
            identity_verif.verified_at = None
        identity_verif.updated_at = datetime.utcnow()
        db.add(identity_verif)

    # Sync Business records owned by this user
    businesses = db.exec(
        select(Business).where(Business.owner_id == user_id)
    ).all()
    for biz in businesses:
        biz.is_verified = approved
        db.add(biz)

    if commit:
        db.commit()
        db.refresh(user)

    return user


def can_user_publish_listing(db: Session, user: User) -> Tuple[bool, str]:
    """
    Evaluate marketplace publishing permissions independently from whether the
    user holds a verified identity badge, while enforcing verification restrictions:
    - Suspended / inactive accounts are blocked.
    - Accounts with REJECTED, FAILED, or PENDING identity verification records are blocked.
    - Accounts with NOT_SUBMITTED or APPROVED records are allowed if they satisfy
      the marketplace contact verification policy (email/phone verified or tier1+).
    """
    if not user.is_active or user.is_suspended:
        return False, "Your account is suspended or inactive and cannot publish listings."

    latest = get_latest_verification_request(db, user.id)
    if latest is not None:
        auto_status = (latest.auto_verification_status or "").strip().lower()
        if latest.status == VerificationStatus.REJECTED:
            return (
                False,
                "Your identity verification was rejected. Please submit valid verification documents before publishing listings.",
            )
        if auto_status == "failed":
            return (
                False,
                "Your identity verification failed. Please resubmit valid verification documents before publishing listings.",
            )
        if latest.status == VerificationStatus.PENDING:
            return (
                False,
                "Your identity verification is currently under review. You can publish listings once review is complete.",
            )

    # Also check legacy IdentityVerification in case it was explicitly rejected
    identity_verif = db.exec(
        select(IdentityVerification).where(IdentityVerification.seller_id == user.id)
    ).first()
    if identity_verif and identity_verif.status == "rejected" and not is_identity_verified_from_request(latest):
        return (
            False,
            "Your identity verification was rejected. Please complete verification before publishing listings.",
        )

    # Existing marketplace contact-verification policy for NOT_SUBMITTED / APPROVED
    has_contact_verification = (
        bool(user.email_verified)
        or bool(user.phone_verified)
        or bool(user.is_verified)
        or user.has_verification_level(UserVerifiedLevel.phone)
        or user.has_verification_level(UserVerifiedLevel.tier1)
        or user.has_verification_level(UserVerifiedLevel.tier2)
        or bool(user.phone and len(user.phone.strip()) >= 8)
    )
    if not has_contact_verification:
        return (
            False,
            "Phone verification required to post products. Please verify your phone number to get started.",
        )

    return True, ""


def reconcile_stale_verifications(db: Session) -> int:
    """
    Find and fix any users whose `is_verified` or `IdentityVerification`
    contradicts their latest VerificationRequest (e.g. DENIED/FAILED/PENDING
    users still marked `is_verified = True`). Returns count of updated users.
    """
    all_reqs = db.exec(
        select(VerificationRequest).order_by(
            VerificationRequest.user_id,
            VerificationRequest.created_at.desc(),
            VerificationRequest.id.desc(),
        )
    ).all()

    latest_by_user: dict[int, VerificationRequest] = {}
    for req in all_reqs:
        if req.user_id not in latest_by_user:
            latest_by_user[req.user_id] = req

    updated = 0
    for user_id, latest in latest_by_user.items():
        user = db.get(User, user_id)
        if not user:
            continue
        expected_verified = is_identity_verified_from_request(latest)
        if user.is_verified != expected_verified:
            sync_user_verification_state(db, user_id, commit=False)
            updated += 1

    if updated:
        db.commit()
    return updated
