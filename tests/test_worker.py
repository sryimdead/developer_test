"""Тесты логики подтверждения брони и Celery-воркера."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.models.booking import BookingStatus
from app.services.booking_service import (
    BookingNotFoundError,
    ExternalServiceError,
    create_booking,
    mark_booking_failed,
    process_booking_confirmation,
)


def _future_datetime() -> datetime:
    """Возвращает дату встречи в ближайшем будущем.

    Returns:
        datetime: Время на сутки вперёд от текущего момента.
    """
    return datetime.now(UTC) + timedelta(days=1)


def test_process_booking_confirmation_success(db_session: Session) -> None:
    """Успешное подтверждение переводит бронь в confirmed."""
    booking = create_booking(db_session, "Helen", _future_datetime(), "consultation")

    with patch(
        "app.services.booking_service.confirm_booking_external",
        return_value=None,
    ):
        status = process_booking_confirmation(db_session, booking.id, failure_probability=0.0)

    assert status == BookingStatus.CONFIRMED
    db_session.refresh(booking)
    assert booking.status == BookingStatus.CONFIRMED


def test_process_booking_confirmation_external_failure(db_session: Session) -> None:
    """Сбой внешнего сервиса не меняет статус брони."""
    booking = create_booking(db_session, "Ivan", _future_datetime(), "demo")

    with patch(
        "app.services.booking_service.confirm_booking_external",
        side_effect=ExternalServiceError("down"),
    ):
        with pytest.raises(ExternalServiceError):
            process_booking_confirmation(db_session, booking.id, failure_probability=1.0)

    db_session.refresh(booking)
    assert booking.status == BookingStatus.PENDING


def test_process_booking_confirmation_idempotent(db_session: Session) -> None:
    """Повторное подтверждение уже confirmed-брони ничего не меняет."""
    booking = create_booking(db_session, "Jane", _future_datetime(), "support")
    booking.status = BookingStatus.CONFIRMED
    db_session.commit()

    with patch("app.services.booking_service.confirm_booking_external") as mock_external:
        status = process_booking_confirmation(db_session, booking.id, failure_probability=1.0)

    assert status == BookingStatus.CONFIRMED
    mock_external.assert_not_called()


def test_mark_booking_failed_after_retries(db_session: Session) -> None:
    """После исчерпания попыток бронь переводится в failed."""
    booking = create_booking(db_session, "Kate", _future_datetime(), "audit")
    status = mark_booking_failed(db_session, booking.id)
    assert status == BookingStatus.FAILED


def test_mark_booking_failed_idempotent(db_session: Session) -> None:
    """Уже подтверждённую бронь нельзя перевести в failed повторно."""
    booking = create_booking(db_session, "Leo", _future_datetime(), "call")
    booking.status = BookingStatus.CONFIRMED
    db_session.commit()

    status = mark_booking_failed(db_session, booking.id)
    assert status == BookingStatus.CONFIRMED


def test_confirm_booking_task_success() -> None:
    """Celery-задача возвращает confirmed при успешной обработке."""
    from app.tasks.confirm_booking import confirm_booking_task

    booking_id = str(uuid4())

    with (
        patch("app.tasks.confirm_booking.SessionLocal") as mock_session_local,
        patch(
            "app.tasks.confirm_booking.process_booking_confirmation",
            return_value=BookingStatus.CONFIRMED,
        ) as mock_process,
    ):
        mock_db = mock_session_local.return_value
        result = confirm_booking_task.run(booking_id)

    assert result == "confirmed"
    mock_process.assert_called_once()
    mock_db.close.assert_called_once()


def test_confirm_booking_task_retries_on_external_error() -> None:
    """При сбое внешнего сервиса задача планирует retry с задержкой."""
    from app.tasks.confirm_booking import confirm_booking_task

    booking_id = str(uuid4())

    with (
        patch("app.tasks.confirm_booking.SessionLocal"),
        patch(
            "app.tasks.confirm_booking.process_booking_confirmation",
            side_effect=ExternalServiceError("down"),
        ),
        patch("app.tasks.confirm_booking._retry_countdown", return_value=4) as mock_countdown,
        patch.object(
            confirm_booking_task, "retry", side_effect=ExternalServiceError("retry")
        ) as mock_retry,
    ):
        with pytest.raises(ExternalServiceError):
            confirm_booking_task.run(booking_id)

    mock_countdown.assert_called_once_with(0)
    mock_retry.assert_called_once()
    assert mock_retry.call_args.kwargs["countdown"] == 4


def test_retry_countdown_exponential() -> None:
    """Задержка между попытками растёт экспоненциально до потолка."""
    from app.tasks.confirm_booking import _retry_countdown

    assert _retry_countdown(0) == 2
    assert _retry_countdown(1) == 4
    assert _retry_countdown(2) == 8
    assert _retry_countdown(3) == 16
    assert _retry_countdown(4) == 32
    assert _retry_countdown(8) == 300


def test_confirm_booking_task_marks_failed_when_retries_exhausted(db_session: Session) -> None:
    """После max retries задача помечает бронь как failed."""
    from celery.exceptions import MaxRetriesExceededError

    from app.tasks.confirm_booking import confirm_booking_task

    booking = create_booking(db_session, "Mia", _future_datetime(), "workshop")
    booking_id = booking.id

    with (
        patch("app.tasks.confirm_booking.SessionLocal", return_value=db_session),
        patch(
            "app.tasks.confirm_booking.process_booking_confirmation",
            side_effect=ExternalServiceError("down"),
        ),
        patch.object(confirm_booking_task, "retry", side_effect=MaxRetriesExceededError()),
    ):
        result = confirm_booking_task.run(str(booking_id))

    assert result == "failed"
    updated = db_session.get(type(booking), booking_id)
    assert updated is not None
    assert updated.status == BookingStatus.FAILED


def test_process_booking_not_found(db_session: Session) -> None:
    """Подтверждение несуществующей брони выбрасывает исключение."""
    with pytest.raises(BookingNotFoundError):
        process_booking_confirmation(db_session, uuid4(), failure_probability=0.0)
