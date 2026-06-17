"""Celery-задача подтверждения брони."""

import logging
from uuid import UUID

from celery.exceptions import MaxRetriesExceededError
from celery.utils.time import get_exponential_backoff_interval

from app.config import get_settings
from app.database import SessionLocal
from app.services.booking_service import (
    BookingNotFoundError,
    ExternalServiceError,
    mark_booking_failed,
    process_booking_confirmation,
)
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)
settings = get_settings()

RETRY_BACKOFF_FACTOR = 2
RETRY_BACKOFF_MAX = 300


def _retry_countdown(retries: int) -> int:
    """Считает задержку перед следующей попыткой.

    Args:
        retries: Сколько раз задача уже перезапускалась.

    Returns:
        int: Пауза в секундах.
    """
    return get_exponential_backoff_interval(
        factor=RETRY_BACKOFF_FACTOR,
        retries=retries,
        maximum=RETRY_BACKOFF_MAX,
        full_jitter=False,
    )


@celery_app.task(
    bind=True,
    name="app.tasks.confirm_booking.confirm_booking_task",
    queue="bookings",
    max_retries=5,
)
def confirm_booking_task(self, booking_id: str) -> str:
    """Асинхронно подтверждает бронь через внешний сервис.

    Повторный запуск с тем же booking_id безопасен: финальный статус
    не перезаписывается.

    Args:
        booking_id: UUID брони в виде строки.

    Returns:
        str: Итоговый статус: confirmed, failed или not_found.
    """
    parsed_id = UUID(booking_id)
    db = SessionLocal()
    try:
        status = process_booking_confirmation(
            db,
            parsed_id,
            failure_probability=settings.booking_failure_probability,
        )
        return status.value
    except BookingNotFoundError:
        logger.error("Бронь не найдена в воркере", extra={"booking_id": booking_id})
        return "not_found"
    except ExternalServiceError as exc:
        countdown = _retry_countdown(self.request.retries)
        logger.warning(
            "Ошибка внешнего сервиса, планируем повтор",
            extra={
                "booking_id": booking_id,
                "retry": self.request.retries,
                "countdown": countdown,
                "error": str(exc),
            },
        )
        try:
            raise self.retry(exc=exc, countdown=countdown)
        except MaxRetriesExceededError:
            status = mark_booking_failed(db, parsed_id)
            return status.value
    finally:
        db.close()
