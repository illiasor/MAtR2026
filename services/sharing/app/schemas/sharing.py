import uuid
from datetime import date, datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

class MemberResponse(BaseModel):
    id: uuid.UUID
    group_id: uuid.UUID
    user_id: uuid.UUID
    user_email: str
    user_name: str | None = None
    role: str
    custom_share_uah: float | None = None
    calculated_share_uah: float | None = None
    has_paid_current_month: bool
    last_paid_at: datetime | None = None
    joined_at: datetime

    model_config = ConfigDict(from_attributes=True)

AssignableRole = Literal["editor", "viewer"]

class MemberAdd(BaseModel):
    user_id: uuid.UUID
    user_email: str
    user_name: str | None = Field(default=None, max_length=255)
    role: AssignableRole = "viewer"
    custom_share_uah: float | None = None

class MemberRoleUpdate(BaseModel):
    role: AssignableRole

class JoinGroupCode(BaseModel):
    invite_code: str = Field(..., max_length=16)

class MemberShareUpdate(BaseModel):
    custom_share_uah: float | None = Field(default=None, ge=0)

class SharedSubCreate(BaseModel):
    subscription_id: uuid.UUID
    subscription_title: str
    total_price: float = Field(..., gt=0)
    currency: str = "UAH"
    billing_period: str = "monthly"
    category: str = "Розваги"
    status: str = "active"
    end_date: date | None = None
    description: str | None = None
    access_level: str = "read"
    next_payment_date: date | None = None
    split_mode: str = "equal"
    member_shares: dict[str, Any] | None = None

class SharedSubUpdate(BaseModel):
    subscription_title: str | None = None
    total_price: float | None = Field(default=None, gt=0)
    currency: str | None = None
    billing_period: str | None = None
    category: str | None = None
    status: str | None = None
    end_date: date | None = None
    description: str | None = None
    access_level: str | None = None
    next_payment_date: date | None = None
    split_mode: str | None = None
    member_shares: dict[str, Any] | None = None

class SharedSubResponse(BaseModel):
    id: uuid.UUID
    group_id: uuid.UUID
    subscription_id: uuid.UUID
    subscription_title: str
    total_price: float
    currency: str = "UAH"
    billing_period: str = "monthly"
    category: str = "Розваги"
    status: str = "active"
    end_date: date | None = None
    description: str | None = None
    split_mode: str = "equal"
    member_shares: dict[str, Any] | None = None
    paid_user_ids: list[str] = []
    my_share: float | None = None
    per_member_price_default: float
    access_level: str
    shared_by_user_id: uuid.UUID
    next_payment_date: date | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class GroupCreate(BaseModel):
    name: str = Field(..., max_length=120)
    description: str | None = None

class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = None

class GroupResponse(BaseModel):
    id: uuid.UUID
    owner_id: uuid.UUID
    name: str
    description: str | None
    invite_code: str | None = None
    my_role: str | None = None
    created_at: datetime
    total_group_spending: float
    my_total_share_uah: float | None = None
    members: list[MemberResponse] = []
    shared_subscriptions: list[SharedSubResponse] = []

    model_config = ConfigDict(from_attributes=True)
