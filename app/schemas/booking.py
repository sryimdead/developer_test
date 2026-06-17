"""Pydantic-схемы для API бронирований."""

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class BookingStatusEnum(str, Enum):
    """Статус брони в ответах API."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BookingCreate(BaseModel):
    """Данные для создания новой брони."""

    name: str = Field(..., min_length=1, max_length=255)
    datetime: datetime
    service_type: str = Field(..., min_length=1, max_length=100)


class BookingResponse(BaseModel):
    """Полная информация о брони."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    datetime: datetime
    service_type: str
    status: BookingStatusEnum
    created_at: datetime
    updated_at: datetime


class BookingListResponse(BaseModel):
    """Страница списка броней."""

    items: list[BookingResponse]
    total: int
    page: int
    page_size: int
