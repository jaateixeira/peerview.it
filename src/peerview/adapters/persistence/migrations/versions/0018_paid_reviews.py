"""paid reviews, terms only: a fee per review on a round, and when a review was marked paid
(ADR 0030)

Revision ID: 0018
Revises: 0017
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("review_rounds") as batch:
        batch.add_column(sa.Column("fee_cents", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("fee_terms", sa.String(300), nullable=False, server_default=""))
    with op.batch_alter_table("review_tasks") as batch:
        batch.add_column(sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("review_tasks") as batch:
        batch.drop_column("paid_at")
    with op.batch_alter_table("review_rounds") as batch:
        batch.drop_column("fee_terms")
        batch.drop_column("fee_cents")
