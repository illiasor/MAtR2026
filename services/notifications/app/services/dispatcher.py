"""Черга вихідних сповіщень: enqueue (з дедуплікацією) і доставка з повторними спробами."""

import uuid
from datetime import datetime, timedelta, timezone

try:
    from datetime import UTC
except ImportError:
    UTC = timezone.utc

from loguru import logger
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models.notification import (
    Channel,
    DeliveryStatus,
    Notification,
    NotificationType,
    UserContact,
)
from app.services import channels

_LIMIT_TYPES = {NotificationType.LIMIT_EXCEEDED.value, NotificationType.LIMIT_THRESHOLD.value}

def active_channels(contact: UserContact, type_: str) -> list[str]:
    if type_ == NotificationType.PAYMENT_DUE.value and not contact.notify_payments:
        return []
    if type_ in _LIMIT_TYPES and not contact.notify_limits:
        return []
    result = []
    if contact.email_enabled and contact.email:
        result.append(Channel.EMAIL.value)
    if contact.telegram_enabled and contact.telegram_chat_id:
        result.append(Channel.TELEGRAM.value)
    return result

async def enqueue(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    type_: str,
    dedupe_key: str,
    title: str,
    body: str,
) -> int:
    """Створює pending-рядки по активних каналах. Повертає кількість нових повідомлень."""
    contact = await session.get(UserContact, user_id)
    if contact is None:
        logger.info("No contact for user {}, notification {} skipped", user_id, dedupe_key)
        return 0

    created = 0
    for channel in active_channels(contact, type_):
        exists = await session.scalar(
            select(Notification.id).where(Notification.dedupe_key == dedupe_key, Notification.channel == channel)
        )
        if exists:
            continue
        session.add(
            Notification(
                user_id=user_id, type=type_, channel=channel, title=title, body=body, dedupe_key=dedupe_key
            )
        )
        created += 1
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return 0
    return created

async def _deliver(session: AsyncSession, n: Notification) -> None:
    contact = await session.get(UserContact, n.user_id)
    if contact is None:
        raise channels.DeliveryError("contact not found", permanent=True)
    if n.channel == Channel.EMAIL.value:
        if not contact.email:
            raise channels.DeliveryError("no email", permanent=True)
        await channels.send_email(contact.email, n.title, n.body)
    elif n.channel == Channel.TELEGRAM.value:
        if not contact.telegram_chat_id:
            raise channels.DeliveryError("telegram not linked", permanent=True)
        try:
            await channels.send_telegram(contact.telegram_chat_id, n.title, n.body)
        except channels.DeliveryError as e:
            if e.permanent and "telegram 403" in str(e):
                contact.telegram_chat_id = None
            raise
    else:
        raise channels.DeliveryError(f"unknown channel {n.channel}", permanent=True)

async def process_pending(session_factory: async_sessionmaker[AsyncSession], batch: int = 50) -> int:
    """Відправляє готові до відправки повідомлення. Повертає кількість успішних."""
    now = datetime.now(UTC)
    async with session_factory() as session:
        ids = (
            await session.scalars(
                select(Notification.id)
                .where(
                    Notification.status == DeliveryStatus.PENDING.value,
                    Notification.next_attempt_at <= now,
                )
                .order_by(Notification.created_at)
                .limit(batch)
            )
        ).all()

    sent = 0
    for nid in ids:
        async with session_factory() as session:
            claimed = await session.execute(
                update(Notification)
                .where(Notification.id == nid, Notification.status == DeliveryStatus.PENDING.value)
                .values(next_attempt_at=datetime.now(UTC) + timedelta(minutes=5))
            )
            await session.commit()
            if claimed.rowcount == 0:
                continue

            n = await session.get(Notification, nid)
            try:
                await _deliver(session, n)
                n.status = DeliveryStatus.SENT.value
                n.sent_at = datetime.now(UTC)
                n.last_error = None
                sent += 1
            except channels.DeliveryError as e:
                n.attempts += 1
                n.last_error = str(e)[:500]
                if e.permanent:
                    n.status = DeliveryStatus.SKIPPED.value
                elif n.attempts >= settings.max_attempts:
                    n.status = DeliveryStatus.FAILED.value
                else:
                    delay = min(2**n.attempts, 60)
                    n.next_attempt_at = datetime.now(UTC) + timedelta(minutes=delay)
                logger.warning("Delivery {} via {} failed ({}): {}", n.dedupe_key, n.channel, n.status, e)
            except Exception as e:
                n.attempts += 1
                n.last_error = repr(e)[:500]
                n.next_attempt_at = datetime.now(UTC) + timedelta(minutes=5)
                if n.attempts >= settings.max_attempts:
                    n.status = DeliveryStatus.FAILED.value
                logger.exception("Unexpected delivery error for {}", n.id)
            await session.commit()
    return sent
