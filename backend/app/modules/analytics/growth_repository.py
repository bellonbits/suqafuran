"""Authoritative Marketing Dash & Business Growth Analytics repository.

All metrics are computed strictly from verified PostgreSQL records (User, SellerProfile,
Listing, Order, MobileTransaction, Message, AnalyticsSession, AnalyticsEvent,
AnalyticsSearchLog, AnalyticsMarketingCampaign, AnalyticsCampaignSpend).
Missing spend or unconfigured external integrations (e.g., WhatsApp Business API)
return explicit None / unavailable flags rather than fabricated zeros.
"""

from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlmodel import Session, select

from app.modules.analytics.models import (
    AnalyticsAuditLog,
    AnalyticsCampaignSpend,
    AnalyticsMarketingCampaign,
)

EAT_TZ = ZoneInfo("Africa/Nairobi")


def _utc_bounds(days: int, start_dt: Optional[datetime] = None, end_dt: Optional[datetime] = None) -> tuple[datetime, datetime]:
    end = end_dt or datetime.now(timezone.utc)
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    start = start_dt or (end - timedelta(days=max(1, days)))
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return start, end


def _safe_rate(num: float, den: float, pct: bool = True) -> Optional[float]:
    if not den or den <= 0:
        return None
    val = num / den
    return round(val * 100.0 if pct else val, 2)


def _safe_cost(spend: Optional[float], count: int) -> Optional[float]:
    if spend is None or count <= 0:
        return None
    return round(spend / float(count), 2)


def _to_dt(val: Any) -> Optional[datetime]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.replace(tzinfo=timezone.utc) if val.tzinfo is None else val
    if isinstance(val, str):
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
        except ValueError:
            return None
    return None


def record_audit_access(
    db: Session,
    *,
    admin_user_id: int,
    action: str,
    resource: str,
    target_id: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> None:
    """Persist an audit trail entry whenever an admin views identifiable customer/seller PII."""
    try:
        db.add(
            AnalyticsAuditLog(
                admin_user_id=admin_user_id,
                action=action[:64],
                resource=resource[:120],
                target_id=str(target_id)[:120] if target_id is not None else None,
                ip_address=ip_address[:64] if ip_address else None,
            )
        )
        db.commit()
    except Exception:
        db.rollback()


def upsert_marketing_campaign(db: Session, payload: Dict[str, Any]) -> AnalyticsMarketingCampaign:
    cid = str(payload["campaign_id"]).strip()[:120]
    existing = db.get(AnalyticsMarketingCampaign, cid)
    now = datetime.now(timezone.utc)
    if existing is None:
        obj = AnalyticsMarketingCampaign(
            campaign_id=cid,
            name=str(payload["name"]).strip()[:200],
            objective=payload.get("objective"),
            owner_name=payload.get("owner_name"),
            channel=str(payload.get("channel") or "paid_social")[:48],
            start_date=payload.get("start_date"),
            end_date=payload.get("end_date"),
            budget=payload.get("budget"),
            currency=str(payload.get("currency") or "KES")[:8],
            target_audience=payload.get("target_audience"),
            target_registrations=payload.get("target_registrations"),
            target_activated_sellers=payload.get("target_activated_sellers"),
            status=str(payload.get("status") or "active")[:24],
            created_at=now,
            updated_at=now,
        )
        db.add(obj)
        db.commit()
        db.refresh(obj)
        return obj

    for field in (
        "name",
        "objective",
        "owner_name",
        "channel",
        "start_date",
        "end_date",
        "budget",
        "currency",
        "target_audience",
        "target_registrations",
        "target_activated_sellers",
        "status",
    ):
        if field in payload and payload[field] is not None:
            setattr(existing, field, payload[field])
    existing.updated_at = now
    db.add(existing)
    db.commit()
    db.refresh(existing)
    return existing


def import_campaign_spend(
    db: Session,
    *,
    campaign_id: str,
    spend_date: date,
    amount: float,
    currency: str = "KES",
    source_type: str = "manual_import",
    notes: Optional[str] = None,
    imported_by_user_id: Optional[int] = None,
) -> AnalyticsCampaignSpend:
    if amount < 0:
        raise ValueError("Spend amount cannot be negative")
    campaign = db.get(AnalyticsMarketingCampaign, campaign_id)
    if campaign is None:
        raise ValueError(f"Unknown campaign_id: {campaign_id}")
    row = AnalyticsCampaignSpend(
        campaign_id=campaign_id,
        spend_date=spend_date,
        amount=float(amount),
        currency=currency[:8],
        source_type=source_type[:32],
        notes=notes[:300] if notes else None,
        imported_by_user_id=imported_by_user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def get_marketing_attribution_summary(
    db: Session,
    *,
    days: int = 30,
    start_dt: Optional[datetime] = None,
    end_dt: Optional[datetime] = None,
    campaign_id: Optional[str] = None,
) -> Dict[str, Any]:
    """First-touch / last-touch attribution, registrations, seller activation, and ROAS."""
    start, end = _utc_bounds(days, start_dt, end_dt)
    params: Dict[str, Any] = {"start": start, "end": end}
    camp_filter = ""
    if campaign_id:
        camp_filter = " AND COALESCE(s.campaign_id, s.utm_campaign) = :cid"
        params["cid"] = campaign_id

    source_sql = text(
        f"""
        WITH clean_sessions AS (
            SELECT
                s.session_id,
                s.anonymous_id,
                s.user_id,
                s.traffic_channel,
                COALESCE(NULLIF(s.first_touch_source, ''), NULLIF(s.utm_source, ''), s.traffic_channel, 'direct') AS first_source,
                COALESCE(NULLIF(s.last_touch_source, ''), NULLIF(s.utm_source, ''), s.traffic_channel, 'direct') AS last_source,
                COALESCE(s.utm_source, '(none)') AS utm_source,
                COALESCE(s.utm_medium, '(none)') AS utm_medium,
                COALESCE(s.utm_campaign, '(none)') AS utm_campaign,
                COALESCE(s.campaign_id, s.utm_campaign) AS effective_campaign_id
            FROM analytics_session s
            WHERE s.started_at >= :start AND s.started_at <= :end
              AND s.is_test = FALSE AND s.is_bot = FALSE AND s.is_suspicious = FALSE
              {camp_filter}
        ),
        activated_sellers AS (
            SELECT DISTINCT l.owner_id AS user_id
            FROM listing l
            JOIN "user" u ON u.id = l.owner_id
            LEFT JOIN sellerprofile sp ON sp.seller_id = u.id
            WHERE l.approval_status = 'approved' AND l.status = 'active'
              AND (u.is_agent = TRUE OR sp.id IS NOT NULL)
              AND COALESCE(NULLIF(TRIM(u.business_name), ''), NULLIF(TRIM(sp.shop_name), '')) IS NOT NULL
        ),
        buyer_orders AS (
            SELECT
                o.customer_id AS user_id,
                COUNT(*) AS order_count,
                COALESCE(SUM(o.total_amount), 0) AS revenue_kes
            FROM "order" o
            WHERE o.created_at >= :start AND o.created_at <= :end
              AND o.status NOT IN ('cancelled', 'refunded')
            GROUP BY o.customer_id
        )
        SELECT
            cs.first_source,
            cs.traffic_channel,
            COUNT(DISTINCT cs.anonymous_id) AS visitors,
            COUNT(DISTINCT cs.session_id) AS sessions,
            COUNT(DISTINCT CASE WHEN cs.user_id IS NOT NULL AND u.created_at >= :start AND u.created_at <= :end THEN cs.user_id END) AS registrations,
            COUNT(DISTINCT CASE WHEN cs.user_id IS NOT NULL AND u.created_at >= :start AND u.created_at <= :end AND u.is_agent = FALSE THEN cs.user_id END) AS buyer_registrations,
            COUNT(DISTINCT CASE WHEN cs.user_id IS NOT NULL AND u.created_at >= :start AND u.created_at <= :end AND (u.is_agent = TRUE OR sp.id IS NOT NULL) THEN cs.user_id END) AS seller_registrations,
            COUNT(DISTINCT CASE WHEN act.user_id IS NOT NULL THEN cs.user_id END) AS activated_sellers,
            COUNT(DISTINCT CASE WHEN bo.user_id IS NOT NULL THEN cs.user_id END) AS converting_buyers,
            COALESCE(SUM(DISTINCT bo.order_count), 0) AS attributed_orders,
            COALESCE(SUM(DISTINCT bo.revenue_kes), 0) AS attributed_revenue_kes
        FROM clean_sessions cs
        LEFT JOIN "user" u ON u.id = cs.user_id
        LEFT JOIN sellerprofile sp ON sp.seller_id = u.id
        LEFT JOIN activated_sellers act ON act.user_id = cs.user_id
        LEFT JOIN buyer_orders bo ON bo.user_id = cs.user_id
        GROUP BY cs.first_source, cs.traffic_channel
        ORDER BY visitors DESC
        """
    )
    by_source = [dict(r._mapping) for r in db.execute(source_sql, params).fetchall()]

    # Campaign-level table joined with spend
    campaigns = db.exec(select(AnalyticsMarketingCampaign)).all()
    spend_rows = db.exec(
        select(AnalyticsCampaignSpend).where(
            AnalyticsCampaignSpend.spend_date >= start.astimezone(EAT_TZ).date(),
            AnalyticsCampaignSpend.spend_date <= end.astimezone(EAT_TZ).date(),
        )
    ).all()
    spend_by_cid: Dict[str, float] = {}
    spend_sources_by_cid: Dict[str, set] = {}
    for sp in spend_rows:
        spend_by_cid[sp.campaign_id] = spend_by_cid.get(sp.campaign_id, 0.0) + float(sp.amount or 0.0)
        spend_sources_by_cid.setdefault(sp.campaign_id, set()).add(sp.source_type)

    camp_sql = text(
        """
        WITH sess AS (
            SELECT
                COALESCE(NULLIF(s.campaign_id, ''), NULLIF(s.utm_campaign, '')) AS cid,
                s.anonymous_id,
                s.user_id
            FROM analytics_session s
            WHERE s.started_at >= :start AND s.started_at <= :end
              AND s.is_test = FALSE AND s.is_bot = FALSE AND s.is_suspicious = FALSE
              AND COALESCE(NULLIF(s.campaign_id, ''), NULLIF(s.utm_campaign, '')) IS NOT NULL
        ),
        act AS (
            SELECT DISTINCT l.owner_id AS user_id
            FROM listing l
            JOIN "user" u ON u.id = l.owner_id
            LEFT JOIN sellerprofile sp ON sp.seller_id = u.id
            WHERE l.approval_status = 'approved' AND l.status = 'active'
              AND (u.is_agent = TRUE OR sp.id IS NOT NULL)
              AND COALESCE(NULLIF(TRIM(u.business_name), ''), NULLIF(TRIM(sp.shop_name), '')) IS NOT NULL
        ),
        ord AS (
            SELECT o.customer_id AS user_id, COUNT(*) AS tx_cnt, COALESCE(SUM(o.total_amount), 0) AS rev
            FROM "order" o
            WHERE o.created_at >= :start AND o.created_at <= :end
              AND o.status NOT IN ('cancelled', 'refunded')
            GROUP BY o.customer_id
        )
        SELECT
            sess.cid,
            COUNT(DISTINCT sess.anonymous_id) AS visitors,
            COUNT(DISTINCT CASE WHEN u.id IS NOT NULL AND u.created_at >= :start AND u.created_at <= :end THEN u.id END) AS registrations,
            COUNT(DISTINCT CASE WHEN u.id IS NOT NULL AND u.created_at >= :start AND u.created_at <= :end AND u.is_agent = FALSE THEN u.id END) AS buyer_registrations,
            COUNT(DISTINCT CASE WHEN u.id IS NOT NULL AND u.created_at >= :start AND u.created_at <= :end AND (u.is_agent = TRUE OR sp.id IS NOT NULL) THEN u.id END) AS seller_registrations,
            COUNT(DISTINCT CASE WHEN act.user_id IS NOT NULL THEN sess.user_id END) AS activated_sellers,
            COUNT(DISTINCT CASE WHEN ord.user_id IS NOT NULL THEN sess.user_id END) AS first_time_buyers,
            COALESCE(SUM(ord.tx_cnt), 0) AS transactions,
            COALESCE(SUM(ord.rev), 0) AS revenue_kes
        FROM sess
        LEFT JOIN "user" u ON u.id = sess.user_id
        LEFT JOIN sellerprofile sp ON sp.seller_id = u.id
        LEFT JOIN act ON act.user_id = sess.user_id
        LEFT JOIN ord ON ord.user_id = sess.user_id
        GROUP BY sess.cid
        """
    )
    perf_by_cid = {r._mapping["cid"]: dict(r._mapping) for r in db.execute(camp_sql, {"start": start, "end": end}).fetchall()}

    all_cids = set(perf_by_cid.keys()) | {c.campaign_id for c in campaigns} | set(spend_by_cid.keys())
    camp_meta = {c.campaign_id: c for c in campaigns}

    campaign_rows: List[Dict[str, Any]] = []
    total_spend: Optional[float] = 0.0 if spend_rows else None
    total_visitors = sum(int(r["visitors"] or 0) for r in by_source)
    total_regs = sum(int(r["registrations"] or 0) for r in by_source)
    total_buyer_regs = sum(int(r["buyer_registrations"] or 0) for r in by_source)
    total_seller_regs = sum(int(r["seller_registrations"] or 0) for r in by_source)
    total_act_sellers = sum(int(r["activated_sellers"] or 0) for r in by_source)
    total_ft_buyers = sum(int(r["converting_buyers"] or 0) for r in by_source)
    total_tx = sum(int(r["attributed_orders"] or 0) for r in by_source)
    total_rev = round(sum(float(r["attributed_revenue_kes"] or 0.0) for r in by_source), 2)

    for cid in sorted(all_cids):
        if campaign_id and cid != campaign_id:
            continue
        meta = camp_meta.get(cid)
        perf = perf_by_cid.get(cid, {})
        c_spend = round(spend_by_cid[cid], 2) if cid in spend_by_cid else None
        if c_spend is not None and total_spend is not None:
            total_spend += 0.0  # already summed via spend_rows below
        vis = int(perf.get("visitors") or 0)
        regs = int(perf.get("registrations") or 0)
        b_regs = int(perf.get("buyer_registrations") or 0)
        s_regs = int(perf.get("seller_registrations") or 0)
        act_s = int(perf.get("activated_sellers") or 0)
        ft_b = int(perf.get("first_time_buyers") or 0)
        tx = int(perf.get("transactions") or 0)
        rev = round(float(perf.get("revenue_kes") or 0.0), 2)
        roas = round(rev / c_spend, 2) if (c_spend is not None and c_spend > 0) else None
        t_reg = meta.target_registrations if meta else None
        t_act = meta.target_activated_sellers if meta else None

        campaign_rows.append(
            {
                "campaign_id": cid,
                "name": meta.name if meta else cid,
                "channel": meta.channel if meta else "unregistered",
                "owner_name": meta.owner_name if meta else None,
                "status": meta.status if meta else "unregistered",
                "budget": meta.budget if meta else None,
                "currency": meta.currency if meta else "KES",
                "actual_expenditure": c_spend,
                "spend_available": c_spend is not None,
                "spend_sources": sorted(spend_sources_by_cid.get(cid, set())),
                "visitors": vis,
                "registrations": regs,
                "buyer_registrations": b_regs,
                "seller_registrations": s_regs,
                "activated_sellers": act_s,
                "first_time_buyers": ft_b,
                "transactions": tx,
                "revenue_kes": rev,
                "cost_per_visitor": _safe_cost(c_spend, vis),
                "cost_per_registration": _safe_cost(c_spend, regs),
                "cost_per_buyer_registration": _safe_cost(c_spend, b_regs),
                "cost_per_seller_registration": _safe_cost(c_spend, s_regs),
                "cost_per_activated_seller": _safe_cost(c_spend, act_s),
                "cost_per_first_time_buyer": _safe_cost(c_spend, ft_b),
                "registration_conversion_rate_pct": _safe_rate(regs, vis),
                "seller_activation_rate_pct": _safe_rate(act_s, s_regs),
                "roas": roas,
                "target_registrations": t_reg,
                "registration_target_achievement_pct": _safe_rate(regs, t_reg) if t_reg else None,
                "target_activated_sellers": t_act,
                "activation_target_achievement_pct": _safe_rate(act_s, t_act) if t_act else None,
            }
        )

    if spend_rows:
        total_spend = round(sum(float(sp.amount or 0.0) for sp in spend_rows), 2)

    return {
        "window_days": days,
        "start_utc": start.isoformat(),
        "end_utc": end.isoformat(),
        "spend_available": total_spend is not None,
        "summary": {
            "total_expenditure": total_spend,
            "visitors": total_visitors,
            "registrations": total_regs,
            "buyer_registrations": total_buyer_regs,
            "seller_registrations": total_seller_regs,
            "activated_sellers": total_act_sellers,
            "first_time_buyers": total_ft_buyers,
            "attributed_transactions": total_tx,
            "attributed_revenue_kes": total_rev,
            "cost_per_visitor": _safe_cost(total_spend, total_visitors),
            "cost_per_registration": _safe_cost(total_spend, total_regs),
            "cost_per_buyer_registration": _safe_cost(total_spend, total_buyer_regs),
            "cost_per_seller_registration": _safe_cost(total_spend, total_seller_regs),
            "cost_per_activated_seller": _safe_cost(total_spend, total_act_sellers),
            "cost_per_first_time_buyer": _safe_cost(total_spend, total_ft_buyers),
            "registration_conversion_rate_pct": _safe_rate(total_regs, total_visitors),
            "seller_activation_rate_pct": _safe_rate(total_act_sellers, total_seller_regs),
            "roas": round(total_rev / total_spend, 2) if (total_spend is not None and total_spend > 0) else None,
        },
        "by_source": by_source,
        "campaigns": campaign_rows,
    }


def get_seller_activation_summary(
    db: Session,
    *,
    days: int = 30,
    start_dt: Optional[datetime] = None,
    end_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Authoritative seller lifecycle, activation, product moderation, and enquiry response metrics."""
    start, end = _utc_bounds(days, start_dt, end_dt)
    params = {"start": start, "end": end}

    seller_sql = text(
        """
        WITH sellers AS (
            SELECT
                u.id AS user_id,
                COALESCE(NULLIF(TRIM(u.business_name), ''), NULLIF(TRIM(sp.shop_name), ''), u.full_name, u.email) AS shop_or_name,
                (COALESCE(NULLIF(TRIM(u.business_name), ''), NULLIF(TRIM(sp.shop_name), '')) IS NOT NULL) AS has_shop_profile,
                u.is_active,
                u.is_suspended,
                u.created_at AS registered_at
            FROM "user" u
            LEFT JOIN sellerprofile sp ON sp.seller_id = u.id
            WHERE u.is_agent = TRUE OR sp.id IS NOT NULL
        ),
        listing_stats AS (
            SELECT
                l.owner_id AS user_id,
                COUNT(*) AS total_listings,
                COUNT(*) FILTER (WHERE l.approval_status = 'approved' AND l.status = 'active') AS published_count,
                COUNT(*) FILTER (WHERE l.approval_status = 'pending' AND l.status != 'deleted') AS pending_count,
                COUNT(*) FILTER (WHERE l.approval_status = 'approved' AND l.status != 'deleted') AS approved_count,
                COUNT(*) FILTER (WHERE l.approval_status = 'rejected') AS rejected_count,
                MIN(l.created_at) AS first_submitted_at,
                MIN(COALESCE(l.moderated_at, l.created_at)) FILTER (WHERE l.approval_status = 'approved' AND l.status = 'active') AS first_published_at
            FROM listing l
            GROUP BY l.owner_id
        )
        SELECT
            COUNT(*) AS total_registered_sellers,
            COUNT(*) FILTER (WHERE s.registered_at >= :start AND s.registered_at <= :end) AS new_seller_registrations,
            COUNT(*) FILTER (WHERE s.has_shop_profile) AS completed_shop_profiles,
            COUNT(*) FILTER (WHERE NOT s.has_shop_profile) AS incomplete_shop_profiles,
            COUNT(*) FILTER (WHERE COALESCE(ls.total_listings, 0) > 0) AS sellers_uploaded_products,
            COUNT(*) FILTER (WHERE COALESCE(ls.published_count, 0) = 0) AS sellers_zero_published_products,
            COUNT(*) FILTER (WHERE s.has_shop_profile AND COALESCE(ls.published_count, 0) >= 1) AS activated_sellers,
            COUNT(*) FILTER (WHERE s.is_active = TRUE AND s.is_suspended = FALSE) AS active_sellers,
            COUNT(*) FILTER (WHERE s.is_active = FALSE) AS inactive_sellers,
            COUNT(*) FILTER (WHERE s.is_suspended = TRUE) AS suspended_sellers,
            COALESCE(SUM(ls.pending_count), 0) AS pending_product_approvals,
            COALESCE(SUM(ls.approved_count), 0) AS approved_products,
            COALESCE(SUM(ls.rejected_count), 0) AS rejected_products,
            COALESCE(SUM(ls.published_count), 0) AS published_products
        FROM sellers s
        LEFT JOIN listing_stats ls ON ls.user_id = s.user_id
        """
    )
    row = dict(db.execute(seller_sql, params).fetchone()._mapping)

    # Activation duration (hours from registration to first published product)
    act_time_sql = text(
        """
        SELECT
            u.created_at AS reg_at,
            MIN(COALESCE(l.moderated_at, l.created_at)) AS pub_at
        FROM "user" u
        JOIN listing l ON l.owner_id = u.id
        LEFT JOIN sellerprofile sp ON sp.seller_id = u.id
        WHERE (u.is_agent = TRUE OR sp.id IS NOT NULL)
          AND l.approval_status = 'approved' AND l.status = 'active'
          AND COALESCE(NULLIF(TRIM(u.business_name), ''), NULLIF(TRIM(sp.shop_name), '')) IS NOT NULL
        GROUP BY u.id, u.created_at
        """
    )
    act_hours: List[float] = []
    for r in db.execute(act_time_sql).fetchall():
        reg_at = _to_dt(r._mapping["reg_at"])
        pub_at = _to_dt(r._mapping["pub_at"])
        if reg_at and pub_at:
            diff_h = max(0.0, (pub_at - reg_at).total_seconds() / 3600.0)
            act_hours.append(diff_h)

    # Enquiry & seller response performance from authoritative conversation/message tables
    enq_sql = text(
        """
        WITH seller_ids AS (
            SELECT u.id AS seller_id
            FROM "user" u
            LEFT JOIN sellerprofile sp ON sp.seller_id = u.id
            WHERE u.is_agent = TRUE OR sp.id IS NOT NULL
        ),
        conv_first AS (
            SELECT
                c.id AS conversation_id,
                CASE WHEN c.buyer_id = si.seller_id THEN c.seller_id ELSE c.buyer_id END AS buyer_id,
                si.seller_id,
                MIN(m.created_at) FILTER (WHERE m.sender_id != si.seller_id) AS first_enquiry_at,
                MIN(m.created_at) FILTER (WHERE m.sender_id = si.seller_id) AS first_reply_at
            FROM marketplace_conversation c
            JOIN seller_ids si ON si.seller_id = c.seller_id OR si.seller_id = c.buyer_id
            JOIN message m ON m.conversation_id = c.id
            WHERE m.created_at >= :start AND m.created_at <= :end
            GROUP BY c.id, c.buyer_id, c.seller_id, si.seller_id
            HAVING MIN(m.created_at) FILTER (WHERE m.sender_id != si.seller_id) IS NOT NULL
        )
        SELECT
            COUNT(*) AS total_enquiries,
            COUNT(*) FILTER (WHERE first_reply_at IS NOT NULL AND first_reply_at >= first_enquiry_at) AS answered_enquiries,
            COUNT(*) FILTER (WHERE first_reply_at IS NULL OR first_reply_at < first_enquiry_at) AS unanswered_enquiries,
            COUNT(DISTINCT seller_id) AS sellers_receiving_enquiries,
            COUNT(DISTINCT CASE WHEN first_reply_at IS NOT NULL AND first_reply_at >= first_enquiry_at THEN seller_id END) AS sellers_responding_enquiries
        FROM conv_first
        """
    )
    try:
        enq = dict(db.execute(enq_sql, params).fetchone()._mapping)
    except Exception:
        db.rollback()
        enq = {
            "total_enquiries": 0,
            "answered_enquiries": 0,
            "unanswered_enquiries": 0,
            "sellers_receiving_enquiries": 0,
            "sellers_responding_enquiries": 0,
        }

    resp_times_sql = text(
        """
        WITH seller_ids AS (
            SELECT u.id AS seller_id
            FROM "user" u
            LEFT JOIN sellerprofile sp ON sp.seller_id = u.id
            WHERE u.is_agent = TRUE OR sp.id IS NOT NULL
        ),
        conv_first AS (
            SELECT
                c.id AS conversation_id,
                MIN(m.created_at) FILTER (WHERE m.sender_id != si.seller_id) AS first_enquiry_at,
                MIN(m.created_at) FILTER (WHERE m.sender_id = si.seller_id) AS first_reply_at
            FROM marketplace_conversation c
            JOIN seller_ids si ON si.seller_id = c.seller_id OR si.seller_id = c.buyer_id
            JOIN message m ON m.conversation_id = c.id
            WHERE m.created_at >= :start AND m.created_at <= :end
            GROUP BY c.id, si.seller_id
        )
        SELECT first_enquiry_at, first_reply_at
        FROM conv_first
        WHERE first_enquiry_at IS NOT NULL AND first_reply_at IS NOT NULL AND first_reply_at >= first_enquiry_at
        """
    )
    resp_minutes: List[float] = []
    try:
        for r in db.execute(resp_times_sql, params).fetchall():
            enq_dt = _to_dt(r._mapping["first_enquiry_at"])
            rep_dt = _to_dt(r._mapping["first_reply_at"])
            if enq_dt and rep_dt and rep_dt >= enq_dt:
                resp_minutes.append((rep_dt - enq_dt).total_seconds() / 60.0)
    except Exception:
        db.rollback()

    tot_sellers = int(row["total_registered_sellers"] or 0)
    act_sellers = int(row["activated_sellers"] or 0)
    tot_enq = int(enq["total_enquiries"] or 0)
    ans_enq = int(enq["answered_enquiries"] or 0)

    return {
        "window_days": days,
        "activation_definition": "Registered seller with completed shop profile and >= 1 approved, published (active) product",
        **row,
        "sellers_awaiting_activation": max(0, tot_sellers - act_sellers),
        "seller_activation_rate_pct": _safe_rate(act_sellers, tot_sellers),
        "seller_onboarding_completion_rate_pct": _safe_rate(int(row["completed_shop_profiles"] or 0), tot_sellers),
        "pct_sellers_never_published": _safe_rate(int(row["sellers_zero_published_products"] or 0), tot_sellers),
        "avg_activation_hours": round(sum(act_hours) / len(act_hours), 2) if act_hours else None,
        "total_enquiries": tot_enq,
        "answered_enquiries": ans_enq,
        "unanswered_enquiries": int(enq["unanswered_enquiries"] or 0),
        "sellers_receiving_enquiries": int(enq["sellers_receiving_enquiries"] or 0),
        "sellers_responding_enquiries": int(enq["sellers_responding_enquiries"] or 0),
        "pct_activated_sellers_receiving_enquiries": _safe_rate(int(enq["sellers_receiving_enquiries"] or 0), act_sellers),
        "seller_enquiry_response_rate_pct": _safe_rate(ans_enq, tot_enq),
        "avg_response_time_minutes": round(sum(resp_minutes) / len(resp_minutes), 2) if resp_minutes else None,
        "median_response_time_minutes": round(median(resp_minutes), 2) if resp_minutes else None,
    }


def get_seller_drilldown(db: Session, *, limit: int = 50, only_unactivated: bool = False) -> List[Dict[str, Any]]:
    """Admin-only seller-level drill-down with real registered names, shop setup, and activation status."""
    where_extra = "HAVING NOT (has_shop_profile AND COALESCE(COUNT(l.id) FILTER (WHERE l.approval_status = 'approved' AND l.status = 'active'), 0) >= 1)" if only_unactivated else ""
    sql = text(
        f"""
        SELECT
            u.id AS seller_id,
            COALESCE(NULLIF(TRIM(u.full_name), ''), u.email) AS seller_name,
            COALESCE(NULLIF(TRIM(u.business_name), ''), NULLIF(TRIM(sp.shop_name), ''), '(incomplete)') AS shop_name,
            (COALESCE(NULLIF(TRIM(u.business_name), ''), NULLIF(TRIM(sp.shop_name), '')) IS NOT NULL) AS has_shop_profile,
            u.location,
            u.is_active,
            u.is_suspended,
            u.created_at AS registered_at,
            COUNT(l.id) AS total_products,
            COUNT(l.id) FILTER (WHERE l.approval_status = 'approved' AND l.status = 'active') AS published_products,
            COUNT(l.id) FILTER (WHERE l.approval_status = 'pending' AND l.status != 'deleted') AS pending_products,
            COUNT(l.id) FILTER (WHERE l.approval_status = 'rejected') AS rejected_products,
            MIN(l.created_at) AS first_submitted_at,
            MIN(COALESCE(l.moderated_at, l.created_at)) FILTER (WHERE l.approval_status = 'approved' AND l.status = 'active') AS first_published_at,
            (COALESCE(NULLIF(TRIM(u.business_name), ''), NULLIF(TRIM(sp.shop_name), '')) IS NOT NULL
             AND COUNT(l.id) FILTER (WHERE l.approval_status = 'approved' AND l.status = 'active') >= 1) AS is_activated
        FROM "user" u
        LEFT JOIN sellerprofile sp ON sp.seller_id = u.id
        LEFT JOIN listing l ON l.owner_id = u.id
        WHERE u.is_agent = TRUE OR sp.id IS NOT NULL
        GROUP BY u.id, u.full_name, u.email, u.business_name, sp.shop_name, u.location, u.is_active, u.is_suspended, u.created_at
        {where_extra}
        ORDER BY u.created_at DESC
        LIMIT :lim
        """
    )
    return [dict(r._mapping) for r in db.execute(sql, {"lim": min(max(1, limit), 200)}).fetchall()]


def get_buyer_funnel_summary(
    db: Session,
    *,
    days: int = 30,
    start_dt: Optional[datetime] = None,
    end_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Buyer search -> view -> enquiry -> cart/checkout/order funnel from real events & records."""
    start, end = _utc_bounds(days, start_dt, end_dt)
    params = {"start": start, "end": end}

    ev_sql = text(
        """
        SELECT
            COUNT(*) FILTER (WHERE event_name IN ('search', 'search_results', 'search_no_results')) AS total_searches,
            COUNT(DISTINCT anonymous_id) FILTER (WHERE event_name IN ('search', 'search_results', 'search_no_results')) AS unique_search_users,
            COUNT(*) FILTER (WHERE event_name = 'search_no_results') AS zero_result_searches,
            COUNT(*) FILTER (WHERE event_name = 'search_result_click') AS search_result_clicks,
            COUNT(*) FILTER (WHERE event_name IN ('view_item', 'listing_viewed')) AS product_views,
            COUNT(DISTINCT anonymous_id) FILTER (WHERE event_name IN ('view_item', 'listing_viewed')) AS unique_product_viewers,
            COUNT(*) FILTER (WHERE event_name = 'sellerprofile_view') AS sellerprofile_views,
            COUNT(*) FILTER (WHERE event_name IN ('contact_seller', 'enquiry_initiated')) AS enquiries_initiated,
            COUNT(*) FILTER (WHERE event_name = 'message_sent') AS messages_sent,
            COUNT(*) FILTER (WHERE event_name = 'add_to_cart') AS cart_additions,
            COUNT(*) FILTER (WHERE event_name = 'begin_checkout') AS checkout_initiations,
            COUNT(*) FILTER (WHERE event_name = 'checkout_abandoned') AS abandoned_checkouts,
            COUNT(*) FILTER (WHERE event_name = 'purchase') AS purchase_events
        FROM visitor_analytics_event
        WHERE occurred_at >= :start AND occurred_at <= :end AND is_test = FALSE
        """
    )
    ev = dict(db.execute(ev_sql, params).fetchone()._mapping)

    buyer_ord_sql = text(
        """
        WITH per_buyer AS (
            SELECT customer_id, COUNT(*) AS cnt
            FROM "order"
            WHERE status NOT IN ('cancelled', 'refunded')
            GROUP BY customer_id
        ),
        window_buyers AS (
            SELECT DISTINCT customer_id
            FROM "order"
            WHERE created_at >= :start AND created_at <= :end
              AND status NOT IN ('cancelled', 'refunded')
        )
        SELECT
            COUNT(wb.customer_id) AS confirmed_order_buyers,
            COUNT(*) FILTER (WHERE pb.cnt = 1) AS first_time_buyers,
            COUNT(*) FILTER (WHERE pb.cnt > 1) AS repeat_buyers,
            (SELECT COUNT(*) FROM "order" WHERE created_at >= :start AND created_at <= :end AND status NOT IN ('cancelled', 'refunded')) AS confirmed_orders
        FROM window_buyers wb
        JOIN per_buyer pb ON pb.customer_id = wb.customer_id
        """
    )
    bo = dict(db.execute(buyer_ord_sql, params).fetchone()._mapping)

    popular_terms = [
        dict(r._mapping)
        for r in db.execute(
            text(
                """
                SELECT query_normalized AS term, COUNT(*) AS searches, COUNT(*) FILTER (WHERE is_zero_result) AS zero_results
                FROM analytics_search_log
                WHERE searched_at >= :start AND searched_at <= :end
                GROUP BY query_normalized
                ORDER BY searches DESC
                LIMIT 15
                """
            ),
            params,
        ).fetchall()
    ]

    zero_terms = [
        dict(r._mapping)
        for r in db.execute(
            text(
                """
                SELECT query_normalized AS term, COUNT(*) AS searches, MAX(selected_category) AS category
                FROM analytics_search_log
                WHERE searched_at >= :start AND searched_at <= :end AND is_zero_result = TRUE
                GROUP BY query_normalized
                ORDER BY searches DESC
                LIMIT 15
                """
            ),
            params,
        ).fetchall()
    ]

    high_view_low_enq = [
        dict(r._mapping)
        for r in db.execute(
            text(
                """
                SELECT l.id AS listing_id, l.title_en AS title, l.views, l.leads AS enquiries, c.name_en AS category
                FROM listing l
                LEFT JOIN category c ON c.id = l.category_id
                WHERE l.status = 'active' AND l.approval_status = 'approved'
                  AND l.views >= 20 AND l.leads <= 1
                ORDER BY l.views DESC
                LIMIT 15
                """
            )
        ).fetchall()
    ]

    category_gaps = [
        dict(r._mapping)
        for r in db.execute(
            text(
                """
                WITH cat_searches AS (
                    SELECT LOWER(TRIM(selected_category)) AS cat_name, COUNT(*) AS searches, COUNT(*) FILTER (WHERE is_zero_result) AS zero_searches
                    FROM analytics_search_log
                    WHERE searched_at >= :start AND searched_at <= :end AND selected_category IS NOT NULL
                    GROUP BY LOWER(TRIM(selected_category))
                ),
                cat_inv AS (
                    SELECT LOWER(TRIM(c.name_en)) AS cat_name, COUNT(l.id) FILTER (WHERE l.status = 'active' AND l.approval_status = 'approved') AS published_products
                    FROM category c
                    LEFT JOIN listing l ON l.category_id = c.id
                    GROUP BY LOWER(TRIM(c.name_en))
                )
                SELECT cs.cat_name AS category, cs.searches, cs.zero_searches, COALESCE(ci.published_products, 0) AS published_products
                FROM cat_searches cs
                LEFT JOIN cat_inv ci ON ci.cat_name = cs.cat_name
                WHERE cs.searches >= 5 AND COALESCE(ci.published_products, 0) < 5
                ORDER BY cs.searches DESC
                LIMIT 15
                """
            ),
            params,
        ).fetchall()
    ]

    p_views = int(ev["product_views"] or 0)
    enq = int(ev["enquiries_initiated"] or 0)
    return {
        "window_days": days,
        **ev,
        **bo,
        "enquiry_conversion_rate_pct": _safe_rate(enq, p_views),
        "search_to_click_rate_pct": _safe_rate(int(ev["search_result_clicks"] or 0), int(ev["total_searches"] or 0)),
        "popular_search_terms": popular_terms,
        "zero_result_search_terms": zero_terms,
        "high_view_low_enquiry_products": high_view_low_enq,
        "high_demand_low_inventory_categories": category_gaps,
    }


def get_transactions_revenue_summary(
    db: Session,
    *,
    days: int = 30,
    start_dt: Optional[datetime] = None,
    end_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Authoritative transaction & KES revenue metrics from Order + MobileTransaction."""
    start, end = _utc_bounds(days, start_dt, end_dt)
    params = {"start": start, "end": end}

    ord_sql = text(
        """
        SELECT
            COUNT(*) AS total_orders,
            COUNT(*) FILTER (WHERE status NOT IN ('cancelled', 'refunded')) AS confirmed_transactions,
            COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_transactions,
            COUNT(*) FILTER (WHERE status IN ('refund_requested', 'refunded')) AS refunded_transactions,
            COALESCE(SUM(total_amount) FILTER (WHERE status NOT IN ('cancelled', 'refunded')), 0) AS confirmed_gmv_kes,
            COALESCE(SUM(service_fee) FILTER (WHERE status NOT IN ('cancelled', 'refunded')), 0) AS platform_commission_kes,
            COALESCE(AVG(total_amount) FILTER (WHERE status NOT IN ('cancelled', 'refunded')), 0) AS avg_transaction_value_kes
        FROM "order"
        WHERE created_at >= :start AND created_at <= :end
        """
    )
    ord_row = dict(db.execute(ord_sql, params).fetchone()._mapping)

    mob_sql = text(
        """
        SELECT
            COUNT(*) AS total_mobile_tx,
            COUNT(*) FILTER (WHERE is_linked = TRUE AND is_rejected = FALSE) AS verified_promo_tx,
            COUNT(*) FILTER (WHERE is_rejected = TRUE) AS failed_mobile_tx,
            COALESCE(SUM(amount) FILTER (WHERE is_linked = TRUE AND is_rejected = FALSE), 0) AS verified_promo_revenue_kes
        FROM mobiletransaction
        WHERE timestamp >= :start AND timestamp <= :end
        """
    )
    try:
        mob_row = dict(db.execute(mob_sql, params).fetchone()._mapping)
    except Exception:
        db.rollback()
        mob_row = {"total_mobile_tx": 0, "verified_promo_tx": 0, "failed_mobile_tx": 0, "verified_promo_revenue_kes": 0.0}

    ext_sql = text(
        """
        SELECT
            COUNT(*) AS external_reported_sales_count,
            COALESCE(SUM(price), 0) AS external_reported_value_kes
        FROM listing
        WHERE is_sold = TRUE AND sold_via = 'external'
          AND COALESCE(sold_at, updated_at) >= :start AND COALESCE(sold_at, updated_at) <= :end
        """
    )
    ext_row = dict(db.execute(ext_sql, params).fetchone()._mapping)

    by_seller = [
        dict(r._mapping)
        for r in db.execute(
            text(
                """
                SELECT
                    o.seller_id,
                    COALESCE(NULLIF(TRIM(u.business_name), ''), u.full_name, u.email) AS seller_name,
                    COUNT(*) AS tx_count,
                    COALESCE(SUM(o.total_amount), 0) AS gmv_kes
                FROM "order" o
                JOIN "user" u ON u.id = o.seller_id
                WHERE o.created_at >= :start AND o.created_at <= :end
                  AND o.status NOT IN ('cancelled', 'refunded')
                GROUP BY o.seller_id, u.business_name, u.full_name, u.email
                ORDER BY gmv_kes DESC
                LIMIT 15
                """
            ),
            params,
        ).fetchall()
    ]

    by_cat = [
        dict(r._mapping)
        for r in db.execute(
            text(
                """
                SELECT
                    COALESCE(c.name_en, 'Uncategorized') AS category,
                    COUNT(DISTINCT o.id) AS tx_count,
                    COALESCE(SUM(oi.subtotal), 0) AS revenue_kes
                FROM orderitem oi
                JOIN "order" o ON o.id = oi.order_id
                JOIN listing l ON l.id = oi.product_id
                LEFT JOIN category c ON c.id = l.category_id
                WHERE o.created_at >= :start AND o.created_at <= :end
                  AND o.status NOT IN ('cancelled', 'refunded')
                GROUP BY c.name_en
                ORDER BY revenue_kes DESC
                LIMIT 15
                """
            ),
            params,
        ).fetchall()
    ]

    tot_orders = int(ord_row["total_orders"] or 0)
    tot_mob = int(mob_row["total_mobile_tx"] or 0)
    return {
        "window_days": days,
        "currency": "KES",
        **ord_row,
        "cancellation_rate_pct": _safe_rate(int(ord_row["cancelled_transactions"] or 0), tot_orders),
        "failed_mobile_transaction_rate_pct": _safe_rate(int(mob_row["failed_mobile_tx"] or 0), tot_mob),
        **mob_row,
        "seller_reported_external_sales": ext_row,
        "revenue_by_seller": by_seller,
        "revenue_by_category": by_cat,
    }


def get_retention_churn_summary(db: Session, *, days: int = 30) -> Dict[str, Any]:
    """DAU/WAU/MAU, buyer/seller retention, 7/14/30-day inactivity, reactivations, deactivations."""
    now = datetime.now(timezone.utc)
    params = {
        "d1": now - timedelta(days=1),
        "d7": now - timedelta(days=7),
        "d14": now - timedelta(days=14),
        "d30": now - timedelta(days=30),
        "dw": now - timedelta(days=days),
    }

    act_sql = text(
        """
        SELECT
            COUNT(DISTINCT anonymous_id) FILTER (WHERE last_seen_at >= :d1) AS dau,
            COUNT(DISTINCT anonymous_id) FILTER (WHERE last_seen_at >= :d7) AS wau,
            COUNT(DISTINCT anonymous_id) FILTER (WHERE last_seen_at >= :d30) AS mau,
            COUNT(DISTINCT anonymous_id) FILTER (WHERE last_seen_at >= :dw AND is_returning = TRUE) AS returning_visitors,
            COUNT(DISTINCT user_id) FILTER (WHERE last_seen_at >= :dw AND is_returning = TRUE AND user_id IS NOT NULL) AS returning_registered_users
        FROM analytics_session
        WHERE is_test = FALSE AND is_bot = FALSE AND is_suspicious = FALSE
        """
    )
    act = dict(db.execute(act_sql, params).fetchone()._mapping)

    inact_sql = text(
        """
        WITH user_last AS (
            SELECT
                u.id AS user_id,
                (u.is_agent = TRUE OR sp.id IS NOT NULL) AS is_seller,
                u.created_at,
                MAX(s.last_seen_at) AS last_seen
            FROM "user" u
            LEFT JOIN sellerprofile sp ON sp.seller_id = u.id
            LEFT JOIN analytics_session s ON s.user_id = u.id AND s.is_test = FALSE
            GROUP BY u.id, u.is_agent, sp.id, u.created_at
        )
        SELECT
            COUNT(*) AS total_users,
            COUNT(*) FILTER (WHERE last_seen IS NULL AND created_at < :d7) AS never_returned_users,
            COUNT(*) FILTER (WHERE COALESCE(last_seen, created_at) < :d7) AS inactive_7d_users,
            COUNT(*) FILTER (WHERE COALESCE(last_seen, created_at) < :d14) AS inactive_14d_users,
            COUNT(*) FILTER (WHERE COALESCE(last_seen, created_at) < :d30) AS inactive_30d_users,
            COUNT(*) FILTER (WHERE NOT is_seller) AS total_buyers,
            COUNT(*) FILTER (WHERE NOT is_seller AND last_seen >= :d30) AS active_buyers_30d,
            COUNT(*) FILTER (WHERE is_seller) AS total_sellers,
            COUNT(*) FILTER (WHERE is_seller AND last_seen >= :d30) AS active_sellers_30d
        FROM user_last
        """
    )
    inact = dict(db.execute(inact_sql, params).fetchone()._mapping)

    deact_count = db.execute(
        text("SELECT COUNT(*) FROM analytics_account_deactivation WHERE deactivated_at >= :dw"),
        params,
    ).scalar() or 0

    react_count = db.execute(
        text("SELECT COUNT(DISTINCT user_id) FROM visitor_analytics_event WHERE event_name = 'account_reactivated' AND occurred_at >= :dw"),
        params,
    ).scalar() or 0

    tot_u = int(inact["total_users"] or 0)
    return {
        "window_days": days,
        **act,
        **inact,
        "reactivated_users": int(react_count),
        "deactivation_requests": int(deact_count),
        "buyer_retention_rate_pct": _safe_rate(int(inact["active_buyers_30d"] or 0), int(inact["total_buyers"] or 0)),
        "seller_retention_rate_pct": _safe_rate(int(inact["active_sellers_30d"] or 0), int(inact["total_sellers"] or 0)),
        "inactivity_30d_rate_pct": _safe_rate(int(inact["inactive_30d_users"] or 0), tot_u),
        "reactivation_rate_pct": _safe_rate(int(react_count), int(inact["inactive_14d_users"] or 0)),
    }


def get_inventory_liquidity_summary(db: Session) -> Dict[str, Any]:
    """Marketplace supply & demand liquidity, empty categories, and dead/unanswered inventory."""
    inv_sql = text(
        """
        SELECT
            COUNT(*) FILTER (WHERE status = 'active' AND approval_status = 'approved') AS published_products,
            COUNT(*) FILTER (WHERE approval_status = 'pending' AND status != 'deleted') AS pending_products,
            COUNT(*) FILTER (WHERE approval_status = 'rejected') AS rejected_products,
            COUNT(*) FILTER (WHERE status = 'closed') AS expired_or_closed_products,
            COUNT(*) FILTER (WHERE status = 'active' AND approval_status = 'approved' AND views = 0) AS products_with_no_views,
            COUNT(*) FILTER (WHERE status = 'active' AND approval_status = 'approved' AND views >= 20 AND leads = 0) AS high_view_no_enquiry_products
        FROM listing
        """
    )
    inv = dict(db.execute(inv_sql).fetchone()._mapping)

    empty_cats = [
        dict(r._mapping)
        for r in db.execute(
            text(
                """
                SELECT c.id AS category_id, c.name_en AS category
                FROM category c
                LEFT JOIN listing l ON l.category_id = c.id AND l.status = 'active' AND l.approval_status = 'approved'
                GROUP BY c.id, c.name_en
                HAVING COUNT(l.id) = 0
                ORDER BY c.name_en
                """
            )
        ).fetchall()
    ]

    return {
        **inv,
        "empty_categories_count": len(empty_cats),
        "empty_categories": empty_cats,
    }


def get_traffic_quality_summary(db: Session, *, days: int = 30) -> Dict[str, Any]:
    start, end = _utc_bounds(days)
    row = db.execute(
        text(
            """
            SELECT
                COUNT(*) AS total_sessions,
                COUNT(*) FILTER (WHERE is_test = FALSE AND is_bot = FALSE AND is_suspicious = FALSE) AS genuine_sessions,
                COUNT(*) FILTER (WHERE is_bot = TRUE) AS suspected_bot_sessions,
                COUNT(*) FILTER (WHERE is_test = TRUE) AS internal_testing_sessions,
                COUNT(*) FILTER (WHERE is_suspicious = TRUE) AS suspicious_sessions,
                COUNT(*) FILTER (WHERE is_test = FALSE AND is_bot = FALSE AND (country_code = 'KE' OR LOWER(country) = 'kenya')) AS kenyan_sessions,
                COUNT(*) FILTER (WHERE is_test = FALSE AND is_bot = FALSE AND COALESCE(country_code, '') != 'KE' AND LOWER(COALESCE(country, '')) != 'kenya') AS international_sessions,
                COUNT(*) FILTER (WHERE is_test = FALSE AND is_bot = FALSE AND is_returning = TRUE) AS returning_sessions
            FROM analytics_session
            WHERE started_at >= :start AND started_at <= :end
            """
        ),
        {"start": start, "end": end},
    ).fetchone()
    return dict(row._mapping) if row else {}


def get_executive_growth_overview(db: Session, *, days: int = 30) -> Dict[str, Any]:
    """Unified executive summary answering: where customers come from, what they do, and business growth."""
    attr = get_marketing_attribution_summary(db, days=days)
    sellers = get_seller_activation_summary(db, days=days)
    buyers = get_buyer_funnel_summary(db, days=days)
    tx = get_transactions_revenue_summary(db, days=days)
    ret = get_retention_churn_summary(db, days=days)
    liq = get_inventory_liquidity_summary(db)
    qual = get_traffic_quality_summary(db, days=days)

    return {
        "window_days": days,
        "whatsapp_integration": {
            "configured": False,
            "status": "unavailable",
            "note": "No WhatsApp Business API integration configured; delivery metrics unavailable.",
        },
        "acquisition": attr,
        "seller_growth": sellers,
        "buyer_growth": buyers,
        "marketplace_performance": liq,
        "transactions": tx,
        "retention": ret,
        "traffic_quality": qual,
    }
