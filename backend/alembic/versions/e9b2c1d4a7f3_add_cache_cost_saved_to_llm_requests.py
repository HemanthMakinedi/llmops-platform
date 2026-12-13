"""add_cache_cost_saved_to_llm_requests

Revision ID: e9b2c1d4a7f3
Revises: d6f0843fa089
Create Date: 2026-12-13 14:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e9b2c1d4a7f3"
down_revision: Union[str, Sequence[str], None] = "d6f0843fa089"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("llm_requests", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("cache_cost_saved", sa.Numeric(precision=14, scale=8), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("llm_requests", schema=None) as batch_op:
        batch_op.drop_column("cache_cost_saved")
