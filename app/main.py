"""Точка входа FastAPI-приложения."""

from fastapi import FastAPI

from app.api.bookings import router as bookings_router
from app.config import get_settings
from app.logging_config import setup_logging
from app.middleware.rate_limit import add_rate_limit_middleware
from app.tasks import confirm_booking  # noqa: F401

settings = get_settings()
setup_logging(settings.log_level)

app = FastAPI(title="Booking Service", version="1.0.0")
add_rate_limit_middleware(app)
app.include_router(bookings_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Проверяет, что API запущен и отвечает на запросы.

    Returns:
        dict[str, str]: Статус сервиса.
    """
    return {"status": "ok"}
