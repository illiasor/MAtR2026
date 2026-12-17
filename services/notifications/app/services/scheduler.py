"""Фонові цикли: нагадування про скоре списання + розсилка черги."""

import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.db.session import async_session
from app.models.notification import NotificationType, SubscriptionSnapshot, UserContact
from app.services import dispatcher, templates

def local_now() -> datetime:
    return datetime.now(ZoneInfo(settings.timezone))

async def run_payment_checks(session: AsyncSession, now: datetime | None = None) -> int:
    """Створює нагадування для підписок, до списання яких лишилось N днів (N із налаштувань користувача)."""
    now = now or local_now()
    if now.hour < settings.notify_hour:
        return 0
    today = now.date()
    horizon = today + timedelta(days=settings.max_days_before)

    snaps = (
        await session.scalars(
            select(SubscriptionSnapshot).where(
                SubscriptionSnapshot.status == "active",
                SubscriptionSnapshot.is_paid.is_(False),
                SubscriptionSnapshot.next_payment_date >= today,
                SubscriptionSnapshot.next_payment_date <= horizon,
            )
        )
    ).all()
    if not snaps:
        return 0

    contacts = {
        c.user_id: c
        for c in (await session.scalars(select(UserContact).where(UserContact.user_id.in_({s.user_id for s in snaps})))).all()
    }

    created = 0
    for s in snaps:
        contact = contacts.get(s.user_id)
        if contact is None:
            continue
        days_left = (s.next_payment_date - today).days
        if days_left not in (contact.days_before or []):
            continue
        title, body = templates.payment_due(s.title, s.price, s.currency, s.next_payment_date, days_left)
        key = f"payment_due:{s.id}:{s.next_payment_date.isoformat()}:{days_left}"
        created += await dispatcher.enqueue(
            session,
            user_id=s.user_id,
            type_=NotificationType.PAYMENT_DUE.value,
            dedupe_key=key,
            title=title,
            body=body,
        )
    if created:
        logger.info("Queued {} payment reminders", created)
    return created

async def run_scheduler(session_factory: async_sessionmaker[AsyncSession] = async_session) -> None:
    while True:
        try:
            async with session_factory() as session:
                await run_payment_checks(session)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Payment check failed")
        await asyncio.sleep(settings.scheduler_interval_seconds)

async def run_dispatcher(session_factory: async_sessionmaker[AsyncSession] = async_session) -> None:
    while True:
        try:
            await dispatcher.process_pending(session_factory)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Dispatcher iteration failed")
        await asyncio.sleep(settings.dispatcher_interval_seconds)
