"""Фикстуры pytest для тестирования API без Docker."""

import os
from collections.abc import Generator
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("CELERY_BROKER_URL", "memory://")
os.environ.setdefault("CELERY_RESULT_BACKEND", "cache+memory://")
os.environ.setdefault("RATE_LIMIT_REQUESTS", "1000")
os.environ.setdefault("RATE_LIMIT_WINDOW_SECONDS", "60")

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """Создаёт in-memory SQLite-сессию на время теста.

    Yields:
        Session: Изолированная сессия базы данных.
    """
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Возвращает тестовый HTTP-клиент с подменой БД и Celery.

    Args:
        db_session: Сессия базы данных для теста.

    Yields:
        TestClient: Клиент FastAPI для вызова эндпоинтов.
    """

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    with patch("app.api.bookings.confirm_booking_task") as mock_task:
        mock_task.delay = MagicMock()
        with TestClient(app) as test_client:
            test_client._mock_celery_task = mock_task  # type: ignore[attr-defined]
            yield test_client

    app.dependency_overrides.clear()


@pytest.fixture
def celery_task_mock(client: TestClient) -> MagicMock:
    """Возвращает мок Celery-задачи, привязанный к тестовому клиенту.

    Args:
        client: Тестовый HTTP-клиент.

    Returns:
        MagicMock: Замоканная задача confirm_booking_task.
    """
    return client._mock_celery_task  # type: ignore[attr-defined]
