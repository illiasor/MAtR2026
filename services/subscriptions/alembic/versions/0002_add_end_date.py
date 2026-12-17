"""add end_date column to subscriptions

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
    op.add_column("subscriptions", sa.Column("end_date", sa.Date(), nullable=True))

def downgrade() -> None:
    op.drop_column("subscriptions", "end_date")
