import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user
from app.db.session import get_db
from app.schemas.sharing import (
    GroupCreate,
    GroupResponse,
    GroupUpdate,
    JoinGroupCode,
    MemberAdd,
    MemberResponse,
    MemberRoleUpdate,
    MemberShareUpdate,
    SharedSubCreate,
    SharedSubResponse,
    SharedSubUpdate,
)
from app.models.sharing import normalize_role, role_can_edit
from app.services.currency_service import get_exchange_rates
from app.services.sharing_service import SharingService

router = APIRouter(prefix="/groups", tags=["groups & sharing"])

def get_sharing_service(db: Annotated[AsyncSession, Depends(get_db)]) -> SharingService:
    return SharingService(db)

def _calc_sub_share(s, target_uid: str, member_count: int, rates: dict[str, float]) -> float:
    total = float(s.total_price or 0)
    sub_cur = (getattr(s, "currency", "UAH") or "UAH").upper()
    mode = getattr(s, "split_mode", "equal") or "equal"
    shares = getattr(s, "member_shares", None) or {}
    val = shares.get(target_uid)
    if mode == "percent" and val is not None:
        return round(total * float(val) / 100.0, 2)
    if mode == "currency" and val is not None:
        if isinstance(val, dict):
            amt = float(val.get("amount") or 0)
            m_cur = (val.get("currency") or sub_cur).upper()
            amt_uah = amt * rates.get(m_cur, 1.0)
            return round(amt_uah / max(rates.get(sub_cur, 1.0), 0.0001), 2)
        return round(float(val), 2)
    return round(total / max(member_count, 1), 2)

def _sub_out(s, *, member_count: int, my_uid: str, my_role: str | None, rates: dict[str, float]) -> SharedSubResponse:
    my_share_val = (
        _calc_sub_share(s, my_uid, member_count, rates) if my_uid else round(s.total_price / member_count, 2)
    )
    return SharedSubResponse(
        id=s.id,
        group_id=s.group_id,
        subscription_id=s.subscription_id,
        subscription_title=s.subscription_title,
        total_price=s.total_price,
        currency=s.currency,
        billing_period=s.billing_period,
        category=s.category,
        status=s.status,
        end_date=s.end_date,
        description=s.description,
        split_mode=s.split_mode,
        member_shares=s.member_shares,
        paid_user_ids=list(s.paid_user_ids or []),
        my_share=my_share_val,
        per_member_price_default=round(s.total_price / member_count, 2),
        access_level="write" if role_can_edit(my_role) else "read",
        shared_by_user_id=s.shared_by_user_id,
        next_payment_date=s.next_payment_date,
        created_at=s.created_at,
    )

async def _single_sub_out(service: SharingService, group_id: uuid.UUID, sub, user_id: uuid.UUID) -> SharedSubResponse:
    group = await service.get_group(group_id, user_id)
    rates = await get_exchange_rates()
    count = max(len(group.members), 1) if group else 1
    my_role = service.role_of(group, user_id) if group else None
    return _sub_out(sub, member_count=count, my_uid=str(user_id), my_role=my_role, rates=rates)

async def serialize_group(group, current_user_id: uuid.UUID | None = None) -> GroupResponse:
    rates = await get_exchange_rates()
    active_subs = [s for s in group.shared_subscriptions if (getattr(s, "status", "active") or "active") == "active"]
    total_spending = sum(
        float(s.total_price or 0) * rates.get((getattr(s, "currency", "UAH") or "UAH").upper(), 1.0)
        for s in active_subs
    )
    member_count = max(len(group.members), 1)
    me_str = str(current_user_id) if current_user_id else ""

    my_role: str | None = None
    if current_user_id:
        if group.owner_id == current_user_id:
            my_role = "owner"
        else:
            my_role = next((normalize_role(m.role) for m in group.members if m.user_id == current_user_id), None)

    custom_sum = sum(m.custom_share_uah for m in group.members if m.custom_share_uah is not None)
    remaining_sum = max(total_spending - custom_sum, 0.0)
    members_without_custom = [m for m in group.members if m.custom_share_uah is None]
    default_share = round(remaining_sum / len(members_without_custom), 2) if members_without_custom else 0.0

    members_out = []
    for m in group.members:
        calc_share = m.custom_share_uah if m.custom_share_uah is not None else default_share
        members_out.append(
            MemberResponse(
                id=m.id,
                group_id=m.group_id,
                user_id=m.user_id,
                user_email=m.user_email,
                user_name=m.user_name,
                role=normalize_role(m.role),
                custom_share_uah=m.custom_share_uah,
                calculated_share_uah=calc_share,
                has_paid_current_month=m.has_paid_current_month,
                last_paid_at=m.last_paid_at,
                joined_at=m.joined_at,
            )
        )

    my_total_share = 0.0
    shared_subs_out = []
    for s in group.shared_subscriptions:
        out = _sub_out(s, member_count=member_count, my_uid=me_str, my_role=my_role, rates=rates)
        if (getattr(s, "status", "active") or "active") == "active":
            my_total_share += (out.my_share or 0.0) * rates.get((s.currency or "UAH").upper(), 1.0)
        shared_subs_out.append(out)

    return GroupResponse(
        id=group.id,
        owner_id=group.owner_id,
        name=group.name,
        description=group.description,
        invite_code=group.invite_code if my_role == "owner" else None,
        my_role=my_role,
        created_at=group.created_at,
        total_group_spending=round(total_spending, 2),
        my_total_share_uah=round(my_total_share, 2),
        members=members_out,
        shared_subscriptions=shared_subs_out,
    )

@router.post("", response_model=GroupResponse, status_code=status.HTTP_201_CREATED)
async def create_group(
    data: GroupCreate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    group = await service.create_group(current_user.user_id, current_user.email, data, current_user.full_name)
    return await serialize_group(group, current_user.user_id)

@router.post("/join", response_model=GroupResponse)
async def join_group_by_code(
    data: JoinGroupCode,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    group = await service.join_by_invite_code(data.invite_code, current_user.user_id, current_user.email, current_user.full_name)
    if not group:
        raise HTTPException(status_code=404, detail="Invalid invite code or group not found")
    return await serialize_group(group, current_user.user_id)

@router.get("", response_model=list[GroupResponse])
async def list_groups(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    groups = await service.list_user_groups(current_user.user_id, current_user.full_name)
    return [await serialize_group(g, current_user.user_id) for g in groups]

@router.get("/{group_id}", response_model=GroupResponse)
async def get_group(
    group_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    group = await service.get_group(group_id, current_user.user_id)
    if not group:
        raise HTTPException(status_code=404, detail="Group not found or access denied")
    return await serialize_group(group, current_user.user_id)

@router.patch("/{group_id}/members/{target_user_id}/share", response_model=GroupResponse)
async def set_custom_share(
    group_id: uuid.UUID,
    target_user_id: uuid.UUID,
    data: MemberShareUpdate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    member = await service.set_member_custom_share(
        group_id, target_user_id, current_user.user_id, data.custom_share_uah
    )
    if not member:
        raise HTTPException(status_code=403, detail="Only owner can modify member shares")
    group = await service.get_group(group_id, current_user.user_id)
    return await serialize_group(group, current_user.user_id)

@router.patch("/{group_id}/pay", response_model=GroupResponse)
async def mark_group_member_payment(
    group_id: uuid.UUID,
    is_paid: bool,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    member = await service.set_member_payment_status(group_id, current_user.user_id, is_paid)
    if not member:
        raise HTTPException(status_code=404, detail="Member not found in group")
    group = await service.get_group(group_id, current_user.user_id)
    return await serialize_group(group, current_user.user_id)

@router.post("/{group_id}/members", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
async def add_member_directly(
    group_id: uuid.UUID,
    data: MemberAdd,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    member = await service.add_member(group_id, current_user.user_id, data)
    return MemberResponse.model_validate(member)

@router.patch("/{group_id}/members/{target_user_id}/role", response_model=GroupResponse)
async def change_member_role(
    group_id: uuid.UUID,
    target_user_id: uuid.UUID,
    data: MemberRoleUpdate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    """Змінити роль учасника: viewer (лише читання) <-> editor (читання та редагування). Тільки власник."""
    await service.set_member_role(group_id, target_user_id, current_user.user_id, data.role)
    group = await service.get_group(group_id, current_user.user_id)
    return await serialize_group(group, current_user.user_id)

@router.post("/{group_id}/subscriptions", response_model=SharedSubResponse, status_code=status.HTTP_201_CREATED)
async def share_subscription(
    group_id: uuid.UUID,
    data: SharedSubCreate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    """Додати підписку в групу. Owner та editor; viewer отримує 403."""
    sub = await service.share_subscription(group_id, current_user.user_id, data)
    return await _single_sub_out(service, group_id, sub, current_user.user_id)

@router.patch("/{group_id}/subscriptions/{shared_sub_id}", response_model=SharedSubResponse)
async def update_shared_subscription(
    group_id: uuid.UUID,
    shared_sub_id: uuid.UUID,
    data: SharedSubUpdate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    sub = await service.update_shared_subscription(group_id, shared_sub_id, current_user.user_id, data)
    return await _single_sub_out(service, group_id, sub, current_user.user_id)

@router.delete("/{group_id}/subscriptions/{shared_sub_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_shared_subscription(
    group_id: uuid.UUID,
    shared_sub_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    await service.delete_shared_subscription(group_id, shared_sub_id, current_user.user_id)
    return None

@router.patch("/{group_id}/subscriptions/{shared_sub_id}/pay", response_model=SharedSubResponse)
async def mark_shared_sub_payment(
    group_id: uuid.UUID,
    shared_sub_id: uuid.UUID,
    is_paid: bool,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    sub = await service.set_shared_sub_payment(group_id, shared_sub_id, current_user.user_id, is_paid)
    if not sub:
        raise HTTPException(status_code=404, detail="Shared subscription not found")
    return await _single_sub_out(service, group_id, sub, current_user.user_id)

@router.patch("/{group_id}", response_model=GroupResponse)
async def update_group(
    group_id: uuid.UUID,
    data: GroupUpdate,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    group = await service.update_group(group_id, current_user.user_id, data)
    if not group:
        raise HTTPException(status_code=403, detail="Only owner can edit group")
    return await serialize_group(group, current_user.user_id)

@router.delete("/{group_id}/members/{target_user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    group_id: uuid.UUID,
    target_user_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    ok = await service.remove_member(group_id, target_user_id, current_user.user_id)
    if not ok:
        raise HTTPException(status_code=403, detail="Only owner can remove other members")
    return None

@router.delete("/{group_id}/leave", status_code=status.HTTP_204_NO_CONTENT)
async def leave_group(
    group_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    ok = await service.leave_group(group_id, current_user.user_id)
    if not ok:
        raise HTTPException(status_code=400, detail="Owner cannot leave or user is not a member")
    return None

@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(
    group_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[SharingService, Depends(get_sharing_service)],
):
    ok = await service.delete_group(group_id, current_user.user_id)
    if not ok:
        raise HTTPException(status_code=403, detail="Only owner can delete group")
    return None
