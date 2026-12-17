import uuid
from datetime import UTC, date, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.sharing import (
    GroupMember,
    MemberRole,
    ShareGroup,
    SharedSubscription,
    generate_invite_code,
    normalize_role,
    role_can_edit,
)
from app.schemas.sharing import GroupCreate, GroupUpdate, MemberAdd, SharedSubCreate, SharedSubUpdate

class GroupNotFound(Exception):
    """Групи немає або користувач не є її учасником (не розкриваємо існування групи)."""
    pass

class PermissionDenied(Exception):

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail

class ResourceNotFound(Exception):

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail

class SharingService:
    def __init__(self, db: AsyncSession):
        self.db = db

    @staticmethod
    def role_of(group: ShareGroup, user_id: uuid.UUID) -> str | None:
        if group.owner_id == user_id:
            return MemberRole.OWNER.value
        for m in group.members:
            if m.user_id == user_id:
                return normalize_role(m.role)
        return None

    async def _group_or_404(self, group_id: uuid.UUID, user_id: uuid.UUID) -> ShareGroup:
        group = await self.get_group(group_id, user_id)
        if not group:
            raise GroupNotFound()
        return group

    async def _require_owner(self, group_id: uuid.UUID, user_id: uuid.UUID) -> ShareGroup:
        group = await self._group_or_404(group_id, user_id)
        if group.owner_id != user_id:
            raise PermissionDenied("Only group owner can perform this action")
        return group

    async def _require_editor(self, group_id: uuid.UUID, user_id: uuid.UUID) -> ShareGroup:
        group = await self._group_or_404(group_id, user_id)
        if not role_can_edit(self.role_of(group, user_id)):
            raise PermissionDenied("Your role in this group is read-only")
        return group

    async def _auto_refresh_group_payments(self, group: ShareGroup) -> None:
        today = date.today()
        should_reset = False
        for s in group.shared_subscriptions:
            if s.next_payment_date and s.next_payment_date <= today:
                should_reset = True
                break

        if should_reset:
            for m in group.members:
                if m.has_paid_current_month and m.last_paid_at:
                    if m.last_paid_at.date() < today:
                        m.has_paid_current_month = False
            await self.db.commit()

    async def create_group(self, owner_id: uuid.UUID, owner_email: str, data: GroupCreate, owner_name: str | None = None) -> ShareGroup:
        invite_code = generate_invite_code()
        for _ in range(10):
            existing = await self.db.execute(
                select(ShareGroup.id).where(ShareGroup.invite_code == invite_code)
            )
            if existing.scalar_one_or_none() is None:
                break
            invite_code = generate_invite_code()

        group = ShareGroup(
            owner_id=owner_id,
            name=data.name,
            description=data.description,
            invite_code=invite_code,
        )
        self.db.add(group)
        await self.db.flush()

        owner_member = GroupMember(
            group_id=group.id,
            user_id=owner_id,
            user_email=owner_email,
            user_name=owner_name,
            role=MemberRole.OWNER.value,
        )
        self.db.add(owner_member)
        await self.db.commit()
        return await self.get_group(group.id, owner_id)

    async def list_user_groups(self, user_id: uuid.UUID, user_name: str | None = None) -> list[ShareGroup]:
        await self.sync_member_name(user_id, user_name)
        query = (
            select(ShareGroup)
            .join(GroupMember, ShareGroup.id == GroupMember.group_id)
            .where(GroupMember.user_id == user_id)
            .options(
                selectinload(ShareGroup.members),
                selectinload(ShareGroup.shared_subscriptions),
            )
        )
        result = await self.db.execute(query)
        groups = list(result.scalars().all())
        for g in groups:
            await self._auto_refresh_group_payments(g)
        return groups

    async def get_group(self, group_id: uuid.UUID, user_id: uuid.UUID) -> ShareGroup | None:
        query = (
            select(ShareGroup)
            .where(ShareGroup.id == group_id)
            .options(
                selectinload(ShareGroup.members),
                selectinload(ShareGroup.shared_subscriptions),
            )
            .execution_options(populate_existing=True)
        )
        result = await self.db.execute(query)
        group = result.scalar_one_or_none()
        if not group:
            return None
        is_member = any(m.user_id == user_id for m in group.members)
        if not is_member and group.owner_id != user_id:
            return None
        await self._auto_refresh_group_payments(group)
        return group

    async def join_by_invite_code(
        self, invite_code: str, user_id: uuid.UUID, user_email: str, user_name: str | None = None
    ) -> ShareGroup | None:
        query = (
            select(ShareGroup)
            .where(ShareGroup.invite_code == invite_code.strip().upper())
            .options(
                selectinload(ShareGroup.members),
                selectinload(ShareGroup.shared_subscriptions),
            )
        )
        result = await self.db.execute(query)
        group = result.scalar_one_or_none()
        if not group:
            return None

        for m in group.members:
            if m.user_id == user_id:
                return group

        member = GroupMember(
            group_id=group.id,
            user_id=user_id,
            user_email=user_email,
            user_name=user_name,
            role=MemberRole.VIEWER.value,
        )
        self.db.add(member)
        await self.db.commit()
        return await self.get_group(group.id, user_id)

    async def set_member_custom_share(
        self, group_id: uuid.UUID, target_user_id: uuid.UUID, requester_id: uuid.UUID, share_uah: float | None
    ) -> GroupMember | None:
        group = await self.get_group(group_id, requester_id)
        if not group or group.owner_id != requester_id:
            return None

        for m in group.members:
            if m.user_id == target_user_id:
                m.custom_share_uah = share_uah
                await self.db.commit()
                await self.db.refresh(m)
                return m
        return None

    async def set_member_payment_status(
        self, group_id: uuid.UUID, user_id: uuid.UUID, is_paid: bool
    ) -> GroupMember | None:
        group = await self.get_group(group_id, user_id)
        if not group:
            return None

        for m in group.members:
            if m.user_id == user_id:
                m.has_paid_current_month = is_paid
                m.last_paid_at = datetime.now(UTC) if is_paid else None
                await self.db.commit()
                await self.db.refresh(m)
                return m
        return None

    async def add_member(self, group_id: uuid.UUID, requester_id: uuid.UUID, data: MemberAdd, user_name: str | None = None) -> GroupMember:
        group = await self._require_owner(group_id, requester_id)

        for m in group.members:
            if m.user_id == data.user_id:
                return m

        member = GroupMember(
            group_id=group_id,
            user_id=data.user_id,
            user_email=data.user_email,
            user_name=data.user_name,
            role=data.role,
            custom_share_uah=data.custom_share_uah,
        )
        self.db.add(member)
        await self.db.commit()
        await self.db.refresh(member)
        return member

    async def set_member_role(
        self, group_id: uuid.UUID, target_user_id: uuid.UUID, requester_id: uuid.UUID, new_role: str
    ) -> GroupMember:
        group = await self._require_owner(group_id, requester_id)
        if target_user_id == group.owner_id:
            raise PermissionDenied("Owner role cannot be changed")
        for m in group.members:
            if m.user_id == target_user_id:
                m.role = new_role
                await self.db.commit()
                await self.db.refresh(m)
                return m
        raise ResourceNotFound("Member not found in group")

    async def share_subscription(
        self, group_id: uuid.UUID, user_id: uuid.UUID, data: SharedSubCreate
    ) -> SharedSubscription:
        await self._require_editor(group_id, user_id)

        shared = SharedSubscription(
            group_id=group_id,
            subscription_id=data.subscription_id,
            subscription_title=data.subscription_title,
            total_price=data.total_price,
            currency=data.currency,
            billing_period=data.billing_period,
            category=data.category,
            status=data.status,
            end_date=data.end_date,
            description=data.description,
            split_mode=data.split_mode,
            member_shares=data.member_shares,
            paid_user_ids=[],
            access_level=data.access_level,
            shared_by_user_id=user_id,
            next_payment_date=data.next_payment_date,
        )
        self.db.add(shared)
        await self.db.commit()
        await self.db.refresh(shared)
        return shared

    async def update_group(
        self, group_id: uuid.UUID, user_id: uuid.UUID, data: GroupUpdate
    ) -> ShareGroup | None:
        group = await self.get_group(group_id, user_id)
        if not group or group.owner_id != user_id:
            return None
        if data.name is not None:
            group.name = data.name
        if "description" in data.model_fields_set:
            group.description = data.description
        await self.db.commit()
        return await self.get_group(group_id, user_id)

    async def update_shared_subscription(
        self, group_id: uuid.UUID, shared_sub_id: uuid.UUID, user_id: uuid.UUID, data: SharedSubUpdate
    ) -> SharedSubscription:
        group = await self._require_editor(group_id, user_id)
        for s in group.shared_subscriptions:
            if s.id == shared_sub_id:
                if data.subscription_title is not None:
                    s.subscription_title = data.subscription_title
                if data.total_price is not None:
                    s.total_price = data.total_price
                if data.currency is not None:
                    s.currency = data.currency
                if data.billing_period is not None:
                    s.billing_period = data.billing_period
                if data.category is not None:
                    s.category = data.category
                if data.status is not None:
                    s.status = data.status
                if "end_date" in data.model_fields_set:
                    s.end_date = data.end_date
                if "description" in data.model_fields_set:
                    s.description = data.description
                if data.split_mode is not None:
                    s.split_mode = data.split_mode
                if "member_shares" in data.model_fields_set:
                    s.member_shares = data.member_shares
                if "next_payment_date" in data.model_fields_set:
                    s.next_payment_date = data.next_payment_date
                await self.db.commit()
                await self.db.refresh(s)
                return s
        raise ResourceNotFound("Shared subscription not found")

    async def set_shared_sub_payment(
        self, group_id: uuid.UUID, shared_sub_id: uuid.UUID, user_id: uuid.UUID, is_paid: bool
    ) -> SharedSubscription | None:
        group = await self.get_group(group_id, user_id)
        if not group:
            return None
        uid_str = str(user_id)
        for s in group.shared_subscriptions:
            if s.id == shared_sub_id:
                current = list(s.paid_user_ids or [])
                if is_paid and uid_str not in current:
                    current.append(uid_str)
                elif not is_paid and uid_str in current:
                    current.remove(uid_str)
                s.paid_user_ids = current
                await self.db.commit()
                await self.db.refresh(s)
                return s
        return None

    async def delete_shared_subscription(
        self, group_id: uuid.UUID, shared_sub_id: uuid.UUID, user_id: uuid.UUID
    ) -> None:
        group = await self._require_editor(group_id, user_id)
        for s in group.shared_subscriptions:
            if s.id == shared_sub_id:
                await self.db.delete(s)
                await self.db.commit()
                return
        raise ResourceNotFound("Shared subscription not found")

    async def remove_member(
        self, group_id: uuid.UUID, target_user_id: uuid.UUID, requester_id: uuid.UUID
    ) -> bool:
        group = await self.get_group(group_id, requester_id)
        if not group or group.owner_id != requester_id or target_user_id == requester_id:
            return False
        for m in group.members:
            if m.user_id == target_user_id:
                await self.db.delete(m)
                await self.db.commit()
                return True
        return False

    async def leave_group(self, group_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        group = await self.get_group(group_id, user_id)
        if not group or group.owner_id == user_id:
            return False
        for m in group.members:
            if m.user_id == user_id:
                await self.db.delete(m)
                await self.db.commit()
                return True
        return False

    async def delete_group(self, group_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        group = await self.get_group(group_id, user_id)
        if not group or group.owner_id != user_id:
            return False
        await self.db.delete(group)
        await self.db.commit()
        return True

    async def sync_member_name(self, user_id: uuid.UUID, user_name: str | None) -> None:
        if not user_name:
            return
        await self.db.execute(
            update(GroupMember)
            .where(GroupMember.user_id == user_id)
            .where((GroupMember.user_name.is_(None)) | (GroupMember.user_name != user_name))
            .values(user_name=user_name)
        )
        await self.db.commit()
