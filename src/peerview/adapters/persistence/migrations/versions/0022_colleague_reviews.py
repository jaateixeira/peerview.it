"""colleague reviews: members of a group review each other (ADR 0041)

Revision ID: 0022
Revises: 0021
"""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("review_rounds") as batch:
        batch.add_column(
            sa.Column("colleagues", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("colleague_rubric_id", sa.String(64), nullable=True))
        batch.add_column(
            sa.Column("colleagues_named", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    with op.batch_alter_table("review_tasks") as batch:
        # the colleague a review is about; empty for a review of the work itself, so the
        # pair stays unique (NULLs would never clash)
        batch.add_column(sa.Column("subject_id", sa.String(64), nullable=False, server_default=""))
        batch.drop_constraint("uq_review_tasks_pair", type_="unique")
        batch.create_unique_constraint(
            "uq_review_tasks_pair",
            ["round_id", "reviewer_kind", "reviewer_id", "submission_id", "subject_id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("review_tasks") as batch:
        batch.drop_constraint("uq_review_tasks_pair", type_="unique")
        batch.create_unique_constraint(
            "uq_review_tasks_pair", ["round_id", "reviewer_kind", "reviewer_id", "submission_id"]
        )
        batch.drop_column("subject_id")
    with op.batch_alter_table("review_rounds") as batch:
        batch.drop_column("colleagues_named")
        batch.drop_column("colleague_rubric_id")
        batch.drop_column("colleagues")
