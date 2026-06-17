# Booking Service

REST API для записи на встречи с асинхронным подтверждением через Celery-воркер.

## Требования

- **Python 3.12 или 3.13** — версия зафиксирована в `.python-version` и `pyproject.toml`
- Docker и Docker Compose — для запуска полного стека

Локально с pyenv: `pyenv install 3.12` → в каталоге проекта подхватится версия из `.python-version`.

`make install` автоматически ищет в PATH `python3.13`, затем `python3.12`, затем `python3` с подходящей версией.

## Быстрый старт

```bash
make install
make dev
```

После запуска:

- API: http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- Health check: http://localhost:8000/health

Стек поднимается одной командой: PostgreSQL, Redis, API (с миграциями Alembic) и Celery worker.

## API

| Метод | Путь | Описание |
|-------|------|----------|
| `POST` | `/bookings` | Создать бронь (`name`, `datetime`, `service_type`) |
| `GET` | `/bookings/{id}` | Получить бронь и её статус |
| `GET` | `/bookings` | Список броней (`status`, `page`, `page_size`) |
| `DELETE` | `/bookings/{id}` | Отменить бронь (только `pending`) |

Статусы: `pending` → `confirmed` / `failed` / `cancelled`.

### Пример

```bash
curl -X POST http://localhost:8000/bookings \
  -H "Content-Type: application/json" \
  -d '{"name": "Alice", "datetime": "2026-06-20T10:00:00+00:00", "service_type": "consultation"}'
```

## Тесты

```bash
make test
```

## Линтинг

```bash
make lint
```

## Технические решения

### FastAPI, SQLAlchemy и Alembic

Нужен был простой REST API без фронтенда и без лишней «обвязки». FastAPI для этого подходит хорошо: быстрый старт, автодокументация, понятные эндпоинты.

Данные храним в PostgreSQL. SQLAlchemy описывает таблицы в коде, Alembic — накатывает изменения схемы миграциями. Django взяли бы, если бы нужна была админка и много встроенного, но здесь это лишнее.

### Celery и Redis

После создания брони её нужно подтвердить «снаружи» — это отдельная фоновая задача. API не должен ждать ответа внешнего сервиса, поэтому сразу после `POST /bookings` задача уходит в очередь.

Celery — привычный инструмент для таких задач: retry, очереди, воркеры. Redis здесь и брокер сообщений, и хранилище результатов. TaskIQ тоже можно было взять, но Celery проще объяснить и проще отлаживать в учебном/боевом сценарии.

### Идемпотентность

Воркер перед обработкой смотрит текущий статус брони. Если она уже `confirmed`, `failed` или `cancelled` — ничего не делает. Это важно при повторной доставке задачи: повторный запуск не сломает уже подтверждённую запись.

### Повторные попытки

Внешний сервис иногда «падает» (в проекте это имитируется с вероятностью BOOKING_FAILURE_PROBABILITY из .env). Тогда задача не сразу переводит бронь в `failed`, а пробует ещё раз. Пауза между попытками растёт: 2 → 4 → 8 → 16 секунд и так далее, максимум до 300 секунд. После 5 неудачных попыток статус становится `failed`.

### Rate limiting

На `POST /bookings` стоит простой лимит по IP: по умолчанию не больше 10 запросов в минуту. Счётчик хранится в памяти процесса — для одного инстанса этого достаточно. Если API будет в нескольких репликах, лимит лучше перенести в Redis.

### Логирование

Логи пишутся в JSON — удобно читать в Docker и отправлять в системы мониторинга. При успешном подтверждении в лог попадает mock-уведомление с `booking_id`, именем клиента и типом услуги.

## Структура проекта

```
app/
├── api/bookings.py      # HTTP-эндпоинты
├── models/booking.py    # Таблица bookings в коде
├── schemas/booking.py   # Схемы запросов и ответов
├── services/            # Бизнес-логика
├── tasks/               # Фоновые задачи Celery
├── middleware/          # Лимит запросов
└── main.py              # Запуск приложения
alembic/                 # Миграции БД
tests/                   # Тесты pytest
```

## Переменные окружения

См. `.env.example`. Основные:

- `DATABASE_URL` — строка подключения к PostgreSQL
- `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` — Redis для Celery
- `BOOKING_FAILURE_PROBABILITY` — вероятность сбоя внешнего сервиса
- `RATE_LIMIT_REQUESTS` / `RATE_LIMIT_WINDOW_SECONDS` — лимит на создание броней
