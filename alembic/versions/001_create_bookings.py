"""Создание таблицы bookings.

Revision ID: 001
Revises:
Create Date: 2026-06-16
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BOOKING_STATUS_VALUES = ("pending", "confirmed", "failed", "cancelled")


def upgrade() -> None:
    """Создаёт enum статусов и таблицу бронирований."""
    booking_status = postgresql.ENUM(*BOOKING_STATUS_VALUES, name="booking_status")
    booking_status.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "bookings",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("datetime", sa.DateTime(timezone=True), nullable=False),
        sa.Column("service_type", sa.String(length=100), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*BOOKING_STATUS_VALUES, name="booking_status", create_type=False),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    """Удаляет таблицу бронирований и enum статусов."""
    op.drop_table("bookings")
    booking_status = postgresql.ENUM(name="booking_status")
    booking_status.drop(op.get_bind(), checkfirst=True)
