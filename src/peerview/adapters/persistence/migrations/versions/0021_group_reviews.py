"""group reviews: who reviews other groups' work in a group call (ADR 0040)

Revision ID: 0021
Revises: 0020
"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("review_rounds") as batch:
        # rounds made before this keep working as they did: each group together
        batch.add_column(
            sa.Column("group_reviews", sa.String(16), nullable=False, server_default="together")
        )
        batch.add_column(sa.Column("per_member", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("review_rounds") as batch:
        batch.drop_column("per_member")
        batch.drop_column("group_reviews")
