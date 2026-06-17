"""Настройки приложения из переменных окружения."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Конфигурация сервиса бронирования.

    Значения читаются из `.env` и переменных окружения.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql://booking:booking@localhost:5432/booking_db"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/0"

    booking_failure_probability: float = 0.15
    rate_limit_requests: int = 10
    rate_limit_window_seconds: int = 60

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Возвращает закэшированный экземпляр настроек.

    Returns:
        Settings: Текущая конфигурация приложения.
    """
    return Settings()
