import os
import psycopg2
from psycopg2.extras import RealDictCursor


def get_conn():
    """
    Возвращает подключение к Postgres.
    Каждый вызов читает DATABASE_URL из переменных окружения заново,
    чтобы не зависеть от того, что было в момент импорта модуля.
    """
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL not set")
    return psycopg2.connect(url, cursor_factory=RealDictCursor)


def init_db():
    """
    Создаёт таблицы users и events, если их ещё нет.
    """
    with get_conn() as conn, conn.cursor() as cur:
        # Таблица пользователей
        cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            tg_id BIGINT PRIMARY KEY,
            data JSONB NOT NULL DEFAULT '{}',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """)

        # Таблица для аналитики
        cur.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id BIGSERIAL PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            env TEXT NOT NULL DEFAULT 'dev',  -- 'dev' или 'prod'
            user_id BIGINT,                   -- tg_id пользователя (может быть NULL)
            event_type TEXT NOT NULL,         -- 'api_call', 'digest_manual', ...
            source TEXT,                      -- 'bot', 'job', 'script'
            properties JSONB NOT NULL DEFAULT '{}'::jsonb
        );
        """)

        conn.commit()

