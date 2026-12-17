"""Обробка подій з RabbitMQ (exchange sub.events)."""

import uuid
from datetime import date, datetime, timezone
try:
    from datetime import UTC
except ImportError:
    UTC = timezone.utc
from loguru import logger
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models.notification import NotificationType, SubscriptionSnapshot, UserContact
from app.services import dispatcher, templates

ROUTING_KEYS = [
    "user.registered",
    "subscription.created",
    "subscription.updated",
    "subscription.deleted",
    "limit.exceeded",
    "limit.threshold_reached",
]

async def upsert_contact(session: AsyncSession, user_id: uuid.UUID, email: str | None, full_name: str | None) -> UserContact:
    contact = await session.get(UserContact, user_id)
    if contact is None:
        contact = UserContact(
            user_id=user_id, email=email, full_name=full_name, days_before=list(settings.default_days_before)
        )
        session.add(contact)
    else:
        if email:
            contact.email = email
        if full_name:
            contact.full_name = full_name
    await session.commit()
    return contact

async def _on_user_registered(session: AsyncSession, p: dict) -> None:
    await upsert_contact(session, uuid.UUID(p["user_id"]), p.get("email"), p.get("full_name"))

async def _on_subscription_upsert(session: AsyncSession, p: dict) -> None:
    sub_id = uuid.UUID(p["subscription_id"])
    snap = await session.get(SubscriptionSnapshot, sub_id)
    new_date = date.fromisoformat(p["next_payment_date"]) if p.get("next_payment_date") else None

    if snap is None:
        snap = SubscriptionSnapshot(
            id=sub_id,
            user_id=uuid.UUID(p["user_id"]),
            title=p.get("title", ""),
            price=float(p.get("price", 0)),
            currency=p.get("currency", "UAH"),
            billing_period=p.get("billing_period", "monthly"),
            next_payment_date=new_date,
            status=p.get("status", "active"),
            is_paid=bool(p.get("is_paid_this_period", False)),
        )
        session.add(snap)
    else:
        for field in ("title", "currency", "billing_period", "status"):
            if p.get(field) is not None:
                setattr(snap, field, p[field])
        if p.get("price") is not None:
            snap.price = float(p["price"])
        if new_date is not None:
            if snap.next_payment_date != new_date:
                snap.is_paid = False
            snap.next_payment_date = new_date
        if "is_paid_this_period" in p:
            snap.is_paid = bool(p["is_paid_this_period"])
    await session.commit()

async def _on_subscription_deleted(session: AsyncSession, p: dict) -> None:
    await session.execute(delete(SubscriptionSnapshot).where(SubscriptionSnapshot.id == uuid.UUID(p["subscription_id"])))
    await session.commit()

def _month_key(p: dict) -> str:
    ts = p.get("occurred_at")
    dt = datetime.fromisoformat(ts) if ts else datetime.now(UTC)
    return dt.strftime("%Y-%m")

async def _on_limit_exceeded(session: AsyncSession, p: dict) -> None:
    user_id = uuid.UUID(p["user_id"])
    limit = float(p["monthly_limit"])
    title, body = templates.limit_exceeded(limit, float(p["current_spending"]), float(p["exceeded_by"]))
    key = f"limit_exceeded:{user_id}:{_month_key(p)}:{int(limit)}"
    await dispatcher.enqueue(
        session, user_id=user_id, type_=NotificationType.LIMIT_EXCEEDED.value, dedupe_key=key, title=title, body=body
    )

async def _on_limit_threshold(session: AsyncSession, p: dict) -> None:
    user_id = uuid.UUID(p["user_id"])
    limit = float(p["monthly_limit"])
    title, body = templates.limit_threshold(limit, float(p["current_spending"]), float(p.get("threshold_percent", 90)))
    key = f"limit_threshold:{user_id}:{_month_key(p)}:{int(limit)}"
    await dispatcher.enqueue(
        session, user_id=user_id, type_=NotificationType.LIMIT_THRESHOLD.value, dedupe_key=key, title=title, body=body
    )

_HANDLERS = {
    "user.registered": _on_user_registered,
    "subscription.created": _on_subscription_upsert,
    "subscription.updated": _on_subscription_upsert,
    "subscription.deleted": _on_subscription_deleted,
    "limit.exceeded": _on_limit_exceeded,
    "limit.threshold_reached": _on_limit_threshold,
}

async def handle_event(session_factory: async_sessionmaker[AsyncSession], routing_key: str, payload: dict) -> None:
    handler = _HANDLERS.get(routing_key)
    if handler is None:
        logger.debug("Ignoring event {}", routing_key)
        return
    async with session_factory() as session:
        await handler(session, payload)
    if routing_key.startswith("limit."):
        await dispatcher.process_pending(session_factory)
