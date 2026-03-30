# analytics.py
import os
import json

try:
    from psycopg2.extras import Json
except Exception:
    Json = None

from datetime import datetime
from typing import Optional, Dict, Any

from db import get_conn, init_db
import logging
logger = logging.getLogger(__name__)

# ENV для пометки событий: dev/prod
ANALYTICS_ENV = os.getenv("ANALYTICS_ENV") or (
    "dev" if os.getenv("DEV_MODE") == "1" else "prod"
)


def _ensure_db():
    """Гарантируем, что таблица events создана."""
    try:
        init_db()
    except Exception:
        # если вдруг что-то не так — не ломаем бота из-за аналитики
        pass


def log_event(
    event_type: str,
    user_id: Optional[int] = None,
    source: str = "bot",
    properties: Optional[Dict[str, Any]] = None,
):
    """
    Универсальная запись события в таблицу events.

    Примеры event_type:
      - 'api_call'
      - 'digest_manual'
      - 'digest_scheduled'
      - 'onboarding_started'
      - 'settings_changed'
      - 'error'

    source:
      - 'bot'      — основной бот
      - 'job'      — scheduled job
      - 'script'   — миграции/утилиты
      - 'analytics_bot' — отдельный аналитический бот
    """
    _ensure_db()

    props = properties or {}

    # Делаем JSON-строку на всякий случай (psycopg2 сам поймёт dict, но так надёжнее)
    try:
        props_json = json.dumps(props, ensure_ascii=False)
    except Exception:
        props_json = "{}"

    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO events (env, user_id, event_type, source, properties)
                VALUES (%s, %s, %s, %s, %s::jsonb)
                """,
                (ANALYTICS_ENV, user_id, event_type, source, props_json),
            )
            conn.commit()
    except Exception as e:
        # Аналитика не должна ломать бота
        print("analytics.log_event error:", repr(e))


def log_api_call(
    provider: str,
    endpoint: str,
    user_id: Optional[int] = None,
    ok: bool = True,
    extra: Optional[Dict[str, Any]] = None,
):
    """
    Специализированный логгер для вызовов API.

    provider:
      - 'perplexity'
      - 'openai'
      - 'stability'
    endpoint:
      - 'chat.completions'
      - 'responses'
      - 'sd3.5-flash'
      и т.п.
    """
    props = {
        "provider": provider,
        "endpoint": endpoint,
        "ok": bool(ok),
    }
    if extra:
        props.update(extra)

    log_event(
        event_type="api_call",
        user_id=user_id,
        source="bot",
        properties=props,
    )


def log_error(
    where: str,
    message: str,
    user_id: Optional[int] = None,
    extra: Optional[Dict[str, Any]] = None,
):
    """
    Лог ошибок в events (общий слой логирования).
    """
    props = {
        "where": where,
        "message": message,
    }
    if extra:
        props.update(extra)

    log_event(
        event_type="error",
        user_id=user_id,
        source="bot",
        properties=props,
    )

def log_feedback(user_id: int, text: str, source: str = "bot"):
    _ensure_db()

    env = (os.getenv("APP_ENV") or os.getenv("ENV") or ANALYTICS_ENV or "dev")

    props = {"text": text}

    # Вариант 1 (лучший): psycopg2.extras.Json, если доступен
    if Json is not None:
        try:
            with get_conn() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO events (env, user_id, event_type, source, properties)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (env, int(user_id), "feedback", source, Json(props)),
                )
                conn.commit()
            return
        except Exception as e:
            logger.error("analytics.log_feedback error (Json): %r", e)

    # Вариант 2 (fallback): руками сериализуем и кастим в jsonb
    try:
        props_json = json.dumps(props, ensure_ascii=False)
    except Exception:
        props_json = "{}"

    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO events (env, user_id, event_type, source, properties)
                VALUES (%s, %s, %s, %s, %s::jsonb)
                """,
                (env, int(user_id), "feedback", source, props_json),
            )
            conn.commit()
    except Exception as e:
        logger.error("analytics.log_feedback error: %r", e)