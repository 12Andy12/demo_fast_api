# demo_fast_api

API приложения: регистрация, кошельки и операции, курсы, переписка между пользователями и чат с моделью. Веб-интерфейс — репозиторий `demo-react`. Для клиента сервис доступен по префиксу `/api`.

Смежные репозитории:

- `demo_infrastructure` — граничный прокси Caddy на портах 80 и 443, сеть `edge`.
- `demo_monitoring` — Prometheus, Loki, Grafana, сеть `observability`.
- `demo_mail` — отправка писем из очереди RabbitMQ `mail.send`.
- `demo_orchestra` — обработка диалога с моделью. Вызывается только этим API.
- `demo_vLLM` — узел модели. Вызывается оркестратором.

Перечень задач — в `todo.md`.

## Состав compose

Postgres, Redis, RabbitMQ, S3-совместимое хранилище (Silo), миграции Alembic, приложение и внутренний Caddy (`gateway`). `gateway` подключается к сети `edge` под именем `project` и маршрутизирует трафик: `/api` — на приложение, `/files` — на хранилище, остальное — на контейнер `web` фронтенда.

Сеть `fast-api` связывает `gateway` с фронтендом. Сеть `broker` предоставляет RabbitMQ сервису почты. Сеть `orchestra` — оркестратору. Postgres, Redis и файловое хранилище входят в этот compose.

Авторизация — JWT (HS256) в httpOnly-cookie `access_token`. Списки кошельков кешируются в Redis. Метрики HTTP доступны на `/metrics`. Alloy передаёт метрики и логи контейнеров в мониторинг.

## Запуск

Скопировать `.env.example` в `.env`. Длина `SECRET_KEY` — не менее 64 символов:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

При пустом `ORCHESTRA_SERVICE_TOKEN` эндпоинты `/assistant` возвращают 503. Значение должно совпадать с `SERVICE_TOKEN` оркестратора. `COIN_MARKET_CAP_API_KEY` требуется для курсов.

Порядок: граничный прокси и мониторинг (сети `edge` и `observability`), затем API (сеть `fast-api`), затем фронтенд.

```bash
cd demo_infrastructure && docker compose up -d
cd demo_monitoring && docker compose up -d
cd demo_fast_api && docker compose up -d --build
cd demo-react && docker compose up -d --build
```

Локальная конфигурация публикует порты базы, Redis, RabbitMQ, хранилища и API на хосте:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build
```

Интерфейс — http://localhost/. API на хосте — http://localhost:8000/api/v1, спецификация — http://localhost:8000/docs. Через граничный прокси те же эндпоинты доступны по `/api/v1`: на `gateway` поступает HTTP после терминации TLS. Панель RabbitMQ — http://127.0.0.1:15672/ (`guest` / `guest`). Консоль хранилища — http://127.0.0.1:9001/.

В промышленной среде `PUBLIC_SITE_URL` и `S3_PUBLIC_URL` задаются как `https://project.devlinks.ru`. Порты 80 и 443 публикует граничный прокси.

## Эндпоинты

Префикс `/api/v1`. Кроме регистрации, входа и подтверждения почты требуется аутентифицированный пользователь.

| Группа | Назначение |
| --- | --- |
| `/user` | Регистрация, вход, выход, профиль, подтверждение почты, аватар |
| `/wallets` | Список, получение и создание кошелька |
| `/operations` | Список, доход, расход, перевод между кошельками пользователя |
| `/coin_market_cap` | Курсы. Требуется подтверждённая почта |
| `/conversations` | Диалоги между пользователями. Доставка сообщений — WebSocket `/api/v1/ws` |
| `/assistant` | Ход диалога с моделью (SSE), история треда, PDF-документы. Проксирование в оркестратор |

## Тесты

```bash
uv run pytest
```

В тестах используется sqlite в памяти. Redis, S3, почта и CoinMarketCap заменяются заглушками в `src/tests`.

## Запуск без Docker

Требуются Postgres, Redis, RabbitMQ и S3 по адресам из `.env` (`POSTGRES_HOST=localhost` и остальные значения для запуска на хосте).

```bash
uv sync
uv run alembic upgrade head
uv run python -m fast_api --host 0.0.0.0 --port 8000
```
