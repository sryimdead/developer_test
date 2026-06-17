"""Конфигурация Celery-приложения."""

from celery import Celery

from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "booking_service",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks.confirm_booking"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_default_retry_delay=2,
    task_routes={"app.tasks.confirm_booking.confirm_booking_task": {"queue": "bookings"}},
)
