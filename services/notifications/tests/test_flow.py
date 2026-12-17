import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.models.notification import Notification, SubscriptionSnapshot, UserContact
from app.services import channels, dispatcher, scheduler
from app.services.handlers import handle_event

USER = str(uuid.uuid4())
TZ = ZoneInfo("Europe/Kyiv")

@pytest.fixture
def outbox(monkeypatch):
    sent = []

    async def fake_email(to, title, body):
        sent.append(("email", to, title))

    async def fake_tg(chat_id, title, body):
        sent.append(("telegram", chat_id, title))

    monkeypatch.setattr(channels, "send_email", fake_email)
    monkeypatch.setattr(channels, "send_telegram", fake_tg)
    return sent

async def register(sf, chat_id=None):
    await handle_event(sf, "user.registered", {"user_id": USER, "email": "a@b.ua", "full_name": "Test"})
    if chat_id:
        async with sf() as s:
            c = await s.get(UserContact, uuid.UUID(USER))
            c.telegram_chat_id = chat_id
            await s.commit()

def sub_event(next_date: date, **extra):
    return {
        "subscription_id": SUB_ID,
        "user_id": USER,
        "title": "Netflix",
        "price": 9.99,
        "currency": "USD",
        "billing_period": "monthly",
        "next_payment_date": next_date.isoformat(),
        "status": "active",
        "is_paid_this_period": False,
        **extra,
    }

SUB_ID = str(uuid.uuid4())

async def test_limit_exceeded_sent_to_both_channels_and_deduped(session_factory, outbox):
    await register(session_factory, chat_id=111)
    ev = {"user_id": USER, "monthly_limit": 1000, "current_spending": 1200, "exceeded_by": 200,
          "occurred_at": "2026-11-20T10:00:00+00:00"}
    await handle_event(session_factory, "limit.exceeded", ev)
    await handle_event(session_factory, "limit.exceeded", ev)
    assert sorted(o[0] for o in outbox) == ["email", "telegram"]

    await handle_event(session_factory, "limit.exceeded", {**ev, "monthly_limit": 1100, "exceeded_by": 100})
    assert len(outbox) == 4

async def test_payment_reminder_windows(session_factory, outbox):
    await register(session_factory, chat_id=111)
    now = datetime(2026, 11, 22, 10, 0, tzinfo=TZ)
    await handle_event(session_factory, "subscription.created", sub_event(date(2026, 11, 25)))

    async with session_factory() as s:
        assert await scheduler.run_payment_checks(s, now=now) == 2
        assert await scheduler.run_payment_checks(s, now=now) == 0
        assert await scheduler.run_payment_checks(s, now=now.replace(hour=3, day=24)) == 0
        assert await scheduler.run_payment_checks(s, now=now.replace(day=23)) == 0
        assert await scheduler.run_payment_checks(s, now=now.replace(day=24)) == 2

    assert await dispatcher.process_pending(session_factory) == 4
    assert len(outbox) == 4

async def test_paid_or_paused_subscription_not_reminded(session_factory, outbox):
    await register(session_factory)
    now = datetime(2026, 11, 22, 10, 0, tzinfo=TZ)
    await handle_event(session_factory, "subscription.created", sub_event(date(2026, 11, 25)))
    await handle_event(session_factory, "subscription.updated", sub_event(date(2026, 11, 25), is_paid_this_period=True))
    async with session_factory() as s:
        assert await scheduler.run_payment_checks(s, now=now) == 0

    await handle_event(session_factory, "subscription.updated", sub_event(date(2026, 11, 25), is_paid_this_period=False))
    await handle_event(session_factory, "subscription.updated", sub_event(date(2026, 11, 25), status="paused"))
    async with session_factory() as s:
        assert await scheduler.run_payment_checks(s, now=now) == 0

async def test_user_preferences_respected(session_factory, outbox):
    await register(session_factory, chat_id=111)
    async with session_factory() as s:
        c = await s.get(UserContact, uuid.UUID(USER))
        c.email_enabled = False
        await s.commit()
    await handle_event(session_factory, "limit.exceeded",
                       {"user_id": USER, "monthly_limit": 500, "current_spending": 600, "exceeded_by": 100})
    assert [o[0] for o in outbox] == ["telegram"]

async def test_retry_then_permanent_skip(session_factory, monkeypatch):
    await register(session_factory, chat_id=111)
    calls = {"n": 0}

    async def flaky(chat_id, title, body):
        calls["n"] += 1
        raise channels.DeliveryError("telegram 429: slow down")

    async def blocked(chat_id, title, body):
        raise channels.DeliveryError("telegram 403: bot was blocked", permanent=True)

    monkeypatch.setattr(channels, "send_email", lambda *a, **k: _noop())
    monkeypatch.setattr(channels, "send_telegram", flaky)
    await handle_event(session_factory, "limit.exceeded",
                       {"user_id": USER, "monthly_limit": 500, "current_spending": 600, "exceeded_by": 100})
    async with session_factory() as s:
        n = (await s.scalars(select(Notification).where(Notification.channel == "telegram"))).one()
        assert n.status == "pending" and n.attempts == 1 and n.next_attempt_at is not None

        assert await dispatcher.process_pending(session_factory) == 0

        n.next_attempt_at = datetime(2020, 1, 1)
        await s.commit()
    monkeypatch.setattr(channels, "send_telegram", blocked)
    await dispatcher.process_pending(session_factory)
    async with session_factory() as s:
        n = (await s.scalars(select(Notification).where(Notification.channel == "telegram"))).one()
        assert n.status == "skipped"
        assert (await s.get(UserContact, uuid.UUID(USER))).telegram_chat_id is None

async def _noop():
    return None

async def test_subscription_deleted_removes_snapshot(session_factory):
    await register(session_factory)
    await handle_event(session_factory, "subscription.created", sub_event(date(2026, 12, 1)))
    await handle_event(session_factory, "subscription.deleted", {"subscription_id": SUB_ID, "user_id": USER})
    async with session_factory() as s:
        assert (await s.scalars(select(SubscriptionSnapshot))).all() == []
