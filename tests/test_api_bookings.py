"""Тесты REST API бронирований."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.booking import Booking, BookingStatus
from app.services.booking_service import (
    BookingNotCancellableError,
    BookingNotFoundError,
    cancel_booking,
    create_booking,
    get_booking,
    list_bookings,
)


def _future_datetime() -> datetime:
    """Возвращает дату встречи в ближайшем будущем.

    Returns:
        datetime: Время на сутки вперёд от текущего момента.
    """
    return datetime.now(UTC) + timedelta(days=1)


def test_create_booking_happy_path(client: TestClient, celery_task_mock) -> None:
    """Успешное создание брони ставит задачу в Celery."""
    payload = {
        "name": "Alice",
        "datetime": _future_datetime().isoformat(),
        "service_type": "consultation",
    }
    response = client.post("/bookings", json=payload)

    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Alice"
    assert data["service_type"] == "consultation"
    assert data["status"] == "pending"
    assert "id" in data
    celery_task_mock.delay.assert_called_once_with(data["id"])


def test_create_booking_validation_error(client: TestClient) -> None:
    """Пустое имя клиента возвращает ошибку валидации."""
    response = client.post(
        "/bookings",
        json={"name": "", "datetime": _future_datetime().isoformat(), "service_type": "x"},
    )
    assert response.status_code == 422


def test_get_booking_happy_path(client: TestClient) -> None:
    """Созданную бронь можно получить по идентификатору."""
    created = client.post(
        "/bookings",
        json={
            "name": "Bob",
            "datetime": _future_datetime().isoformat(),
            "service_type": "demo",
        },
    ).json()

    response = client.get(f"/bookings/{created['id']}")
    assert response.status_code == 200
    assert response.json()["id"] == created["id"]
    assert response.json()["status"] == "pending"


def test_get_booking_not_found(client: TestClient) -> None:
    """Запрос несуществующей брони возвращает 404."""
    response = client.get(f"/bookings/{uuid4()}")
    assert response.status_code == 404


def test_list_bookings_with_filter_and_pagination(client: TestClient, db_session: Session) -> None:
    """Список броней поддерживает фильтр по статусу и пагинацию."""
    for i, status in enumerate(
        [BookingStatus.PENDING, BookingStatus.CONFIRMED, BookingStatus.PENDING]
    ):
        booking = Booking(
            name=f"User{i}",
            datetime=_future_datetime(),
            service_type="call",
            status=status,
        )
        db_session.add(booking)
    db_session.commit()

    response = client.get("/bookings", params={"status": "pending", "page": 1, "page_size": 1})
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    assert len(data["items"]) == 1
    assert data["page"] == 1
    assert data["page_size"] == 1


def test_cancel_pending_booking(client: TestClient) -> None:
    """Бронь в статусе pending можно отменить."""
    created = client.post(
        "/bookings",
        json={
            "name": "Carol",
            "datetime": _future_datetime().isoformat(),
            "service_type": "support",
        },
    ).json()

    response = client.delete(f"/bookings/{created['id']}")
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


def test_cancel_confirmed_booking_conflict(client: TestClient, db_session: Session) -> None:
    """Подтверждённую бронь отменить нельзя."""
    booking = create_booking(db_session, "Dave", _future_datetime(), "audit")
    booking.status = BookingStatus.CONFIRMED
    db_session.commit()

    response = client.delete(f"/bookings/{booking.id}")
    assert response.status_code == 409


def test_cancel_booking_not_found(client: TestClient) -> None:
    """Отмена несуществующей брони возвращает 404."""
    response = client.delete(f"/bookings/{uuid4()}")
    assert response.status_code == 404


def test_rate_limit_on_post_bookings(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """Третий POST /bookings подряд блокируется лимитером."""
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "2")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "60")

    from importlib import reload

    import app.config as config_module
    import app.middleware.rate_limit as rate_limit_module
    from app.config import get_settings

    get_settings.cache_clear()
    reload(config_module)
    reload(rate_limit_module)

    from fastapi import FastAPI

    from app.api.bookings import router as bookings_router
    from app.database import get_db

    limited_app = FastAPI()
    rate_limit_module.add_rate_limit_middleware(limited_app)
    limited_app.include_router(bookings_router)

    def override_get_db():
        yield db_session

    limited_app.dependency_overrides[get_db] = override_get_db

    with patch("app.api.bookings.confirm_booking_task") as mock_task:
        mock_task.delay = MagicMock()
        with TestClient(limited_app) as limited_client:
            payload = {
                "name": "Eve",
                "datetime": _future_datetime().isoformat(),
                "service_type": "call",
            }
            assert limited_client.post("/bookings", json=payload).status_code == 201
            assert limited_client.post("/bookings", json=payload).status_code == 201
            assert limited_client.post("/bookings", json=payload).status_code == 429


def test_booking_service_unit_operations(db_session: Session) -> None:
    """Сервисный слой корректно создаёт, читает и отменяет брони."""
    booking = create_booking(db_session, "Frank", _future_datetime(), "workshop")
    assert booking.status == BookingStatus.PENDING

    fetched = get_booking(db_session, booking.id)
    assert fetched.id == booking.id

    items, total = list_bookings(db_session, status=BookingStatus.PENDING)
    assert total == 1
    assert items[0].id == booking.id

    cancelled = cancel_booking(db_session, booking.id)
    assert cancelled.status == BookingStatus.CANCELLED

    with pytest.raises(BookingNotFoundError):
        get_booking(db_session, uuid4())

    confirmed = create_booking(db_session, "Grace", _future_datetime(), "demo")
    confirmed.status = BookingStatus.CONFIRMED
    db_session.commit()

    with pytest.raises(BookingNotCancellableError):
        cancel_booking(db_session, confirmed.id)
