"""Бизнес-логика работы с бронированиями."""

import logging
import random
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.booking import Booking, BookingStatus

logger = logging.getLogger(__name__)


class BookingNotFoundError(Exception):
    """Бронь с указанным идентификатором не найдена."""


class BookingNotCancellableError(Exception):
    """Бронь нельзя отменить в текущем статусе."""


class ExternalServiceError(Exception):
    """Внешний сервис подтверждения недоступен."""


def create_booking(
    db: Session, name: str, booking_datetime: datetime, service_type: str
) -> Booking:
    """Создаёт новую бронь в статусе pending.

    Args:
        db: Сессия базы данных.
        name: Имя клиента.
        booking_datetime: Дата и время встречи.
        service_type: Тип услуги.

    Returns:
        Booking: Сохранённая запись о брони.
    """
    booking = Booking(
        name=name,
        datetime=booking_datetime,
        service_type=service_type,
        status=BookingStatus.PENDING,
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking


def get_booking(db: Session, booking_id: UUID) -> Booking:
    """Возвращает бронь по идентификатору.

    Args:
        db: Сессия базы данных.
        booking_id: UUID брони.

    Returns:
        Booking: Найденная бронь.

    Raises:
        BookingNotFoundError: Если запись не существует.
    """
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise BookingNotFoundError(f"Бронь {booking_id} не найдена")
    return booking


def list_bookings(
    db: Session,
    status: BookingStatus | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Booking], int]:
    """Возвращает список броней с фильтром и пагинацией.

    Args:
        db: Сессия базы данных.
        status: Фильтр по статусу. None — вернуть все.
        page: Номер страницы, начиная с 1.
        page_size: Количество записей на странице.

    Returns:
        tuple[list[Booking], int]: Список броней и общее количество.
    """
    query = select(Booking)
    count_query = select(func.count()).select_from(Booking)

    if status is not None:
        query = query.where(Booking.status == status)
        count_query = count_query.where(Booking.status == status)

    total = db.scalar(count_query) or 0
    offset = (page - 1) * page_size
    items = list(
        db.scalars(query.order_by(Booking.created_at.desc()).offset(offset).limit(page_size)).all()
    )
    return items, total


def cancel_booking(db: Session, booking_id: UUID) -> Booking:
    """Отменяет бронь, если она ещё в статусе pending.

    Args:
        db: Сессия базы данных.
        booking_id: UUID брони.

    Returns:
        Booking: Обновлённая запись.

    Raises:
        BookingNotFoundError: Если бронь не найдена.
        BookingNotCancellableError: Если отмена недоступна.
    """
    booking = get_booking(db, booking_id)
    if booking.status != BookingStatus.PENDING:
        raise BookingNotCancellableError(
            f"Бронь {booking_id} нельзя отменить в статусе {booking.status.value}"
        )
    booking.status = BookingStatus.CANCELLED
    booking.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(booking)
    return booking


def confirm_booking_external(
    booking_id: UUID,
    failure_probability: float,
) -> None:
    """Имитирует вызов внешнего сервиса подтверждения.

    Args:
        booking_id: UUID брони.
        failure_probability: Вероятность сбоя от 0 до 1.

    Raises:
        ExternalServiceError: Если «внешний сервис» вернул ошибку.
    """
    if random.random() < failure_probability:
        raise ExternalServiceError(f"Внешний сервис недоступен для брони {booking_id}")


def process_booking_confirmation(
    db: Session,
    booking_id: UUID,
    failure_probability: float,
) -> BookingStatus:
    """Подтверждает бронь и отправляет mock-уведомление.

    Повторный вызов для уже завершённой брони ничего не меняет.

    Args:
        db: Сессия базы данных.
        booking_id: UUID брони.
        failure_probability: Вероятность сбоя внешнего сервиса.

    Returns:
        BookingStatus: Итоговый статус брони.

    Raises:
        BookingNotFoundError: Если бронь не найдена.
        ExternalServiceError: Если внешний сервис недоступен.
    """
    booking = db.get(Booking, booking_id)
    if booking is None:
        logger.warning(
            "Бронь не найдена при подтверждении",
            extra={"booking_id": str(booking_id)},
        )
        raise BookingNotFoundError(f"Бронь {booking_id} не найдена")

    if booking.status in (BookingStatus.CONFIRMED, BookingStatus.FAILED, BookingStatus.CANCELLED):
        logger.info(
            "Пропуск подтверждения: бронь уже в финальном статусе",
            extra={"booking_id": str(booking_id), "status": booking.status.value},
        )
        return booking.status

    confirm_booking_external(booking_id, failure_probability)

    booking.status = BookingStatus.CONFIRMED
    booking.updated_at = datetime.now(UTC)
    db.commit()

    logger.info(
        "Отправлено mock-уведомление",
        extra={
            "booking_id": str(booking_id),
            "customer_name": booking.name,
            "datetime": booking.datetime.isoformat(),
            "service_type": booking.service_type,
            "notification_type": "booking_confirmed",
        },
    )
    return BookingStatus.CONFIRMED


def mark_booking_failed(db: Session, booking_id: UUID) -> BookingStatus:
    """Переводит бронь в failed после исчерпания попыток retry.

    Args:
        db: Сессия базы данных.
        booking_id: UUID брони.

    Returns:
        BookingStatus: Итоговый статус.

    Raises:
        BookingNotFoundError: Если бронь не найдена.
    """
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise BookingNotFoundError(f"Бронь {booking_id} не найдена")

    if booking.status in (BookingStatus.CONFIRMED, BookingStatus.FAILED, BookingStatus.CANCELLED):
        return booking.status

    booking.status = BookingStatus.FAILED
    booking.updated_at = datetime.now(UTC)
    db.commit()
    logger.error(
        "Подтверждение брони не удалось после всех попыток",
        extra={"booking_id": str(booking_id), "status": BookingStatus.FAILED.value},
    )
    return BookingStatus.FAILED
