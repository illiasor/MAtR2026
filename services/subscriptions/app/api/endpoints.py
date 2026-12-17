import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user
from app.core.events import EventPublisher
from app.db.session import get_db
from app.schemas.subscription import (
    BudgetResponse,
    BudgetUpdate,
    SpendingSummary,
    SubscriptionCreate,
    SubscriptionResponse,
    SubscriptionUpdate,
)
from app.services.currency_service import convert_to_uah
from app.services.sharing_client import fetch_shared_subscriptions
from app.services.subscription_service import SubscriptionService

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])

_publisher: EventPublisher | None = None

def set_publisher(pub: EventPublisher) -> None:
    global _publisher
    _publisher = pub

def get_subscription_service(db: Annotated[AsyncSession, Depends(get_db)]) -> SubscriptionService:
    return SubscriptionService(db, _publisher)

async def to_response_dto(sub) -> SubscriptionResponse:
    price_uah = await convert_to_uah(sub.price, sub.currency)
    return SubscriptionResponse(
        id=sub.id,
        user_id=sub.user_id,
        title=sub.title,
        description=sub.description,
        price=sub.price,
        currency=sub.currency,
        price_uah=price_uah,
        billing_period=sub.billing_period,
        category=sub.category,
        next_payment_date=sub.next_payment_date,
        end_date=sub.end_date,
        status=sub.status,
        is_active=sub.is_active,
        is_paid_this_period=sub.is_paid_this_period,
        last_paid_at=sub.last_paid_at,
        created_at=sub.created_at,
    )

@router.post("", response_model=SubscriptionResponse, status_code=status.HTTP_201_CREATED)
async def create_subscription(
    data: SubscriptionCreate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SubscriptionService, Depends(get_subscription_service)],
):
    """Створення підписки з підтримкою валют (USD, EUR, UAH) та статусу."""
    sub = await service.create(current_user.user_id, data)
    return await to_response_dto(sub)

@router.get("", response_model=list[SubscriptionResponse])
async def list_subscriptions(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SubscriptionService, Depends(get_subscription_service)],
    category: str | None = Query(None, description="Фільтр за категорією"),
    status: str | None = Query(None, description="Фільтр за статусом (active, paused, cancelled, shared)"),
):
    """Отримання списку підписок з автооновленням статусу оплати, спільними підписками з sharing та конвертацією в гривні."""
    shared_items: list[SubscriptionResponse] = []
    if status in (None, "active", "paused", "shared"):
        shared_items = await fetch_shared_subscriptions(current_user.token, current_user.user_id)
        if category:
            shared_items = [s for s in shared_items if s.category == category]
        if status in ("active", "paused"):
            shared_items = [s for s in shared_items if s.status == status]

    if status == "shared":
        return shared_items

    subs = await service.list_user_subscriptions(current_user.user_id, category, status)
    personal_dtos = [await to_response_dto(s) for s in subs]

    if not shared_items:
        return personal_dtos

    shared_by_id = {s.id: s for s in shared_items}
    merged: list[SubscriptionResponse] = []
    seen_ids: set[uuid.UUID] = set()
    for dto in personal_dtos:
        seen_ids.add(dto.id)
        if dto.id in shared_by_id:
            sh = shared_by_id[dto.id]
            dto.is_shared = True
            dto.shared_sub_id = sh.shared_sub_id
            dto.group_id = sh.group_id
            dto.group_name = sh.group_name
            dto.total_price = sh.total_price
        merged.append(dto)

    for sh in shared_items:
        if sh.id not in seen_ids:
            merged.append(sh)

    return merged

def _calc_monthly_multiplier(period_str: str | None) -> float:
    if not period_str or period_str == "monthly":
        return 1.0
    if period_str == "yearly":
        return 1.0 / 12.0
    if period_str == "weekly":
        return 4.33
    if period_str.startswith("custom:"):
        parts = period_str.split(":")
        n = max(float(parts[1]) if len(parts) > 1 else 1.0, 1.0)
        unit = parts[2] if len(parts) > 2 else "month"
        if unit == "day":
            return 30.44 / n
        if unit == "week":
            return 4.33 / n
        if unit == "month":
            return 1.0 / n
        if unit == "year":
            return 1.0 / (12.0 * n)
    return 1.0

@router.get("/analytics/summary", response_model=SpendingSummary)
async def get_spending_summary(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SubscriptionService, Depends(get_subscription_service)],
):
    """Зведена аналітика витрат у UAH за курсом НБУ з урахуванням особистих та спільних підписок."""
    data = await service.get_summary(current_user.user_id)
    personal_subs = await service.list_user_subscriptions(current_user.user_id)
    personal_ids = {s.id for s in personal_subs}

    shared_items = await fetch_shared_subscriptions(current_user.token, current_user.user_id)
    total_uah = float(data["total_monthly_spending_uah"])
    by_cat = dict(data["spending_by_category"])
    active_cnt = int(data["active_subscriptions_count"])
    paused_cnt = int(data["paused_subscriptions_count"])

    for sh in shared_items:
        if sh.id in personal_ids:
            continue
        if sh.status == "paused":
            paused_cnt += 1
            continue
        if sh.status == "cancelled":
            continue
        active_cnt += 1
        monthly_uah = float(sh.price_uah or 0.0) * _calc_monthly_multiplier(sh.billing_period)
        total_uah += monthly_uah
        by_cat[sh.category] = round(by_cat.get(sh.category, 0.0) + monthly_uah, 2)

    data["total_monthly_spending_uah"] = round(total_uah, 2)
    data["spending_by_category"] = by_cat
    data["active_subscriptions_count"] = active_cnt
    data["paused_subscriptions_count"] = paused_cnt
    upcoming_dtos = [await to_response_dto(s) for s in data["upcoming_payments_next_7_days"]]
    data["upcoming_payments_next_7_days"] = upcoming_dtos
    return data

@router.patch("/{subscription_id}/pay", response_model=SubscriptionResponse)
async def mark_payment(
    subscription_id: uuid.UUID,
    is_paid: bool,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SubscriptionService, Depends(get_subscription_service)],
):
    """Позначити підписку галочкою оплати (або зняти її вручну)."""
    sub = await service.set_payment_status(subscription_id, current_user.user_id, is_paid)
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return await to_response_dto(sub)

@router.patch("/{subscription_id}/status", response_model=SubscriptionResponse)
async def change_status(
    subscription_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SubscriptionService, Depends(get_subscription_service)],
    new_status: str = Query(..., pattern="^(active|paused|cancelled)$"),
):
    """Поставити підписку на паузу (paused) або відновити (active)."""
    sub = await service.set_subscription_status(subscription_id, current_user.user_id, new_status)
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return await to_response_dto(sub)

@router.get("/budget", response_model=BudgetResponse)
async def get_budget(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SubscriptionService, Depends(get_subscription_service)],
):
    budget = await service.get_or_create_budget(current_user.user_id)
    summary = await service.get_summary(current_user.user_id)
    spending = summary["total_monthly_spending_uah"]
    return BudgetResponse(
        user_id=budget.user_id,
        monthly_limit_uah=budget.monthly_limit_uah,
        alert_threshold_percent=budget.alert_threshold_percent,
        current_monthly_spending=spending,
        is_limit_exceeded=spending >= budget.monthly_limit_uah,
    )

@router.put("/budget", response_model=BudgetResponse)
async def update_budget(
    data: BudgetUpdate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SubscriptionService, Depends(get_subscription_service)],
):
    budget = await service.update_budget(
        current_user.user_id, data.monthly_limit_uah, data.alert_threshold_percent
    )
    summary = await service.get_summary(current_user.user_id)
    spending = summary["total_monthly_spending_uah"]
    return BudgetResponse(
        user_id=budget.user_id,
        monthly_limit_uah=budget.monthly_limit_uah,
        alert_threshold_percent=budget.alert_threshold_percent,
        current_monthly_spending=spending,
        is_limit_exceeded=spending >= budget.monthly_limit_uah,
    )

@router.get("/{subscription_id}", response_model=SubscriptionResponse)
async def get_subscription(
    subscription_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SubscriptionService, Depends(get_subscription_service)],
):
    sub = await service.get_by_id(subscription_id, current_user.user_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return await to_response_dto(sub)

@router.put("/{subscription_id}", response_model=SubscriptionResponse)
async def update_subscription(
    subscription_id: uuid.UUID,
    data: SubscriptionUpdate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SubscriptionService, Depends(get_subscription_service)],
):
    sub = await service.update(subscription_id, current_user.user_id, data)
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return await to_response_dto(sub)

@router.delete("/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_subscription(
    subscription_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SubscriptionService, Depends(get_subscription_service)],
):
    ok = await service.delete(subscription_id, current_user.user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return None
