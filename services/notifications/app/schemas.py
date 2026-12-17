import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings

class PreferencesOut(BaseModel):
    email: str | None
    email_enabled: bool
    telegram_linked: bool
    telegram_username: str | None
    telegram_enabled: bool
    notify_payments: bool
    notify_limits: bool
    days_before: list[int]

class PreferencesUpdate(BaseModel):
    email_enabled: bool | None = None
    telegram_enabled: bool | None = None
    notify_payments: bool | None = None
    notify_limits: bool | None = None
    days_before: list[int] | None = Field(default=None, max_length=6)

    @field_validator("days_before")
    @classmethod
    def _check_days(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return v
        if any(d < 0 or d > settings.max_days_before for d in v):
            raise ValueError(f"days_before values must be in 0..{settings.max_days_before}")
        return sorted(set(v), reverse=True)

class TelegramLinkOut(BaseModel):
    url: str
    token: str
    expires_at: datetime

class NotificationOut(BaseModel):
    id: uuid.UUID
    type: str
    channel: str
    title: str
    body: str
    status: str
    created_at: datetime
    sent_at: datetime | None

    model_config = ConfigDict(from_attributes=True)
