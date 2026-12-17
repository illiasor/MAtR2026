from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.notification import Notification, NotificationType, UserContact
from app.schemas import (
    NotificationOut,
    PreferencesOut,
    PreferencesUpdate,
    TelegramLinkOut,
)
from app.services import dispatcher, templates
from app.services.handlers import upsert_contact
from app.services.telegram_bot import create_link_token
import uuid
from datetime import date, datetime, timezone

try:
    from datetime import UTC
except ImportError:
    UTC = timezone.utc

router = APIRouter(prefix="/notifications", tags=["notifications"])

DbDep = Annotated[AsyncSession, Depends(get_db)]
UserDep = Annotated[CurrentUser, Depends(get_current_user)]

def _prefs(c: UserContact) -> PreferencesOut:
    return PreferencesOut(
        email=c.email,
        email_enabled=c.email_enabled,
        telegram_linked=c.telegram_chat_id is not None,
        telegram_username=c.telegram_username,
        telegram_enabled=c.telegram_enabled,
        notify_payments=c.notify_payments,
        notify_limits=c.notify_limits,
        days_before=c.days_before or [],
    )

async def _contact(db: AsyncSession, user: CurrentUser) -> UserContact:
    return await upsert_contact(db, user.user_id, user.email or None, None)

@router.get("/preferences", response_model=PreferencesOut)
async def get_preferences(db: DbDep, user: UserDep):
    return _prefs(await _contact(db, user))

@router.put("/preferences", response_model=PreferencesOut)
async def update_preferences(data: PreferencesUpdate, db: DbDep, user: UserDep):
    contact = await _contact(db, user)
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(contact, field, value)
    await db.commit()
    await db.refresh(contact)
    return _prefs(contact)

@router.post("/telegram/link", response_model=TelegramLinkOut)
async def telegram_link(db: DbDep, user: UserDep):
    """Повертає deep-link на бота. Користувач натискає його й тисне Start — чат прив'язується до акаунта."""
    if not settings.telegram_bot_token or not settings.telegram_bot_username:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Telegram bot is not configured")
    await _contact(db, user)
    token, expires = await create_link_token(db, user.user_id)
    return TelegramLinkOut(
        url=f"https://t.me/{settings.telegram_bot_username}?start={token}", token=token, expires_at=expires
    )

@router.delete("/telegram", status_code=status.HTTP_204_NO_CONTENT)
async def telegram_unlink(db: DbDep, user: UserDep):
    contact = await _contact(db, user)
    contact.telegram_chat_id = None
    contact.telegram_username = None
    await db.commit()

@router.get("/history", response_model=list[NotificationOut])
async def history(db: DbDep, user: UserDep, limit: int = Query(50, ge=1, le=200)):
    rows = await db.scalars(
        select(Notification)
        .where(Notification.user_id == user.user_id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    return list(rows.all())

@router.post("/test", status_code=status.HTTP_202_ACCEPTED)
async def send_test(db: DbDep, user: UserDep):
    """Надсилає тестове повідомлення в усі активні канали."""
    await _contact(db, user)
    title, body = templates.test_message()
    key = f"test:{user.user_id}:{uuid.uuid4()}"
    queued = await dispatcher.enqueue(
        db, user_id=user.user_id, type_=NotificationType.TEST.value, dedupe_key=key, title=title, body=body
    )
    if queued == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "No active channels: enable email or link Telegram first")
    return {"queued": queued}
