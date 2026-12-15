"""
Automated tests for Account Verification Consistency and Backend Publishing Enforcement.
Covers: NOT_SUBMITTED, PENDING, APPROVED, REJECTED/DENIED, FAILED, email verification separation,
self-verification prevention, auto-verify restriction, re-verification after approval,
stale record reconciliation, and backend listing publishing enforcement.
"""
import os
import sys
from pathlib import Path

# Ensure backend/ is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    import pytest
except ImportError:  # pragma: no cover
    pytest = None
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401 - register all SQLModel tables
import app.models.checkout_receipt  # noqa: F401
from app.api import deps
from app.api.api_v1.endpoints import users as users_endpoint
from app.api.api_v1.endpoints import verifications as verifications_endpoint
from app.api.api_v1.endpoints import listings as listings_endpoint
from app.api.api_v1.endpoints import subscriptions as subscriptions_endpoint

app = FastAPI()
app.include_router(users_endpoint.router, prefix="/api/v1/users")
app.include_router(verifications_endpoint.router, prefix="/api/v1/verifications")
app.include_router(listings_endpoint.router, prefix="/api/v1/listings")
app.include_router(subscriptions_endpoint.router, prefix="/api/v1")
from app.models.user import User, UserUpdate, UserVerifiedLevel
from app.models.verification import VerificationRequest, VerificationStatus
from app.models.subscription_features import IdentityVerification
from app.models.business import Business
from app.models.listing import Listing
from app.crud import crud_user
from app.services.subscription_service import subscription_service
from app.services.verification_sync import (
    can_user_publish_listing,
    get_effective_verification_status,
    is_identity_verified_from_request,
    reconcile_stale_verifications,
    sync_user_verification_state,
)


if pytest is not None:
    @pytest.fixture(name="session")
    def session_fixture():
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(engine)
        with Session(engine) as session:
            yield session


def _make_user(
    session: Session,
    *,
    email: str,
    phone: str = "+254712345678",
    is_verified: bool = False,
    email_verified: bool = True,
    phone_verified: bool = True,
    verified_level: UserVerifiedLevel = UserVerifiedLevel.tier1,
    is_admin: bool = False,
) -> User:
    user = User(
        email=email,
        full_name="Test User",
        phone=phone,
        is_active=True,
        is_verified=is_verified,
        email_verified=email_verified,
        phone_verified=phone_verified,
        verified_level=verified_level,
        is_admin=is_admin,
        hashed_password="hashed",
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def test_email_verification_does_not_grant_identity_verified_badge(session: Session):
    user = _make_user(
        session,
        email="emailonly@example.com",
        email_verified=False,
        phone_verified=False,
        verified_level=UserVerifiedLevel.guest,
    )
    crud_user.verify_user(session, user)
    session.refresh(user)
    assert user.email_verified is True
    assert user.is_verified is False
    assert user.verified_level == UserVerifiedLevel.tier1
    assert get_effective_verification_status(session, user) == "not_submitted"


def test_user_update_cannot_self_verify(session: Session):
    user = _make_user(session, email="selfverify@example.com", is_verified=False)
    # UserUpdate schema no longer accepts is_verified, and crud_user.update_user strips it
    update_payload = UserUpdate.model_validate({"full_name": "Updated Name", "is_verified": True})
    assert not hasattr(update_payload, "is_verified")
    crud_user.update_user(session, db_obj=user, user_in=update_payload)
    session.refresh(user)
    assert user.full_name == "Updated Name"
    assert user.is_verified is False


def test_not_submitted_has_no_badge_but_can_publish_if_contact_verified(session: Session):
    user = _make_user(
        session,
        email="notsubmitted@example.com",
        is_verified=False,
        phone_verified=True,
        verified_level=UserVerifiedLevel.tier1,
    )
    assert get_effective_verification_status(session, user) == "not_submitted"
    can_publish, reason = can_user_publish_listing(session, user)
    assert can_publish is True, f"Expected NOT_SUBMITTED with verified contact to publish, got: {reason}"


def test_every_verification_state_and_reverification_after_approval(session: Session):
    user = _make_user(
        session,
        email="lifecycle@example.com",
        is_verified=False,
        verified_level=UserVerifiedLevel.tier1,
    )
    # Create linked IdentityVerification, Business, and Seller records
    iv = IdentityVerification(
        seller_id=user.id,
        id_type="national_id",
        id_number="12345678",
        status="pending",
    )
    biz = Business(
        owner_id=user.id,
        name="Lifecycle Shop",
        slug="lifecycle-shop",
        category="General",
        is_verified=False,
    )
    session.add(iv)
    session.add(biz)
    session.commit()

    # 1. PENDING
    req1 = VerificationRequest(
        user_id=user.id,
        document_type="national_id",
        id_number="12345678",
        tier="tier2",
        status=VerificationStatus.PENDING,
        auto_verification_status="manual_review",
    )
    session.add(req1)
    session.commit()
    sync_user_verification_state(session, user.id, commit=True)
    session.refresh(user)
    session.refresh(iv)
    session.refresh(biz)

    assert user.is_verified is False
    assert get_effective_verification_status(session, user) == "pending"
    assert iv.status == "pending"
    assert biz.is_verified is False
    assert can_user_publish_listing(session, user)[0] is False

    # 2. APPROVED
    req1.status = VerificationStatus.APPROVED
    session.add(req1)
    session.commit()
    sync_user_verification_state(session, user.id, commit=True)
    session.refresh(user)
    session.refresh(iv)
    session.refresh(biz)

    assert user.is_verified is True
    assert user.verified_level == UserVerifiedLevel.tier2
    assert get_effective_verification_status(session, user) == "approved"
    assert iv.status == "approved"
    assert biz.is_verified is True
    assert can_user_publish_listing(session, user)[0] is True

    # 3. RE-VERIFICATION (new PENDING request after previous approval)
    req2 = VerificationRequest(
        user_id=user.id,
        document_type="passport",
        id_number="P999999",
        tier="premium",
        status=VerificationStatus.PENDING,
        auto_verification_status="manual_review",
    )
    session.add(req2)
    session.commit()
    sync_user_verification_state(session, user.id, commit=True)
    session.refresh(user)
    session.refresh(iv)
    session.refresh(biz)

    assert user.is_verified is False
    assert user.verified_level == UserVerifiedLevel.tier1
    assert get_effective_verification_status(session, user) == "pending"
    assert iv.status == "pending"
    assert biz.is_verified is False
    assert can_user_publish_listing(session, user)[0] is False

    # 4. REJECTED / DENIED
    req2.status = VerificationStatus.REJECTED
    req2.notes = "Blurry ID document"
    session.add(req2)
    session.commit()
    sync_user_verification_state(session, user.id, commit=True)
    session.refresh(user)
    session.refresh(iv)
    session.refresh(biz)

    assert user.is_verified is False
    assert user.verified_level == UserVerifiedLevel.tier1
    assert get_effective_verification_status(session, user) == "rejected"
    assert iv.status == "rejected"
    assert biz.is_verified is False
    assert can_user_publish_listing(session, user)[0] is False

    # 5. FAILED (auto_verification_status == 'failed', even if status is pending or approved)
    req3 = VerificationRequest(
        user_id=user.id,
        document_type="national_id",
        id_number="12345678",
        tier="tier2",
        status=VerificationStatus.APPROVED,
        auto_verification_status="failed",
    )
    session.add(req3)
    session.commit()
    sync_user_verification_state(session, user.id, commit=True)
    session.refresh(user)

    assert is_identity_verified_from_request(req3) is False
    assert user.is_verified is False
    assert get_effective_verification_status(session, user) == "failed"
    assert can_user_publish_listing(session, user)[0] is False


def test_auto_verify_does_not_verify_rejected_or_unverified_sellers_with_listings(session: Session):
    user = _make_user(
        session,
        email="shopowner@example.com",
        is_verified=True,  # stale flag
        verified_level=UserVerifiedLevel.tier2,
    )
    listing = Listing(
        owner_id=user.id,
        title_en="Existing Item",
        description_en="Item description",
        price=1000.0,
        currency="KES",
        condition="new",
        category_id=1,
        location="Nairobi",
        status="active",
    )
    rejected_req = VerificationRequest(
        user_id=user.id,
        document_type="national_id",
        status=VerificationStatus.REJECTED,
        notes="Denied",
    )
    session.add(listing)
    session.add(rejected_req)
    session.commit()

    result = subscription_service.auto_verify_existing_sellers(user.id, session)
    session.refresh(user)
    assert result["auto_verified"] is False
    assert user.is_verified is False


def test_reconcile_stale_verifications_fixes_inconsistent_records(session: Session):
    user_stale = _make_user(
        session,
        email="stale@example.com",
        is_verified=True,
        verified_level=UserVerifiedLevel.tier2,
    )
    session.add(
        VerificationRequest(
            user_id=user_stale.id,
            document_type="national_id",
            status=VerificationStatus.REJECTED,
            notes="Denied previously",
        )
    )
    session.commit()

    fixed_count = reconcile_stale_verifications(session)
    session.refresh(user_stale)
    assert fixed_count == 1
    assert user_stale.is_verified is False
    assert user_stale.verified_level == UserVerifiedLevel.tier1


def test_api_endpoints_enforce_verification_and_sync_admin_decisions(session: Session):
    admin = _make_user(
        session,
        email="admin@suqafuran.com",
        phone="+254700000001",
        is_verified=True,
        is_admin=True,
        verified_level=UserVerifiedLevel.premium,
    )
    seller = _make_user(
        session,
        email="seller_api@example.com",
        phone="+254700000002",
        is_verified=True,  # simulate stale is_verified=True despite rejected request
        verified_level=UserVerifiedLevel.tier2,
    )
    req = VerificationRequest(
        user_id=seller.id,
        document_type="national_id",
        id_number="99887766",
        tier="tier2",
        status=VerificationStatus.PENDING,
    )
    session.add(req)
    session.commit()
    session.refresh(req)

    current_actor = {"user": seller}

    def override_get_db():
        yield session

    def override_get_current_active_user():
        return current_actor["user"]

    def override_get_current_active_superuser():
        return admin

    app.dependency_overrides[deps.get_db] = override_get_db
    app.dependency_overrides[deps.get_current_active_user] = override_get_current_active_user
    app.dependency_overrides[deps.get_current_active_superuser] = override_get_current_active_superuser

    try:
        client = TestClient(app)

        # 1. GET /users/me reconciles stale is_verified=True when latest request is PENDING
        me_res = client.get("/api/v1/users/me")
        assert me_res.status_code == 200
        assert me_res.json()["is_verified"] is False
        assert me_res.json()["verification_status"] == "pending"

        # 2. POST /listings/ blocks PENDING seller on backend (403)
        post_res = client.post(
            "/api/v1/listings/",
            json={
                "title_en": "Blocked Pending Item",
                "description_en": "Should not publish",
                "price": 500,
                "currency": "KES",
                "condition": "new",
                "category_id": 1,
                "location": "Nairobi",
            },
        )
        assert post_res.status_code == 403

        # 3. Admin approves -> GET /users/me immediately reflects verified=True
        approve_res = client.patch(
            f"/api/v1/verifications/{req.id}",
            json={"status": "approved"},
        )
        assert approve_res.status_code == 200
        me_after_approve = client.get("/api/v1/users/me")
        assert me_after_approve.status_code == 200
        assert me_after_approve.json()["is_verified"] is True
        assert me_after_approve.json()["verification_status"] == "approved"

        # 4. Admin rejects -> GET /users/me immediately reflects is_verified=False & rejected
        reject_res = client.patch(
            f"/api/v1/verifications/{req.id}",
            json={"status": "rejected", "notes": "Document mismatch"},
        )
        assert reject_res.status_code == 200
        me_after_reject = client.get("/api/v1/users/me")
        assert me_after_reject.status_code == 200
        assert me_after_reject.json()["is_verified"] is False
        assert me_after_reject.json()["verification_status"] == "rejected"

        # 5. Rejected seller cannot publish listings
        post_rejected = client.post(
            "/api/v1/listings/",
            json={
                "title_en": "Blocked Rejected Item",
                "description_en": "Should not publish",
                "price": 500,
                "currency": "KES",
                "condition": "new",
                "category_id": 1,
                "location": "Nairobi",
            },
        )
        assert post_rejected.status_code == 403

        # 6. Admin reverify after approval -> resets to pending & is_verified=False
        client.patch(f"/api/v1/verifications/{req.id}", json={"status": "approved"})
        reverify_res = client.post(f"/api/v1/verifications/{req.id}/reverify")
        assert reverify_res.status_code == 200
        me_after_reverify = client.get("/api/v1/users/me")
        assert me_after_reverify.json()["is_verified"] is False
        assert me_after_reverify.json()["verification_status"] == "pending"
    finally:
        app.dependency_overrides.clear()


if __name__ == "__main__":
    test_fns = [
        fn for name, fn in list(globals().items())
        if name.startswith("test_") and callable(fn)
    ]
    for fn in test_fns:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(engine)
        with Session(engine) as s:
            fn(s)
        print(f"PASS: {fn.__name__}")
    print(f"All {len(test_fns)} verification consistency tests passed!")
