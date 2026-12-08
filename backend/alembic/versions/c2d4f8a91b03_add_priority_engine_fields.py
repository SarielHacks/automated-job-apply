"""add_priority_engine_fields

Revision ID: c2d4f8a91b03
Revises: 531680d5ceba
Create Date: 2026-12-08 16:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c2d4f8a91b03"
down_revision: Union[str, Sequence[str], None] = "531680d5ceba"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("job_postings", schema=None) as batch_op:
        batch_op.add_column(sa.Column("applicant_count", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "applicant_count_is_estimate",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("1"),
            )
        )

    with op.batch_alter_table("profile_job_evaluations", schema=None) as batch_op:
        batch_op.add_column(sa.Column("priority_tier", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("priority_breakdown", sa.JSON(), nullable=True))
        batch_op.create_index(
            batch_op.f("ix_profile_job_evaluations_priority_tier"),
            ["priority_tier"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("profile_job_evaluations", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_profile_job_evaluations_priority_tier"))
        batch_op.drop_column("priority_breakdown")
        batch_op.drop_column("priority_tier")

    with op.batch_alter_table("job_postings", schema=None) as batch_op:
        batch_op.drop_column("applicant_count_is_estimate")
        batch_op.drop_column("applicant_count")
