import uuid
from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field

class SubscriptionBase(BaseModel):
    title: str = Field(..., max_length=120)
    description: str | None = None
    price: float = Field(..., gt=0)
    currency: str = Field(default="UAH", max_length=10)
    billing_period: str = Field(default="monthly")
    category: str = Field(default="Entertainment")
    next_payment_date: date
    end_date: date | None = None
    status: str = Field(default="active")
    is_active: bool = True

class SubscriptionCreate(SubscriptionBase):
    pass

class SubscriptionUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    price: float | None = Field(default=None, gt=0)
    currency: str | None = None
    billing_period: str | None = None
    category: str | None = None
    next_payment_date: date | None = None
    end_date: date | None = None
    status: str | None = None
    is_active: bool | None = None

class SubscriptionResponse(SubscriptionBase):
    id: uuid.UUID
    user_id: uuid.UUID
    price_uah: float | None = None
    is_paid_this_period: bool
    last_paid_at: datetime | None = None
    created_at: datetime
    is_shared: bool = False
    shared_sub_id: uuid.UUID | None = None
    group_id: uuid.UUID | None = None
    group_name: str | None = None
    group_role: str | None = None
    access_level: str | None = None
    total_price: float | None = None

    model_config = ConfigDict(from_attributes=True)

class BudgetUpdate(BaseModel):
    monthly_limit_uah: float = Field(..., gt=0)
    alert_threshold_percent: float = Field(default=90.0, gt=0, le=100)

class BudgetResponse(BaseModel):
    user_id: uuid.UUID
    monthly_limit_uah: float
    alert_threshold_percent: float
    current_monthly_spending: float
    is_limit_exceeded: bool

    model_config = ConfigDict(from_attributes=True)

class SpendingSummary(BaseModel):
    total_monthly_spending_uah: float
    active_subscriptions_count: int
    paused_subscriptions_count: int
    currency_rates: dict[str, float]
    spending_by_category: dict[str, float]
    upcoming_payments_next_7_days: list[SubscriptionResponse]
