"""add account name

Revision ID: 4f2c1a8d9e70
Revises: 7b5d3f0ac921
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "4f2c1a8d9e70"
down_revision: Union[str, None] = "7b5d3f0ac921"


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("name", sa.String(length=200), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("users", "name")
