"""Канали доставки: email (SMTP) і Telegram (Bot API через httpx)."""

import html
from email.message import EmailMessage

import aiosmtplib
import httpx
from loguru import logger

from app.core.config import settings

class DeliveryError(Exception):
    """permanent=True — повторні спроби безглузді (бот заблоковано, невалідна адреса)."""

    def __init__(self, message: str, permanent: bool = False):
        super().__init__(message)
        self.permanent = permanent

def render_email_html(title: str, body: str) -> str:
    lines = "".join(f"<p style='margin:0 0 8px'>{html.escape(l)}</p>" for l in body.splitlines() if l.strip())
    return (
        "<div style='font-family:Arial,sans-serif;max-width:480px'>"
        f"<h2 style='margin:0 0 12px'>{html.escape(title)}</h2>{lines}"
        "<hr style='border:none;border-top:1px solid #eee'>"
        "<p style='color:#888;font-size:12px'>SunSub — керування підписками</p></div>"
    )

def render_telegram_html(title: str, body: str) -> str:
    return f"<b>{html.escape(title)}</b>\n\n{html.escape(body)}"

async def send_email(to: str, title: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = title
    msg.set_content(f"{title}\n\n{body}")
    msg.add_alternative(render_email_html(title, body), subtype="html")
    try:
        await aiosmtplib.send(
            msg,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_user or None,
            password=settings.smtp_password or None,
            start_tls=settings.smtp_starttls,
            use_tls=settings.smtp_ssl,
            timeout=15,
        )
    except aiosmtplib.SMTPRecipientsRefused as e:
        raise DeliveryError(f"recipient refused: {e}", permanent=True) from e
    except Exception as e:
        raise DeliveryError(f"smtp error: {e}") from e

async def telegram_api(method: str, **params) -> dict:
    if not settings.telegram_bot_token:
        raise DeliveryError("TELEGRAM_BOT_TOKEN is not configured", permanent=True)
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/{method}"
    async with httpx.AsyncClient(timeout=httpx.Timeout(40.0, connect=10.0)) as client:
        resp = await client.post(url, json=params)
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code == 200 and data.get("ok"):
        return data
    desc = data.get("description", resp.text[:200])
    permanent = resp.status_code in (400, 403)
    raise DeliveryError(f"telegram {resp.status_code}: {desc}", permanent=permanent)

async def send_telegram(chat_id: int, title: str, body: str) -> None:
    await telegram_api(
        "sendMessage",
        chat_id=chat_id,
        text=render_telegram_html(title, body),
        parse_mode="HTML",
        disable_web_page_preview=True,
    )
    logger.debug("telegram message sent to chat {}", chat_id)
