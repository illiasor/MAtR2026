"""group_members.user_name

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column("group_members", sa.Column("user_name", sa.String(256), nullable=True))

def downgrade() -> None:
    op.drop_column("group_members", "user_name")

