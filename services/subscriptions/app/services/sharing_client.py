import uuid
from datetime import date, datetime

import httpx
from loguru import logger

from app.core.config import settings
from app.schemas.subscription import SubscriptionResponse
from app.services.currency_service import convert_to_uah, get_exchange_rates

async def fetch_shared_subscriptions(
    token: str, current_user_id: uuid.UUID
) -> list[SubscriptionResponse]:
    """Отримує спільні підписки користувача із сервісу sharing (/api/v1/groups)."""
    if not token:
        return []

    url = f"{settings.sharing_service_url.rstrip('/')}/api/v1/groups"
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {token}"})
            if resp.status_code != 200:
                logger.warning(f"Sharing service returned {resp.status_code}")
                return []
            groups = resp.json()
    except Exception as e:
        logger.warning(f"Failed to fetch shared subscriptions from sharing service: {e}")
        return []

    result: list[SubscriptionResponse] = []
    for g in groups:
        members = g.get("members") or []
        shared_subs = g.get("shared_subscriptions") or []
        if not shared_subs:
            continue

        my_member = next(
            (m for m in members if str(m.get("user_id")) == str(current_user_id)),
            None,
        )
        member_count = max(len(members), 1)
        is_paid = bool(my_member.get("has_paid_current_month", False)) if my_member else False

        rates = await get_exchange_rates()
        for s in shared_subs:
            total_price = float(s.get("total_price") or 0)
            sub_cur = (s.get("currency") or "UAH").upper()
            split_mode = s.get("split_mode") or "equal"
            member_shares = s.get("member_shares") or {}
            my_val = member_shares.get(str(current_user_id))

            if split_mode == "percent" and my_val is not None:
                my_share = total_price * float(my_val) / 100.0
            elif split_mode == "currency" and my_val is not None:
                if isinstance(my_val, dict):
                    amt = float(my_val.get("amount") or 0)
                    m_cur = (my_val.get("currency") or sub_cur).upper()
                    amt_uah = amt * rates.get(m_cur, 1.0)
                    my_share = amt_uah / max(rates.get(sub_cur, 1.0), 0.0001)
                else:
                    my_share = float(my_val)
            elif len(shared_subs) == 1 and my_member and my_member.get("calculated_share_uah") is not None:
                my_share = float(my_member["calculated_share_uah"]) / max(rates.get(sub_cur, 1.0), 0.0001)
            else:
                my_share = float(s.get("per_member_price_default") or round(total_price / member_count, 2))

            my_share_uah = round(my_share * rates.get(sub_cur, 1.0), 2)
            next_date_raw = s.get("next_payment_date")
            next_date = date.fromisoformat(next_date_raw) if next_date_raw else date.today()
            end_date_raw = s.get("end_date")
            end_date_val = date.fromisoformat(end_date_raw) if end_date_raw else None
            created_raw = s.get("created_at")
            created_at = datetime.fromisoformat(created_raw) if created_raw else datetime.now()
            paid_ids = [str(x) for x in (s.get("paid_user_ids") or [])]
            sub_is_paid = (str(current_user_id) in paid_ids) if paid_ids else is_paid
            sub_status = s.get("status") or "active"

            result.append(
                SubscriptionResponse(
                    id=uuid.UUID(str(s["subscription_id"])),
                    user_id=current_user_id,
                    title=s["subscription_title"],
                    description=s.get("description"),
                    price=round(my_share, 2),
                    currency=sub_cur,
                    price_uah=my_share_uah,
                    billing_period=s.get("billing_period") or "monthly",
                    category=s.get("category") or "Спільні",
                    next_payment_date=next_date,
                    end_date=end_date_val,
                    status=sub_status,
                    is_active=sub_status == "active",
                    is_paid_this_period=sub_is_paid,
                    last_paid_at=None,
                    created_at=created_at,
                    is_shared=True,
                    shared_sub_id=uuid.UUID(str(s["id"])),
                    group_id=uuid.UUID(str(g["id"])),
                    group_name=g["name"],
                    group_role=my_member.get("role") if my_member else "member",
                    access_level=s.get("access_level") or "read",
                    total_price=round(total_price, 2),
                )
            )
    return result
