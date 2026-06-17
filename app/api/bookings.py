"""HTTP-эндпоинты для работы с бронированиями."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.booking import BookingStatus
from app.schemas.booking import (
    BookingCreate,
    BookingListResponse,
    BookingResponse,
    BookingStatusEnum,
)
from app.services.booking_service import (
    BookingNotCancellableError,
    BookingNotFoundError,
    cancel_booking,
    create_booking,
    get_booking,
    list_bookings,
)
from app.tasks.confirm_booking import confirm_booking_task

router = APIRouter(prefix="/bookings", tags=["bookings"])


@router.post("", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
def create_booking_endpoint(
    payload: BookingCreate,
    db: Session = Depends(get_db),
) -> BookingResponse:
    """Создаёт бронь и ставит задачу на подтверждение в очередь Celery.

    Args:
        payload: Данные новой брони.
        db: Сессия базы данных.

    Returns:
        BookingResponse: Созданная бронь в статусе pending.
    """
    booking = create_booking(
        db,
        name=payload.name,
        booking_datetime=payload.datetime,
        service_type=payload.service_type,
    )
    confirm_booking_task.delay(str(booking.id))
    return BookingResponse.model_validate(booking)


@router.get("/{booking_id}", response_model=BookingResponse)
def get_booking_endpoint(
    booking_id: UUID,
    db: Session = Depends(get_db),
) -> BookingResponse:
    """Возвращает бронь по идентификатору.

    Args:
        booking_id: UUID брони.
        db: Сессия базы данных.

    Returns:
        BookingResponse: Данные брони.

    Raises:
        HTTPException: 404, если бронь не найдена.
    """
    try:
        booking = get_booking(db, booking_id)
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return BookingResponse.model_validate(booking)


@router.get("", response_model=BookingListResponse)
def list_bookings_endpoint(
    status_filter: BookingStatusEnum | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> BookingListResponse:
    """Возвращает список броней с фильтром и пагинацией.

    Args:
        status_filter: Фильтр по статусу.
        page: Номер страницы.
        page_size: Размер страницы.
        db: Сессия базы данных.

    Returns:
        BookingListResponse: Страница со списком броней.
    """
    model_status = BookingStatus(status_filter.value) if status_filter else None
    items, total = list_bookings(db, status=model_status, page=page, page_size=page_size)
    return BookingListResponse(
        items=[BookingResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.delete("/{booking_id}", response_model=BookingResponse)
def cancel_booking_endpoint(
    booking_id: UUID,
    db: Session = Depends(get_db),
) -> BookingResponse:
    """Отменяет бронь, если она ещё не подтверждена.

    Args:
        booking_id: UUID брони.
        db: Сессия базы данных.

    Returns:
        BookingResponse: Отменённая бронь.

    Raises:
        HTTPException: 404, если бронь не найдена; 409, если отмена невозможна.
    """
    try:
        booking = cancel_booking(db, booking_id)
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BookingNotCancellableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return BookingResponse.model_validate(booking)
