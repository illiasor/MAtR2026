"""group member roles: owner / editor / viewer

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.execute("UPDATE group_members SET role = 'viewer' WHERE role = 'member'")
    op.alter_column(
        "group_members", "role", existing_type=sa.String(20), server_default="viewer"
    )

def downgrade() -> None:
    op.alter_column(
        "group_members", "role", existing_type=sa.String(20), server_default="member"
    )
    op.execute("UPDATE group_members SET role = 'member' WHERE role IN ('viewer', 'editor')")
