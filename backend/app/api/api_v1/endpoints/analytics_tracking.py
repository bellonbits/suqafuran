"""Analytics event tracking endpoints (lightweight, async, supports anonymous visitors)."""

from fastapi import APIRouter, Depends, Request, BackgroundTasks
from sqlmodel import Session as SqlSession
from datetime import datetime
from typing import Optional
import json
from app.api import deps
from app.db.session import Session as DbSession, engine
from app.models.analytics import UserActivity, ConversionFunnel
from app.models.user import User
from app.utils.security_alerts import get_real_client_ip

router = APIRouter()


@router.post("/track/metric")
async def track_metric(
    request: Request,
    background_tasks: BackgroundTasks,
    current_user: Optional[User] = Depends(deps.get_current_user_optional),
):
    """
    Track custom metrics (time on page, scroll depth, funnel diagnostics).
    Works for both authenticated and anonymous visitors.
    """
    try:
        data = await request.json()
        user_id = current_user.id if current_user else None
        client_ip = get_real_client_ip(request)

        def save_metric():
            try:
                raw_meta = data.get("metric_data", "{}")
                if isinstance(raw_meta, str):
                    try:
                        meta_obj = json.loads(raw_meta)
                    except Exception:
                        meta_obj = {"raw": raw_meta}
                elif isinstance(raw_meta, dict):
                    meta_obj = raw_meta
                else:
                    meta_obj = {}

                if data.get("session_token"):
                    meta_obj["session_token"] = str(data.get("session_token"))

                with DbSession(engine) as bg_db:
                    activity = UserActivity(
                        user_id=user_id,
                        session_id=None,
                        action_type=str(data.get("metric_name", "metric"))[:100],
                        action_category="metrics",
                        page_url=str(data.get("page_url", ""))[:500],
                        event_metadata=json.dumps(meta_obj),
                        timestamp=datetime.utcnow(),
                        ip_address=client_ip,
                    )
                    bg_db.add(activity)
                    bg_db.commit()
            except Exception as e:
                print(f"Error saving metric: {e}")

        background_tasks.add_task(save_metric)
        return {"status": "received"}

    except Exception as e:
        print(f"Error in track_metric: {e}")
        return {"status": "error"}


@router.post("/track/activity")
async def track_activity(
    request: Request,
    background_tasks: BackgroundTasks,
    current_user: Optional[User] = Depends(deps.get_current_user_optional),
):
    """
    Track user activities (page views, registration funnel steps, search, add_to_cart, purchase).
    Works for both authenticated and anonymous visitors using a fresh background DB session.
    """
    try:
        data = await request.json()
        user_id = current_user.id if current_user else None
        client_ip = get_real_client_ip(request)

        def save_activity():
            try:
                meta_obj = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
                if data.get("session_token"):
                    meta_obj["session_token"] = str(data.get("session_token"))

                action_type = str(data.get("action_type", "unknown"))[:100]

                with DbSession(engine) as bg_db:
                    activity = UserActivity(
                        user_id=user_id,
                        session_id=None,
                        action_type=action_type,
                        action_category=str(data.get("action_category", "other"))[:100],
                        resource_id=str(data.get("resource_id"))[:100] if data.get("resource_id") is not None else None,
                        page_url=str(data.get("page_url", ""))[:500],
                        referrer=str(data.get("referrer", ""))[:500] if data.get("referrer") else None,
                        search_query=str(data.get("search_query", ""))[:255] if data.get("search_query") else None,
                        event_metadata=json.dumps(meta_obj),
                        timestamp=datetime.utcnow(),
                        ip_address=client_ip,
                    )
                    bg_db.add(activity)

                    # Update conversion funnel if user is authenticated
                    if user_id:
                        funnel = bg_db.query(ConversionFunnel).filter(
                            ConversionFunnel.user_id == user_id
                        ).first()

                        if not funnel:
                            funnel = ConversionFunnel(user_id=user_id)
                            bg_db.add(funnel)

                        now = datetime.utcnow()
                        if action_type == "signup":
                            if not funnel.signup_at:
                                funnel.signup_at = now
                                funnel.current_stage = "signup"
                        elif action_type == "search":
                            if not funnel.first_search_at:
                                funnel.first_search_at = now
                                funnel.current_stage = "search"
                        elif action_type == "view_listing":
                            if not funnel.first_view_listing_at:
                                funnel.first_view_listing_at = now
                                funnel.current_stage = "view"
                        elif action_type == "add_to_cart":
                            if not funnel.first_add_to_cart_at:
                                funnel.first_add_to_cart_at = now
                                funnel.current_stage = "cart"
                        elif action_type == "purchase":
                            if not funnel.first_purchase_at:
                                funnel.first_purchase_at = now
                                funnel.current_stage = "purchase"
                                funnel.completed = True
                            elif funnel.repeat_purchase_at is None:
                                funnel.repeat_purchase_at = now
                                funnel.current_stage = "repeat"

                        funnel.updated_at = now
                        bg_db.add(funnel)

                    bg_db.commit()

            except Exception as e:
                print(f"Error saving activity: {e}")

        background_tasks.add_task(save_activity)
        return {"status": "received"}

    except Exception as e:
        print(f"Error in track_activity: {e}")
        return {"status": "error"}

