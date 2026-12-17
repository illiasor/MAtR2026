"""Мінімальний Telegram-бот на long polling: прив'язка акаунта через /start <token>."""

import asyncio
import secrets
from datetime import date, datetime, timezone, timedelta
try:
    from datetime import UTC
except ImportError:
    UTC = timezone.utc
from urllib.parse import quote

import httpx
from loguru import logger
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.db.session import async_session
from app.models.notification import TelegramLinkToken, UserContact
from app.services.channels import DeliveryError, telegram_api
import uuid

WELCOME = (
    "Привіт! Я бот SunSub 👋\n"
    "Щоб отримувати сповіщення, відкрийте SunSub → Налаштування → Telegram і натисніть «Підключити» — "
    "ви потрапите сюди за персональним посиланням."
)

async def create_link_token(session: AsyncSession, user_id: uuid.UUID) -> tuple[str, datetime]:
    await session.execute(delete(TelegramLinkToken).where(TelegramLinkToken.user_id == user_id))
    token = secrets.token_urlsafe(16)
    expires = datetime.now(UTC) + timedelta(minutes=settings.telegram_link_ttl_minutes)
    session.add(TelegramLinkToken(token=token, user_id=user_id, expires_at=expires))
    await session.commit()
    return token, expires

async def link_chat(session: AsyncSession, token: str, chat_id: int, username: str | None) -> bool:
    row = await session.get(TelegramLinkToken, token)
    if row is None:
        return False
    expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
    if expires < datetime.now(UTC):
        await session.delete(row)
        await session.commit()
        return False

    await session.execute(
        update(UserContact).where(UserContact.telegram_chat_id == chat_id).values(telegram_chat_id=None)
    )
    contact = await session.get(UserContact, row.user_id)
    if contact is None:
        contact = UserContact(user_id=row.user_id, days_before=list(settings.default_days_before))
        session.add(contact)
    contact.telegram_chat_id = chat_id
    contact.telegram_username = username
    contact.telegram_enabled = True
    await session.delete(row)
    await session.commit()
    return True

async def _reply(chat_id: int, text: str) -> None:
    try:
        await telegram_api("sendMessage", chat_id=chat_id, text=text)
    except DeliveryError as e:
        logger.warning("Bot reply failed: {}", e)

async def handle_update(session_factory: async_sessionmaker[AsyncSession], update_: dict) -> None:
    msg = update_.get("message") or {}
    chat = msg.get("chat") or {}
    text = (msg.get("text") or "").strip()
    if not text or chat.get("type") != "private":
        return
    chat_id = chat["id"]
    username = (msg.get("from") or {}).get("username")
    cmd, _, arg = text.partition(" ")
    cmd = cmd.split("@")[0].lower()

    async with session_factory() as session:
        if cmd == "/start" and arg.strip():
            ok = await link_chat(session, arg.strip(), chat_id, username)
            await _reply(
                chat_id,
                "✅ Готово! Сповіщення SunSub підключено до цього чату.\n/stop — вимкнути."
                if ok
                else "Посилання недійсне або застаріло. Згенеруйте нове в налаштуваннях SunSub.",
            )
        elif cmd == "/start":
            await _reply(chat_id, WELCOME)
        elif cmd == "/stop":
            await session.execute(
                update(UserContact).where(UserContact.telegram_chat_id == chat_id).values(telegram_enabled=False)
            )
            await session.commit()
            await _reply(chat_id, "Сповіщення в Telegram вимкнено. Увімкнути знову можна в налаштуваннях SunSub.")

async def run_bot(session_factory: async_sessionmaker[AsyncSession] = async_session) -> None:
    if not settings.telegram_bot_token:
        logger.warning("TELEGRAM_BOT_TOKEN is empty: Telegram bot disabled")
        return
    offset = 0
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/getUpdates"
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
        while True:
            try:
                resp = await client.get(url, params={"timeout": 30, "offset": offset, "allowed_updates": '["message"]'})
                data = resp.json()
                if not data.get("ok"):
                    logger.error("getUpdates error: {}", data)
                    await asyncio.sleep(10)
                    continue
                for upd in data["result"]:
                    offset = upd["update_id"] + 1
                    try:
                        await handle_update(session_factory, upd)
                    except Exception:
                        logger.exception("Failed to handle telegram update")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning("Telegram polling error: {}", e)
                await asyncio.sleep(5)
