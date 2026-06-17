"""Ограничение частоты запросов к API."""

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request, status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response

from app.config import get_settings


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Лимитирует число POST-запросов на создание брони с одного IP."""

    def __init__(self, app, requests: int, window_seconds: int):
        """Инициализирует лимитер.

        Args:
            app: ASGI-приложение.
            requests: Сколько запросов разрешено за окно.
            window_seconds: Длина окна в секундах.
        """
        super().__init__(app)
        self.requests = requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _client_key(self, request: Request) -> str:
        """Возвращает ключ клиента для учёта лимита.

        Args:
            request: Входящий HTTP-запрос.

        Returns:
            str: IP-адрес клиента.
        """
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        if request.client:
            return request.client.host
        return "unknown"

    def _is_rate_limited(self, key: str) -> bool:
        """Проверяет, превышен ли лимит для клиента.

        Args:
            key: Идентификатор клиента.

        Returns:
            bool: True, если лимит исчерпан.
        """
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self.requests:
                return True
            hits.append(now)
            return False

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Пропускает запрос или возвращает 429.

        Args:
            request: Входящий HTTP-запрос.
            call_next: Следующий обработчик в цепочке middleware.

        Returns:
            Response: Ответ API или ошибка лимита.
        """
        if request.method == "POST" and request.url.path.rstrip("/") == "/bookings":
            if self._is_rate_limited(self._client_key(request)):
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Превышен лимит запросов. Попробуйте позже."},
                )
        return await call_next(request)


def add_rate_limit_middleware(app) -> None:
    """Подключает middleware лимита запросов к приложению.

    Args:
        app: Экземпляр FastAPI.
    """
    settings = get_settings()
    app.add_middleware(
        RateLimitMiddleware,
        requests=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )
