"""add full subscription fields and splits to shared_subscriptions

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column("shared_subscriptions", sa.Column("currency", sa.String(10), nullable=False, server_default="UAH"))
    op.add_column("shared_subscriptions", sa.Column("billing_period", sa.String(30), nullable=False, server_default="monthly"))
    op.add_column("shared_subscriptions", sa.Column("category", sa.String(50), nullable=False, server_default="Розваги"))
    op.add_column("shared_subscriptions", sa.Column("status", sa.String(20), nullable=False, server_default="active"))
    op.add_column("shared_subscriptions", sa.Column("end_date", sa.Date(), nullable=True))
    op.add_column("shared_subscriptions", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("shared_subscriptions", sa.Column("split_mode", sa.String(20), nullable=False, server_default="equal"))
    op.add_column("shared_subscriptions", sa.Column("member_shares", sa.JSON(), nullable=True))
    op.add_column("shared_subscriptions", sa.Column("paid_user_ids", sa.JSON(), nullable=True))

def downgrade() -> None:
    op.drop_column("shared_subscriptions", "paid_user_ids")
    op.drop_column("shared_subscriptions", "member_shares")
    op.drop_column("shared_subscriptions", "split_mode")
    op.drop_column("shared_subscriptions", "description")
    op.drop_column("shared_subscriptions", "end_date")
    op.drop_column("shared_subscriptions", "status")
    op.drop_column("shared_subscriptions", "category")
    op.drop_column("shared_subscriptions", "billing_period")
    op.drop_column("shared_subscriptions", "currency")
