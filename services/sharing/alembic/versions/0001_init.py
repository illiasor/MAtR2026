"""init sharing schema with custom shares, invite codes and payment tracking

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "share_groups",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(255), nullable=True),
        sa.Column("invite_code", sa.String(16), nullable=False, unique=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_share_groups_owner_id", "share_groups", ["owner_id"])
    op.create_index("ix_share_groups_invite_code", "share_groups", ["invite_code"])

    op.create_table(
        "group_members",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "group_id", sa.Uuid(), sa.ForeignKey("share_groups.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("user_email", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default="member"),
        sa.Column("custom_share_uah", sa.Float(), nullable=True),
        sa.Column("has_paid_current_month", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "joined_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_group_members_group_id", "group_members", ["group_id"])
    op.create_index("ix_group_members_user_id", "group_members", ["user_id"])

    op.create_table(
        "shared_subscriptions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "group_id", sa.Uuid(), sa.ForeignKey("share_groups.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("subscription_id", sa.Uuid(), nullable=False),
        sa.Column("subscription_title", sa.String(120), nullable=False),
        sa.Column("total_price", sa.Float(), nullable=False),
        sa.Column("access_level", sa.String(20), nullable=False, server_default="read"),
        sa.Column("shared_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("next_payment_date", sa.Date(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_shared_subscriptions_group_id", "shared_subscriptions", ["group_id"])
    op.create_index("ix_shared_subscriptions_subscription_id", "shared_subscriptions", ["subscription_id"])

def downgrade() -> None:
    op.drop_table("shared_subscriptions")
    op.drop_table("group_members")
    op.drop_table("share_groups")
