import time
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body, Request
from sqlmodel import Session, SQLModel
from app.api import deps
from app.crud.crud_message import crud_message
from app.models.message import Message
from app.services.moderation_service import moderation_service
from app.core.security import risk_security
from app.models.user import User
from app.services.user_notification_service import user_notification_service
from app.services.kafka_service import ws_manager as kafka_ws_manager

logger = logging.getLogger(__name__)
router = APIRouter()

# In-memory tracking of recent user activity timestamps (epoch seconds)
ACTIVE_USER_HEARTBEATS: Dict[int, float] = {}

def update_user_heartbeat(user_id: int) -> None:
    """Record user activity timestamp for presence detection."""
    ACTIVE_USER_HEARTBEATS[user_id] = time.time()

def is_user_online(user_id: int) -> bool:
    """
    Check if a user is currently online through any connection layer:
    1. Active Server-Sent Events (SSE) notification connection.
    2. Active notification WebSocket connection.
    3. Active chat WebSocket connection.
    4. HTTP activity heartbeat within the last 90 seconds.
    """
    # 1. Active SSE connection
    if user_id in kafka_ws_manager.user_sse_queues and len(kafka_ws_manager.user_sse_queues[user_id]) > 0:
        return True

    # 2. Active notification WebSocket
    if user_id in kafka_ws_manager.user_connections and len(kafka_ws_manager.user_connections[user_id]) > 0:
        return True

    # 3. Active chat WebSocket
    try:
        from services.websocket_service import manager as chat_manager
        if chat_manager.is_user_online(str(user_id)):
            return True
    except Exception:
        pass

    # 4. Recent activity within last 90 seconds
    last_seen = ACTIVE_USER_HEARTBEATS.get(user_id)
    if last_seen and (time.time() - last_seen) < 90:
        return True

    return False


class MessageCreate(SQLModel):
    receiver_id: int
    content: str
    listing_id: Optional[int] = None


@router.post("/", response_model=Message)
def send_message(
    *,
    request: Request,
    db: Session = Depends(deps.get_db),
    message_in: MessageCreate,
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """
    Send a new message.
    """
    update_user_heartbeat(current_user.id)

    # 1. Risk-Based Rate Limiting
    risk_security.check_messaging_limit(current_user)

    # 1b. Check if conversation thread is suspended
    existing_conversation = crud_message.get_conversation_for_pair(
        db, user_a_id=current_user.id, user_b_id=message_in.receiver_id, listing_id=message_in.listing_id
    )
    if existing_conversation and existing_conversation.status == "suspended":
        raise HTTPException(status_code=403, detail="This conversation has been suspended by Suqafuran support.")

    # 2. Content Moderation
    is_flagged, reason = moderation_service.analyze_message(db, current_user, message_in.content)
    if is_flagged:
        try:
            from app.modules.analytics.communications import record_message_event
            from app.modules.analytics.geoip import extract_geo_from_request, parse_user_agent
            from app.modules.analytics.identity import account_type_for_user, resolve_account_type
            from app.modules.analytics.middleware import _detect_platform

            geo = extract_geo_from_request(request)
            _, os_name, _, _ = parse_user_agent(request.headers.get("user-agent"))
            record_message_event(
                "message_failed",
                sender_user_id=current_user.id,
                recipient_user_id=message_in.receiver_id,
                conversation_id=existing_conversation.id if existing_conversation else None,
                listing_id=message_in.listing_id,
                sender_account_type=account_type_for_user(current_user),
                recipient_account_type=resolve_account_type(db, message_in.receiver_id),
                delivery_status="failed",
                platform=_detect_platform(request, os_name),
                sender_country=geo.country,
                sender_city=geo.city,
                db=db,
            )
        except Exception:
            pass
        if reason == "phone_number_sharing_restricted":
            detail = "Message blocked: Phone numbers cannot be shared in chat. Keep all conversations in-app to protect against scams."
        elif reason == "off_platform_link_restricted":
            detail = "Message blocked: External links and WhatsApp redirects are prohibited. Please continue your discussion inside the app."
        elif reason == "advance_payment_prohibited":
            detail = "Message blocked: Requesting advance deposits or delivery fees upfront is prohibited. Inspect items in person before paying."
        else:
            detail = f"Message blocked due to security policy ({reason}). To maintain safety, avoid sharing external contact details."
        raise HTTPException(status_code=403, detail=detail)

    is_new_conv = existing_conversation is None
    msg = crud_message.create(db, obj_in=message_in.model_dump(), sender_id=current_user.id)

    # Record metadata-only messaging analytics (STRICTLY ZERO PRIVATE MESSAGE CONTENT)
    try:
        from app.modules.analytics.communications import record_message_event
        from app.modules.analytics.geoip import extract_geo_from_request, parse_user_agent
        from app.modules.analytics.identity import account_type_for_user, resolve_account_type
        from app.modules.analytics.middleware import _detect_platform

        geo = extract_geo_from_request(request)
        _, os_name, _, _ = parse_user_agent(request.headers.get("user-agent"))
        plat = _detect_platform(request, os_name)
        s_type = account_type_for_user(current_user)
        r_type = resolve_account_type(db, message_in.receiver_id)
        raw_content = message_in.content or ""
        has_attach = any(tok in raw_content for tok in ("[IMAGE]:", "[VOICE", "res.cloudinary.com", "[PRODUCT_IMAGE]:"))
        recip_online = is_user_online(message_in.receiver_id)
        conv_created = existing_conversation.created_at if existing_conversation else msg.created_at

        if is_new_conv:
            record_message_event(
                "conversation_started",
                sender_user_id=current_user.id,
                recipient_user_id=message_in.receiver_id,
                message_id=msg.id,
                conversation_id=msg.conversation_id,
                listing_id=msg.listing_id,
                sender_account_type=s_type,
                recipient_account_type=r_type,
                delivery_status="accepted",
                has_attachment=has_attach,
                platform=plat,
                sender_country=geo.country,
                sender_city=geo.city,
                conversation_created_at=conv_created,
                db=db,
            )
        record_message_event(
            "message_sent",
            sender_user_id=current_user.id,
            recipient_user_id=message_in.receiver_id,
            message_id=msg.id,
            conversation_id=msg.conversation_id,
            listing_id=msg.listing_id,
            sender_account_type=s_type,
            recipient_account_type=r_type,
            delivery_status="delivered" if recip_online else "sent",
            has_attachment=has_attach,
            platform=plat,
            sender_country=geo.country,
            sender_city=geo.city,
            conversation_created_at=conv_created,
            db=db,
        )
        if recip_online:
            record_message_event(
                "message_delivered",
                sender_user_id=current_user.id,
                recipient_user_id=message_in.receiver_id,
                message_id=msg.id,
                conversation_id=msg.conversation_id,
                listing_id=msg.listing_id,
                sender_account_type=s_type,
                recipient_account_type=r_type,
                delivery_status="delivered",
                has_attachment=has_attach,
                platform=plat,
                sender_country=geo.country,
                sender_city=geo.city,
                conversation_created_at=conv_created,
                db=db,
            )
    except Exception:
        pass

    sender_name = current_user.full_name or "Someone"
    clean_preview = (msg.content or "").strip()
    if "[IMAGE]:" in clean_preview or "res.cloudinary.com" in clean_preview:
        preview = "📷 Sent a photo"
    elif "[PRODUCT_IMAGE]:" in clean_preview or "🛍️ INQUIRY:" in clean_preview or "#ORD-" in clean_preview:
        preview = "🛍️ Sent a product inquiry"
    elif "[VOICE" in clean_preview:
        preview = "🎤 Sent a voice message"
    else:
        preview = clean_preview.replace("[PRODUCT_IMAGE]:", "").replace("[IMAGE]:", "").strip()[:80]
    now_iso = (msg.created_at.isoformat() + "Z") if msg.created_at and not msg.created_at.tzinfo else (msg.created_at.isoformat() if msg.created_at else datetime.utcnow().isoformat() + "Z")
    sender_avatar = current_user.avatar_url or current_user.logo_url or None
    sender_verified = bool(current_user.is_verified or getattr(current_user, "verified_level", None) != "guest")

    # 1. Guaranteed in-app notification created in DB (never lost if Celery worker is down)
    try:
        from app.crud.crud_notification import crud_notification
        crud_notification.create(
            db,
            obj_in={
                "type": "message",
                "data": {
                    "message_id": msg.id,
                    "sender_id": current_user.id,
                    "sender_name": sender_name,
                    "sender_avatar": sender_avatar,
                    "avatar": sender_avatar,
                    "sender_verified": sender_verified,
                    "content": msg.content,
                    "listing_id": msg.listing_id,
                    "title": f"New Message from {sender_name}",
                    "message": preview,
                    "action_url": f"/messages?userId={current_user.id}",
                }
            },
            user_id=message_in.receiver_id
        )
    except Exception as e:
        logger.warning(f"Failed to create in-app notification: {e}")

    # 2. Live Notification Broadcast via SSE & WebSocket (powers NotificationBell, Toast, Sound)
    try:
        notif_event = {
            "type": "message",
            "payload": {
                "id": f"msg_{msg.id}",
                "type": "message",
                "title": f"New Message from {sender_name}",
                "message": preview,
                "sender_id": current_user.id,
                "sender_name": sender_name,
                "sender_avatar": sender_avatar,
                "avatar": sender_avatar,
                "sender_verified": sender_verified,
                "listing_id": msg.listing_id,
                "content": msg.content,
                "created_at": now_iso,
                "action_url": f"/messages?userId={current_user.id}",
            },
            "timestamp": now_iso,
        }
        kafka_ws_manager.broadcast_to_user_from_thread(message_in.receiver_id, notif_event)
    except Exception as e:
        logger.warning(f"Failed to broadcast live notification: {e}")

    # 3. Live Chat WebSocket Broadcast (powers instant conversation updating & chat appending)
    try:
        from services.websocket_service import manager as chat_manager
        channel = f"chat_{min(current_user.id, message_in.receiver_id)}_{max(current_user.id, message_in.receiver_id)}"
        chat_event = {
            "event_type": "new_message",
            "id": msg.id,
            "sender_id": current_user.id,
            "receiver_id": message_in.receiver_id,
            "content": msg.content,
            "listing_id": msg.listing_id,
            "timestamp": now_iso,
            "created_at": now_iso,
        }
        channel_subscribers = set()
        for connection_id, subscriptions in chat_manager.subscriptions.items():
            if channel in subscriptions:
                uid = chat_manager.connection_users.get(connection_id)
                if uid:
                    channel_subscribers.add(uid)

        chat_manager.broadcast_to_channel_from_thread(channel, chat_event, exclude_users=[str(current_user.id)])
        if str(message_in.receiver_id) not in channel_subscribers:
            chat_manager.broadcast_to_user_from_thread(str(message_in.receiver_id), chat_event)
    except Exception as e:
        logger.warning(f"Failed to broadcast live chat message: {e}")

    # 4. Asynchronous external dispatches (Push, Email)
    try:
        from app.utils.push import send_push_to_user
        from app.db import SessionLocal
        import threading

        def _direct_msg_push():
            try:
                with SessionLocal() as s:
                    send_push_to_user(
                        s,
                        user_id=message_in.receiver_id,
                        title=f"New Message from {sender_name}",
                        body=preview,
                        data={
                            "type": "message",
                            "sender_id": str(current_user.id),
                            "listing_id": str(msg.listing_id or ""),
                            "path": f"/messages?userId={current_user.id}"
                        },
                        image_url=sender_avatar
                    )
            except Exception as pe:
                logger.warning(f"Direct push failed: {pe}")

        threading.Thread(target=_direct_msg_push, daemon=True).start()
    except Exception as e:
        logger.warning(f"Failed to initiate push thread: {e}")

    try:
        from app.tasks.notifications import send_message_notifications
        send_message_notifications.delay(
            message_id=msg.id,
            sender_id=current_user.id,
            sender_name=sender_name,
            receiver_id=message_in.receiver_id,
            content=msg.content,
            preview=preview,
            listing_id=msg.listing_id,
            sender_avatar=sender_avatar
        )
    except Exception:
        pass

    return msg


@router.post("/presence/heartbeat")
def record_heartbeat(
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """
    Keep current user presence alive.
    """
    update_user_heartbeat(current_user.id)
    return {"ok": True, "user_id": current_user.id}


@router.get("/presence/batch")
def get_presence_batch(
    *,
    user_ids: str = Query(..., description="Comma-separated user IDs"),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """
    Get online presence for multiple user IDs in one request.
    """
    update_user_heartbeat(current_user.id)
    result = {}
    for uid_str in user_ids.split(","):
        try:
            uid = int(uid_str.strip())
            result[str(uid)] = is_user_online(uid)
        except ValueError:
            continue
    return result


@router.get("/users/{other_user_id}/presence")
def get_user_presence(
    *,
    other_user_id: int,
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """
    Get real-time presence for a specific user.
    """
    update_user_heartbeat(current_user.id)
    online = is_user_online(other_user_id)
    return {
        "user_id": other_user_id,
        "is_online": online,
        "status": "online" if online else "offline",
    }


@router.get("/conversations", response_model=List[Any])
def get_my_conversations(
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """
    Get all conversations for the current user with live presence status.
    """
    update_user_heartbeat(current_user.id)
    conversations = crud_message.get_user_conversations(db, user_id=current_user.id)
    for conv in conversations:
        conv["is_online"] = is_user_online(conv.get("other_user_id"))
    return conversations


@router.get("/{other_user_id}", response_model=List[Message])
def get_conversation(
    *,
    db: Session = Depends(deps.get_db),
    other_user_id: int,
    listing_id: int = None,
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """
    Get messages between current user and another user.
    """
    update_user_heartbeat(current_user.id)
    return crud_message.get_conversation(
        db, user_id=current_user.id, other_user_id=other_user_id, listing_id=listing_id
    )


@router.post("/{other_user_id}/read")
def mark_read(
    *,
    request: Request,
    db: Session = Depends(deps.get_db),
    other_user_id: int,
    current_user: User = Depends(deps.get_current_active_user),
) -> Any:
    """
    Mark all messages from other_user_id to current_user as read.
    """
    update_user_heartbeat(current_user.id)
    crud_message.mark_as_read(db, user_id=current_user.id, other_user_id=other_user_id)
    try:
        from datetime import timezone as _tz
        from app.modules.analytics.communications import record_message_event
        from app.modules.analytics.geoip import extract_geo_from_request, parse_user_agent
        from app.modules.analytics.identity import account_type_for_user, resolve_account_type
        from app.modules.analytics.middleware import _detect_platform

        geo = extract_geo_from_request(request)
        _, os_name, _, _ = parse_user_agent(request.headers.get("user-agent"))
        conv = crud_message.get_conversation_for_pair(db, user_a_id=current_user.id, user_b_id=other_user_id)
        record_message_event(
            "message_read",
            sender_user_id=other_user_id,
            recipient_user_id=current_user.id,
            conversation_id=conv.id if conv else None,
            sender_account_type=resolve_account_type(db, other_user_id),
            recipient_account_type=account_type_for_user(current_user),
            delivery_status="read",
            platform=_detect_platform(request, os_name),
            recipient_country=geo.country,
            recipient_city=geo.city,
            read_at=datetime.now(_tz.utc),
            db=db,
        )
    except Exception:
        pass
    return {"ok": True}


@router.post("/{message_id}/reactions")
def toggle_message_reaction(
    *,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
    message_id: int,
    payload: dict = Body(...),
) -> Any:
    """
    Toggle an emoji reaction on a message (e.g. ❤️, 👍, 😂, 😮, 😢, 🙏, 🔥).
    If the user has already reacted with this emoji, removes it.
    If different, replaces/adds it.
    """
    emoji = payload.get("emoji", "").strip()
    if not emoji:
        raise HTTPException(status_code=400, detail="emoji is required")

    msg = db.get(Message, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")

    if current_user.id not in (msg.sender_id, msg.receiver_id):
        raise HTTPException(status_code=403, detail="Not authorized to react to this message")

    key = f"reactions:msg:{message_id}"
    try:
        from app.utils.redis import redis_client
        existing = redis_client.hget(key, str(current_user.id))
        if existing == emoji:
            redis_client.hdel(key, str(current_user.id))
            action = "removed"
        else:
            redis_client.hset(key, str(current_user.id), emoji)
            redis_client.expire(key, 86400 * 30)  # 30-day retention
            action = "added"

        all_reactions = redis_client.hgetall(key) or {}
        summary = {}
        for uid, em in all_reactions.items():
            summary[em] = summary.get(em, 0) + 1

        # Broadcast via WebSocket to channel
        try:
            from services.websocket_service import manager as chat_manager
            channel = f"chat_{min(msg.sender_id, msg.receiver_id)}_{max(msg.sender_id, msg.receiver_id)}"
            event = {
                "event_type": "reaction",
                "message_id": message_id,
                "user_id": current_user.id,
                "emoji": emoji,
                "action": action,
                "reactions": summary,
                "user_reactions": all_reactions,
            }
            chat_manager.broadcast_to_channel_from_thread(channel, event)
        except Exception as be:
            logger.warning(f"Failed to broadcast reaction: {be}")

        return {
            "status": "ok",
            "message_id": message_id,
            "action": action,
            "reactions": summary,
            "user_reactions": all_reactions,
        }
    except Exception as e:
        logger.error(f"Failed to toggle reaction: {e}")
        return {"status": "error", "message": str(e)}


@router.get("/{message_id}/reactions")
def get_message_reactions(
    *,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_active_user),
    message_id: int,
) -> Any:
    """Get all current emoji reactions for a message."""
    msg = db.get(Message, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")

    key = f"reactions:msg:{message_id}"
    try:
        from app.utils.redis import redis_client
        all_reactions = redis_client.hgetall(key) or {}
        summary = {}
        for uid, em in all_reactions.items():
            summary[em] = summary.get(em, 0) + 1
        return {
            "message_id": message_id,
            "reactions": summary,
            "user_reactions": all_reactions,
        }
    except Exception:
        return {"message_id": message_id, "reactions": {}, "user_reactions": {}}
