import secrets
import string
import uuid
from datetime import date, datetime
from enum import Enum

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base

def generate_invite_code(length: int = 6) -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))

class MemberRole(str, Enum):

    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"

ASSIGNABLE_ROLES: tuple[str, ...] = (MemberRole.EDITOR.value, MemberRole.VIEWER.value)

def normalize_role(role: str | None) -> str:
    if role in (MemberRole.OWNER.value, MemberRole.EDITOR.value, MemberRole.VIEWER.value):
        return role
    return MemberRole.VIEWER.value

def role_can_edit(role: str | None) -> bool:
    return normalize_role(role) in (MemberRole.OWNER.value, MemberRole.EDITOR.value)

class AccessLevel(str, Enum):
    READ = "read"
    WRITE = "write"

class ShareGroup(Base):
    __tablename__ = "share_groups"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    
    invite_code: Mapped[str] = mapped_column(String(16), unique=True, default=generate_invite_code, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    members: Mapped[list["GroupMember"]] = relationship("GroupMember", back_populates="group", cascade="all, delete-orphan")
    shared_subscriptions: Mapped[list["SharedSubscription"]] = relationship("SharedSubscription", back_populates="group", cascade="all, delete-orphan")

class GroupMember(Base):
    __tablename__ = "group_members"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("share_groups.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    user_email: Mapped[str] = mapped_column(String(255), nullable=False)
    user_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(String(20), default=MemberRole.VIEWER.value, nullable=False)
    
    custom_share_uah: Mapped[float | None] = mapped_column(Float, nullable=True)
    
    has_paid_current_month: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    group: Mapped["ShareGroup"] = relationship("ShareGroup", back_populates="members")

class SharedSubscription(Base):
    __tablename__ = "shared_subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("share_groups.id", ondelete="CASCADE"), nullable=False)
    subscription_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    subscription_title: Mapped[str] = mapped_column(String(120), nullable=False)
    total_price: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="UAH", nullable=False)
    billing_period: Mapped[str] = mapped_column(String(30), default="monthly", nullable=False)
    category: Mapped[str] = mapped_column(String(50), default="Розваги", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    split_mode: Mapped[str] = mapped_column(String(20), default="equal", nullable=False)
    member_shares: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    paid_user_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    access_level: Mapped[str] = mapped_column(String(20), default=AccessLevel.READ.value, nullable=False)
    shared_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    
    next_payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    group: Mapped["ShareGroup"] = relationship("ShareGroup", back_populates="shared_subscriptions")
