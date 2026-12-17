import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import EventPublisher
from app.models.subscription import Subscription, SubscriptionStatus, UserBudget
from app.schemas.subscription import SubscriptionCreate, SubscriptionUpdate
from app.services.currency_service import convert_to_uah, get_exchange_rates

class SubscriptionService:
    def __init__(self, db: AsyncSession, publisher: EventPublisher | None = None):
        self.db = db
        self.publisher = publisher

    async def _auto_refresh_payment_status(self, sub: Subscription) -> None:
        """Якщо настала або минула дата списання, а позначка оплати стояла за минулий період — знімаємо її"""
        today = date.today()
        if sub.next_payment_date <= today and sub.is_paid_this_period:
            if sub.last_paid_at and sub.last_paid_at.date() < sub.next_payment_date:
                sub.is_paid_this_period = False
                await self.db.commit()

    async def create(self, user_id: uuid.UUID, data: SubscriptionCreate) -> Subscription:
        sub = Subscription(
            user_id=user_id,
            title=data.title,
            description=data.description,
            price=data.price,
            currency=data.currency.upper(),
            billing_period=data.billing_period,
            category=data.category,
            next_payment_date=data.next_payment_date,
            end_date=data.end_date,
            status=data.status,
            is_active=data.is_active,
            is_paid_this_period=False,
        )
        self.db.add(sub)
        await self.db.commit()
        await self.db.refresh(sub)

        if self.publisher:
            await self.publisher.publish(
                "subscription.created",
                {
                    "subscription_id": str(sub.id),
                    "user_id": str(user_id),
                    "title": sub.title,
                    "price": sub.price,
                    "currency": sub.currency,
                    "billing_period": sub.billing_period,
                    "category": sub.category,
                    "status": sub.status,
                    "is_paid_this_period": sub.is_paid_this_period,
                    "next_payment_date": sub.next_payment_date.isoformat(),
                },
            )
            await self.check_and_notify_budget(user_id)

        return sub

    async def list_user_subscriptions(
        self,
        user_id: uuid.UUID,
        category: str | None = None,
        status: str | None = None,
    ) -> list[Subscription]:
        query = select(Subscription).where(Subscription.user_id == user_id)
        if category:
            query = query.where(Subscription.category == category)
        if status:
            query = query.where(Subscription.status == status)

        query = query.order_by(Subscription.next_payment_date.asc())
        result = await self.db.execute(query)
        subs = list(result.scalars().all())

        for s in subs:
            await self._auto_refresh_payment_status(s)

        return subs

    async def get_by_id(self, subscription_id: uuid.UUID, user_id: uuid.UUID) -> Subscription | None:
        query = select(Subscription).where(
            Subscription.id == subscription_id, Subscription.user_id == user_id
        )
        result = await self.db.execute(query)
        sub = result.scalar_one_or_none()
        if sub:
            await self._auto_refresh_payment_status(sub)
        return sub

    async def update(
        self, subscription_id: uuid.UUID, user_id: uuid.UUID, data: SubscriptionUpdate
    ) -> Subscription | None:
        sub = await self.get_by_id(subscription_id, user_id)
        if not sub:
            return None

        update_dict = data.model_dump(exclude_unset=True)
        if "currency" in update_dict and update_dict["currency"]:
            update_dict["currency"] = update_dict["currency"].upper()

        for field, value in update_dict.items():
            setattr(sub, field, value)

        await self.db.commit()
        await self.db.refresh(sub)

        if self.publisher:
            await self.publisher.publish(
                "subscription.updated",
                {
                    "subscription_id": str(sub.id),
                    "user_id": str(user_id),
                    "title": sub.title,
                    "price": sub.price,
                    "status": sub.status,
                },
            )
            await self.check_and_notify_budget(user_id)

        return sub

    async def set_payment_status(
        self, subscription_id: uuid.UUID, user_id: uuid.UUID, is_paid: bool
    ) -> Subscription | None:
        """Встановлення галочки оплати вручну"""
        sub = await self.get_by_id(subscription_id, user_id)
        if not sub:
            return None

        sub.is_paid_this_period = is_paid
        sub.last_paid_at = datetime.now(UTC) if is_paid else None
        await self.db.commit()
        await self.db.refresh(sub)
        return sub

    async def set_subscription_status(
        self, subscription_id: uuid.UUID, user_id: uuid.UUID, new_status: str
    ) -> Subscription | None:
        """Перемикання статусу: active / paused / cancelled"""
        sub = await self.get_by_id(subscription_id, user_id)
        if not sub:
            return None

        sub.status = new_status
        await self.db.commit()
        await self.db.refresh(sub)
        await self.check_and_notify_budget(user_id)
        return sub

    async def delete(self, subscription_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        sub = await self.get_by_id(subscription_id, user_id)
        if not sub:
            return False

        await self.db.delete(sub)
        await self.db.commit()

        if self.publisher:
            await self.publisher.publish(
                "subscription.deleted",
                {"subscription_id": str(subscription_id), "user_id": str(user_id)},
            )
        return True

    async def get_summary(self, user_id: uuid.UUID) -> dict:
        subs = await self.list_user_subscriptions(user_id)
        total_monthly_uah = 0.0
        by_category_uah: dict[str, float] = {}
        upcoming_7_days: list[Subscription] = []
        active_count = 0
        paused_count = 0

        today = date.today()
        seven_days_later = today + timedelta(days=7)

        for s in subs:
            if s.status == SubscriptionStatus.PAUSED.value:
                paused_count += 1
                continue

            if s.status == SubscriptionStatus.CANCELLED.value:
                continue

            active_count += 1
            price_in_uah = await convert_to_uah(s.price, s.currency)
            monthly_cost = price_in_uah
            if s.billing_period == "yearly":
                monthly_cost = price_in_uah / 12.0
            elif s.billing_period == "weekly":
                monthly_cost = price_in_uah * 4.33

            total_monthly_uah += monthly_cost
            by_category_uah[s.category] = by_category_uah.get(s.category, 0.0) + monthly_cost

            if today <= s.next_payment_date <= seven_days_later:
                upcoming_7_days.append(s)

        rates = await get_exchange_rates()
        return {
            "total_monthly_spending_uah": round(total_monthly_uah, 2),
            "active_subscriptions_count": active_count,
            "paused_subscriptions_count": paused_count,
            "currency_rates": rates,
            "spending_by_category": {k: round(v, 2) for k, v in by_category_uah.items()},
            "upcoming_payments_next_7_days": upcoming_7_days,
        }

    async def get_or_create_budget(self, user_id: uuid.UUID) -> UserBudget:
        query = select(UserBudget).where(UserBudget.user_id == user_id)
        result = await self.db.execute(query)
        budget = result.scalar_one_or_none()
        if not budget:
            budget = UserBudget(user_id=user_id, monthly_limit_uah=1500.0, alert_threshold_percent=90.0)
            self.db.add(budget)
            await self.db.commit()
            await self.db.refresh(budget)
        return budget

    async def update_budget(
        self, user_id: uuid.UUID, limit: float, threshold_percent: float
    ) -> UserBudget:
        budget = await self.get_or_create_budget(user_id)
        budget.monthly_limit_uah = limit
        budget.alert_threshold_percent = threshold_percent
        await self.db.commit()
        await self.db.refresh(budget)
        await self.check_and_notify_budget(user_id)
        return budget

    async def check_and_notify_budget(self, user_id: uuid.UUID) -> None:
        """Функція місячного ліміту вимкнена (у UI не використовується)."""
        return None
