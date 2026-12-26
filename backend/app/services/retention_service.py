"""
30-day soft-delete, recovery, and permanent auto-purge service for Users and Listings.
"""
from datetime import datetime, timedelta
from typing import Optional
from fastapi import HTTPException
from sqlalchemy import text
from sqlmodel import Session, select

from app.models.audit import AuditLog
from app.models.listing import Listing
from app.models.user import User

RETENTION_DAYS = 30


def _exec_savepoint(db: Session, sql: str, params: dict) -> None:
    try:
        with db.begin_nested():
            db.exec(text(sql).bindparams(**params))
    except Exception:
        pass


def soft_delete_user(db: Session, user: User, admin_id: int) -> dict:
    """Soft-delete a user and all their non-deleted listings (recoverable for 30 days)."""
    now = datetime.utcnow()
    user.deleted_at = now
    user.is_active = False
    user.updated_at = now
    db.add(user)

    user_listings = db.exec(
        select(Listing).where(Listing.owner_id == user.id, Listing.deleted_at.is_(None))
    ).all()
    for listing in user_listings:
        listing.status = "deleted"
        listing.deleted_at = now
        listing.updated_at = now
        db.add(listing)

    db.add(
        AuditLog(
            user_id=admin_id,
            action="USER_SOFT_DELETED",
            resource_type="user",
            resource_id=user.id,
            details=f"User #{user.id} ({user.email}) soft-deleted (recoverable for {RETENTION_DAYS} days)",
        )
    )
    db.commit()
    db.refresh(user)
    return {
        "success": True,
        "deleted_user_id": user.id,
        "soft_deleted": True,
        "recoverable_until": (now + timedelta(days=RETENTION_DAYS)).isoformat() + "Z",
    }


def restore_user(db: Session, user: User, admin_id: int) -> User:
    """Recover a soft-deleted user (and their deleted listings) within 30 days."""
    if user.deleted_at is None:
        raise HTTPException(status_code=400, detail="User is not deleted")

    if datetime.utcnow() - user.deleted_at >= timedelta(days=RETENTION_DAYS):
        raise HTTPException(
            status_code=410,
            detail=f"Recovery window ({RETENTION_DAYS} days) has expired for this user",
        )

    now = datetime.utcnow()
    user.deleted_at = None
    user.is_active = True
    user.updated_at = now
    db.add(user)

    deleted_listings = db.exec(
        select(Listing).where(Listing.owner_id == user.id, Listing.status == "deleted")
    ).all()
    for listing in deleted_listings:
        if listing.deleted_at is None or (now - listing.deleted_at) < timedelta(days=RETENTION_DAYS):
            listing.deleted_at = None
            listing.status = "active" if listing.moderation_status == "approved" else "pending"
            listing.updated_at = now
            db.add(listing)

    db.add(
        AuditLog(
            user_id=admin_id,
            action="USER_RESTORED",
            resource_type="user",
            resource_id=user.id,
            details=f"User #{user.id} ({user.email}) restored within {RETENTION_DAYS}-day window",
        )
    )
    db.commit()
    db.refresh(user)
    return user


def soft_delete_listing(db: Session, listing: Listing, admin_id: int) -> Listing:
    """Soft-delete a listing (recoverable for 30 days)."""
    now = datetime.utcnow()
    listing.status = "deleted"
    listing.deleted_at = now
    listing.updated_at = now
    db.add(listing)
    db.add(
        AuditLog(
            user_id=admin_id,
            action="LISTING_SOFT_DELETED",
            resource_type="listing",
            resource_id=listing.id,
            details=f"Listing #{listing.id} ({listing.title_en}) soft-deleted (recoverable for {RETENTION_DAYS} days)",
        )
    )
    db.commit()
    db.refresh(listing)
    return listing


def restore_listing(db: Session, listing: Listing, admin_id: int) -> Listing:
    """Recover a soft-deleted listing within 30 days."""
    if listing.deleted_at is None and listing.status != "deleted":
        raise HTTPException(status_code=400, detail="Listing is not deleted")

    if listing.deleted_at is not None and (datetime.utcnow() - listing.deleted_at) >= timedelta(days=RETENTION_DAYS):
        raise HTTPException(
            status_code=410,
            detail=f"Recovery window ({RETENTION_DAYS} days) has expired for this listing",
        )

    listing.deleted_at = None
    listing.status = "active" if listing.moderation_status == "approved" else "pending"
    listing.updated_at = datetime.utcnow()
    db.add(listing)
    db.add(
        AuditLog(
            user_id=admin_id,
            action="LISTING_RESTORED",
            resource_type="listing",
            resource_id=listing.id,
            details=f"Listing #{listing.id} ({listing.title_en}) restored",
        )
    )
    db.commit()
    db.refresh(listing)
    return listing


def permanently_delete_listing(db: Session, listing: Listing, admin_id: Optional[int] = None) -> dict:
    """Permanently delete a listing and all FK-linked records."""
    lid = listing.id
    title = listing.title_en
    for sql in (
        "DELETE FROM favorite WHERE listing_id = :lid",
        "DELETE FROM interaction WHERE listing_id = :lid",
        "DELETE FROM promotion WHERE listing_id = :lid",
        "DELETE FROM offer WHERE listing_id = :lid",
        "DELETE FROM report WHERE listing_id = :lid",
        "DELETE FROM analytics_event WHERE listing_id = :lid",
        "DELETE FROM businessproduct WHERE listing_id = :lid",
        "DELETE FROM lead WHERE listing_id = :lid",
        "DELETE FROM meeting WHERE listing_id = :lid",
        "DELETE FROM deal WHERE listing_id = :lid",
    ):
        _exec_savepoint(db, sql, {"lid": lid})

    db.delete(listing)
    if admin_id is not None:
        db.add(
            AuditLog(
                user_id=admin_id,
                action="LISTING_PERMANENT_DELETE",
                resource_type="listing",
                resource_id=lid,
                details=f"Listing #{lid} ({title}) permanently deleted",
            )
        )
    db.commit()
    return {"success": True, "deleted_listing_id": lid, "permanent": True}


def permanently_delete_user_cascade(db: Session, user: User, admin_id: Optional[int] = None) -> dict:
    """Permanently delete a user and all FK-linked data (cascade)."""
    user_id = user.id
    user_email = user.email

    for sql in (
        "DELETE FROM auditlog WHERE user_id = :uid",
        "DELETE FROM notification WHERE user_id = :uid",
        "DELETE FROM userdevicelink WHERE user_id = :uid",
        "DELETE FROM emaillog WHERE user_id = :uid",
        "DELETE FROM favorite WHERE user_id = :uid",
        "DELETE FROM message WHERE sender_id = :uid OR receiver_id = :uid",
        "DELETE FROM interaction WHERE buyer_id = :uid",
        "DELETE FROM follow WHERE follower_id = :uid OR followed_id = :uid",
        "DELETE FROM offer WHERE buyer_id = :uid OR seller_id = :uid",
        "DELETE FROM mobiletransaction WHERE user_id = :uid",
        "DELETE FROM kaalayheedhepin WHERE owner_id = :uid",
        "DELETE FROM supportticket WHERE user_id = :uid",
        "DELETE FROM verificationrequest WHERE user_id = :uid",
        "DELETE FROM identity_verification WHERE seller_id = :uid",
        "DELETE FROM riskhistory WHERE user_id = :uid",
        "DELETE FROM rating WHERE rater_id = :uid OR rated_user_id = :uid",
        "DELETE FROM report WHERE reporter_id = :uid OR reported_user_id = :uid",
        "DELETE FROM feedback WHERE author_id = :uid OR target_user_id = :uid",
        "DELETE FROM meeting WHERE buyer_id = :uid OR seller_id = :uid",
        "DELETE FROM deal WHERE buyer_id = :uid OR seller_id = :uid",
        "DELETE FROM delivery WHERE seller_id = :uid OR buyer_id = :uid",
        "DELETE FROM transaction WHERE wallet_id IN (SELECT id FROM wallet WHERE user_id = :uid)",
        "DELETE FROM wallet WHERE user_id = :uid",
        "UPDATE voucher SET redeemed_by_id = NULL WHERE redeemed_by_id = :uid",
        "DELETE FROM promotion WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM interaction WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM review WHERE product_id IN (SELECT id FROM listing WHERE owner_id = :uid) OR seller_id = :uid OR buyer_id = :uid",
        "DELETE FROM cartitem WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM orderitem WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM price_alert WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM item_view WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM click_event WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM report WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM analytics_event WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM message WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM offer WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM meeting WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM deal WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM lead WHERE product_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM sale_attribution WHERE product_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM favorite WHERE listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM businesstask WHERE business_id IN (SELECT id FROM business WHERE owner_id = :uid) OR assigned_to IN (SELECT id FROM employee WHERE user_id = :uid)",
        "DELETE FROM teammessage WHERE business_id IN (SELECT id FROM business WHERE owner_id = :uid) OR sender_id = :uid",
        "DELETE FROM businessmessage WHERE business_id IN (SELECT id FROM business WHERE owner_id = :uid) OR customer_id = :uid OR sender_id = :uid",
        'DELETE FROM "order" WHERE business_id IN (SELECT id FROM business WHERE owner_id = :uid) OR customer_id = :uid OR employee_id IN (SELECT id FROM employee WHERE user_id = :uid)',
        "DELETE FROM businesscustomer WHERE business_id IN (SELECT id FROM business WHERE owner_id = :uid) OR user_id = :uid",
        "DELETE FROM businessproduct WHERE business_id IN (SELECT id FROM business WHERE owner_id = :uid) OR listing_id IN (SELECT id FROM listing WHERE owner_id = :uid)",
        "DELETE FROM employee WHERE business_id IN (SELECT id FROM business WHERE owner_id = :uid) OR user_id = :uid",
        "DELETE FROM listing WHERE owner_id = :uid",
        "DELETE FROM business WHERE owner_id = :uid",
        "DELETE FROM cartitem WHERE cart_id IN (SELECT id FROM cart WHERE user_id = :uid)",
        "DELETE FROM cart WHERE user_id = :uid",
        "DELETE FROM campaign_send_log WHERE user_id = :uid OR shop_id = :uid",
        "DELETE FROM email_unsubscribe_log WHERE user_id = :uid",
        "DELETE FROM user_email_preferences WHERE user_id = :uid",
        "DELETE FROM user_marketing_profile WHERE user_id = :uid",
        "DELETE FROM attribution_notification_preference WHERE user_id = :uid",
        "DELETE FROM sale_attribution_audit WHERE actor_id = :uid OR attribution_id IN (SELECT id FROM sale_attribution WHERE seller_id = :uid OR buyer_id = :uid)",
        "DELETE FROM fraud_flag WHERE seller_id = :uid OR buyer_id = :uid OR reviewed_by = :uid",
        "DELETE FROM sale_attribution WHERE seller_id = :uid OR buyer_id = :uid",
        "DELETE FROM lead WHERE seller_id = :uid OR buyer_id = :uid",
        "DELETE FROM conversation_message WHERE sender_id = :uid",
        "DELETE FROM conversation WHERE seller_id = :uid OR customer_id = :uid",
        "DELETE FROM checkout_receipt WHERE buyer_id = :uid OR seller_id = :uid",
        "DELETE FROM notification_preferences WHERE user_id = :uid",
        "DELETE FROM saved_search WHERE user_id = :uid",
        "DELETE FROM saved_address WHERE user_id = :uid",
        "DELETE FROM price_alert WHERE user_id = :uid",
        "DELETE FROM delivery_zone WHERE seller_id = :uid",
        "DELETE FROM seller_report WHERE seller_id = :uid",
        "DELETE FROM user_report WHERE reporter_id = :uid",
        "DELETE FROM conversion_funnel WHERE user_id = :uid",
        "DELETE FROM analytics_event WHERE user_id = :uid",
        "DELETE FROM user_session WHERE user_id = :uid",
    ):
        _exec_savepoint(db, sql, {"uid": user_id})

    # Catch-all for any remaining PostgreSQL FK constraints referencing "listing" or "user"
    # (e.g., marketing, analytics, subscription, or newly added tables).
    try:
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            listing_fk_rows = db.exec(
                text(
                    """
                    SELECT c.relname AS table_name, a.attname AS column_name, a.attnotnull AS is_not_null
                    FROM pg_constraint con
                    JOIN pg_class c ON c.oid = con.conrelid
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = ANY(con.conkey)
                    WHERE con.contype = 'f'
                      AND n.nspname = 'public'
                      AND con.confrelid = 'listing'::regclass
                    """
                )
            ).all()
            for table_name, column_name, is_not_null in listing_fk_rows:
                tbl = f'"{table_name}"'
                col = f'"{column_name}"'
                if not is_not_null:
                    _exec_savepoint(
                        db,
                        f"UPDATE {tbl} SET {col} = NULL WHERE {col} IN (SELECT id FROM listing WHERE owner_id = :uid)",
                        {"uid": user_id},
                    )
                else:
                    _exec_savepoint(
                        db,
                        f"DELETE FROM {tbl} WHERE {col} IN (SELECT id FROM listing WHERE owner_id = :uid)",
                        {"uid": user_id},
                    )
            _exec_savepoint(db, "DELETE FROM listing WHERE owner_id = :uid", {"uid": user_id})

            fk_rows = db.exec(
                text(
                    """
                    SELECT c.relname AS table_name, a.attname AS column_name, a.attnotnull AS is_not_null
                    FROM pg_constraint con
                    JOIN pg_class c ON c.oid = con.conrelid
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = ANY(con.conkey)
                    WHERE con.contype = 'f'
                      AND n.nspname = 'public'
                      AND con.confrelid = '"user"'::regclass
                    """
                )
            ).all()
            for table_name, column_name, is_not_null in fk_rows:
                tbl = f'"{table_name}"'
                col = f'"{column_name}"'
                if not is_not_null:
                    _exec_savepoint(db, f"UPDATE {tbl} SET {col} = NULL WHERE {col} = :uid", {"uid": user_id})
                else:
                    _exec_savepoint(db, f"DELETE FROM {tbl} WHERE {col} = :uid", {"uid": user_id})
    except Exception:
        pass

    # Delete via SQL instead of db.delete(user) so SQLAlchemy doesn't lazy-load
    # optional/unmigrated relationship tables like `cart` during presort_deletes.
    db.exec(text('DELETE FROM "user" WHERE id = :uid').bindparams(uid=user_id))
    try:
        db.expunge(user)
    except Exception:
        pass
    if admin_id is not None:
        db.add(
            AuditLog(
                user_id=admin_id,
                action="USER_DELETE",
                resource_type="user",
                resource_id=user_id,
                details=f"User #{user_id} ({user_email}) permanently deleted",
            )
        )
    db.commit()
    return {"success": True, "deleted_user_id": user_id, "permanent": True}


def purge_expired_deleted_records(db: Session) -> dict:
    """
    Permanently delete any listings and users whose deleted_at timestamp
    is older than RETENTION_DAYS (30 days).
    """
    cutoff = datetime.utcnow() - timedelta(days=RETENTION_DAYS)

    expired_listings = db.exec(
        select(Listing).where(Listing.deleted_at.isnot(None), Listing.deleted_at <= cutoff)
    ).all()
    purged_listings = 0
    for listing in expired_listings:
        permanently_delete_listing(db, listing)
        purged_listings += 1

    expired_users = db.exec(
        select(User).where(User.deleted_at.isnot(None), User.deleted_at <= cutoff)
    ).all()
    purged_users = 0
    for user in expired_users:
        permanently_delete_user_cascade(db, user)
        purged_users += 1

    return {"purged_listings": purged_listings, "purged_users": purged_users}
