import os
import logging

from dotenv import load_dotenv
from telegram.ext import Application, CommandHandler
from db import get_conn, init_db  # используем уже существующий модуль db.py


# ---------- ЛОГИ ----------
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def load_env():
    """
    Загружаем .env так же, как в основном боте:
    - если ENV_FILE задан, используем его
    - иначе пробуем .env.dev, потом просто .env
    """
    env_file = os.getenv("ENV_FILE")
    if env_file and os.path.exists(env_file):
        load_dotenv(env_file)
    else:
        # дефолт: сначала .env.dev, если есть, потом .env
        if os.path.exists(".env.dev"):
            load_dotenv(".env.dev")
        else:
            load_dotenv()


# ---------- ХЕНДЛЕРЫ КОМАНД ----------

async def start(update, context):
    """
    /start — краткая помощь по командам аналитического бота.
    """
    text = (
        "👋 Привет, я аналитический бот Antidoom.\n\n"
        "Доступные команды:\n"
        "/summary — краткая сводка по пользователям и событиям\n"
        "/errors — последние ошибки (если логируются как события)\n"
    )
    await update.message.reply_text(text)


async def summary(update, context):
    """
    /summary — краткая сводка:
    - количество пользователей
    - количество событий всего
    - количество вызовов API
    - сколько ручных дайджестов
    - сколько авто-дайджестов
    """
    try:
        with get_conn() as conn, conn.cursor() as cur:
            # Количество пользователей
            cur.execute("SELECT COUNT(*) AS cnt FROM users;")
            row = cur.fetchone()
            users_count = row["cnt"] if row else 0

            # Всего событий
            cur.execute("SELECT COUNT(*) AS cnt FROM events;")
            row = cur.fetchone()
            events_count = row["cnt"] if row else 0

            # Вызовы API
            cur.execute("""
                SELECT COUNT(*) AS cnt
                FROM events
                WHERE event_type = 'api_call';
            """)
            row = cur.fetchone()
            api_calls = row["cnt"] if row else 0

            # Ручные дайджесты
            cur.execute("""
                SELECT COUNT(*) AS cnt
                FROM events
                WHERE event_type = 'digest_manual';
            """)
            row = cur.fetchone()
            manual_digests = row["cnt"] if row else 0

            # Авто-дайджесты
            cur.execute("""
                SELECT COUNT(*) AS cnt
                FROM events
                WHERE event_type = 'digest_scheduled';
            """)
            row = cur.fetchone()
            scheduled_digests = row["cnt"] if row else 0

        text = (
            "📊 Сводка по Antidoom:\n\n"
            f"👥 Пользователи: {users_count}\n"
            f"🧾 Событий всего: {events_count}\n"
            f"⚙️ Вызовы API: {api_calls}\n"
            f"📨 Ручные дайджесты: {manual_digests}\n"
            f"⏰ Авто-дайджесты: {scheduled_digests}\n"
        )

    except Exception as e:
        logger.exception("Ошибка в /summary")
        text = f"Ошибка при получении сводки: {e}"

    await update.message.reply_text(text)


async def errors(update, context):
    """
    /errors — показывает последние 10 событий с типом 'error' (если мы их логируем как такие).
    """
    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT id, created_at, event_type, source, properties
                FROM events
                WHERE event_type = 'error'
                ORDER BY id DESC
                LIMIT 10;
            """)
            rows = cur.fetchall() or []

        if not rows:
            await update.message.reply_text("Ошибок в логе не найдено 🧹")
            return

        lines = ["Последние ошибки:\n"]
        for r in rows:
            ts = r["created_at"]
            src = r.get("source") or "-"
            props = r.get("properties") or {}
            msg = props.get("message") or str(props)
            lines.append(f"• [{ts}] ({src}) {msg}")

        text = "\n".join(lines)

    except Exception as e:
        logger.exception("Ошибка в /errors")
        text = f"Ошибка при получении списка ошибок: {e}"

    await update.message.reply_text(text)
# ---------- ДОПОЛНИТЕЛЬНЫЕ КОМАНДЫ АНАЛИТИКИ ----------

async def api_stats(update, context):
    """
    /api_stats — количество вызовов API по каждому провайдеру.
    """
    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT properties->>'provider' AS provider, COUNT(*) AS cnt
                FROM events
                WHERE event_type = 'api_call'
                GROUP BY provider
                ORDER BY cnt DESC;
            """)
            rows = cur.fetchall() or []

        if not rows:
            await update.message.reply_text("Нет данных по вызовам API.")
            return

        lines = ["📊 Вызовы API:\n"]
        for r in rows:
            p = r["provider"] or "unknown"
            lines.append(f"• {p}: {r['cnt']}")

        await update.message.reply_text("\n".join(lines))

    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def user_settings(update, context):
    """
    /user_settings — статистика выбранных тем, тональностей и маскотов.
    """
    try:
        with get_conn() as conn, conn.cursor() as cur:
            # темы
            cur.execute("""
                SELECT jsonb_array_elements_text(data->'topics') AS topic, COUNT(*)
                FROM users GROUP BY topic ORDER BY COUNT(*) DESC;
            """)
            topics = cur.fetchall() or []

            # тональности
            cur.execute("""
                SELECT data->>'tone' AS tone, COUNT(*)
                FROM users GROUP BY tone ORDER BY COUNT(*) DESC;
            """)
            tones = cur.fetchall() or []

            # маскоты
            cur.execute("""
                SELECT data->>'mascot' AS mascot, COUNT(*)
                FROM users GROUP BY mascot ORDER BY COUNT(*) DESC;
            """)
            mascots = cur.fetchall() or []

        text = ["🎨 Настройки пользователей:\n"]

        text.append("Темы:")
        text += [f"• {r['topic']}: {r['count']}" for r in topics] or ["• нет данных"]

        text.append("\nТональности:")
        text += [f"• {r['tone']}: {r['count']}" for r in tones] or ["• нет данных"]

        text.append("\nМаскоты:")
        text += [f"• {r['mascot']}: {r['count']}" for r in mascots] or ["• нет данных"]

        await update.message.reply_text("\n".join(text))

    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def time_stats(update, context):
    """
    /time_stats — какое время рассылки выбрано.
    """
    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT data->>'send_time' AS t, COUNT(*)
                FROM users GROUP BY t ORDER BY t;
            """)
            rows = cur.fetchall() or []

        if not rows:
            await update.message.reply_text("Нет данных по времени.")
            return

        lines = ["⏰ Время рассылки:\n"]
        lines += [f"• {r['t'] or '(не задано)'} — {r['count']}" for r in rows]

        await update.message.reply_text("\n".join(lines))

    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def tz_stats(update, context):
    """
    /tz_stats — какой часовой пояс у пользователей.
    """
    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT data->>'tz_offset' AS tz, COUNT(*)
                FROM users GROUP BY tz ORDER BY tz;
            """)
            rows = cur.fetchall() or []

        if not rows:
            await update.message.reply_text("Нет данных о таймзонах.")
            return

        lines = ["🌍 Часовые пояса:\n"]
        for r in rows:
            tz = r["tz"] or "(не задано)"
            if tz not in (None, ""):
                tz = f"GMT+{tz}"
            lines.append(f"• {tz} — {r['count']}")

        await update.message.reply_text("\n".join(lines))

    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


async def feedback_week(update, context):
    """
    /feedback_week — вся обратная связь за последние 7 дней (только для текущего ENV).
    """
    env = os.getenv("ENV", "dev")

    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT created_at, user_id, properties
                FROM events
                WHERE event_type = 'feedback'
                  AND env = %s
                  AND created_at >= NOW() - INTERVAL '7 days'
                ORDER BY created_at DESC
                LIMIT 50;
                """,
                (env,),
            )
            rows = cur.fetchall() or []

        if not rows:
            await update.message.reply_text("За последнюю неделю обратной связи не было 🧹")
            return

        lines = [f"📝 Обратная связь за последнюю неделю (ENV={env}):\n"]
        for r in rows:
            ts = r["created_at"]
            uid = r.get("user_id")
            props = r.get("properties") or {}
            text = props.get("text") or str(props)
            lines.append(f"• [{ts:%Y-%m-%d %H:%M}] user {uid}: {text}")

        text = "\n".join(lines)

    except Exception as e:
        logger.exception("Ошибка в /feedback_week")
        text = f"Ошибка при получении обратной связи за неделю: {e}"

    await update.message.reply_text(text)


async def feedback_month(update, context):
    """
    /feedback_month — вся обратная связь за последние 30 дней (только для текущего ENV).
    """
    env = os.getenv("ENV", "dev")

    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT created_at, user_id, properties
                FROM events
                WHERE event_type = 'feedback'
                  AND env = %s
                  AND created_at >= NOW() - INTERVAL '30 days'
                ORDER BY created_at DESC
                LIMIT 200;
                """,
                (env,),
            )
            rows = cur.fetchall() or []

        if not rows:
            await update.message.reply_text("За последний месяц обратной связи не было 🧹")
            return

        lines = [f"📝 Обратная связь за последний месяц (ENV={env}):\n"]
        for r in rows:
            ts = r["created_at"]
            uid = r.get("user_id")
            props = r.get("properties") or {}
            text = props.get("text") or str(props)
            lines.append(f"• [{ts:%Y-%m-%d %H:%M}] user {uid}: {text}")

        text = "\n".join(lines)

    except Exception as e:
        logger.exception("Ошибка в /feedback_month")
        text = f"Ошибка при получении обратной связи за месяц: {e}"

    await update.message.reply_text(text)
async def daily_digest(update, context):
    """
    /daily_digest — сколько новых пользователей и вызовов API за сутки.
    """
    try:
        with get_conn() as conn, conn.cursor() as cur:
            # новые/обновлённые
            cur.execute("""
                SELECT COUNT(*) FROM users
                WHERE updated_at >= NOW() - INTERVAL '1 day';
            """)
            new_users = cur.fetchone()["count"]

            # вызовы API
            cur.execute("""
                SELECT properties->>'provider' AS provider, COUNT(*)
                FROM events
                WHERE event_type = 'api_call'
                AND created_at >= NOW() - INTERVAL '1 day'
                GROUP BY provider ORDER BY COUNT(*) DESC;
            """)
            api_rows = cur.fetchall() or []

        lines = ["📅 Дневная сводка:\n"]
        lines.append(f"👥 Новые/обновлённые пользователи: {new_users}\n")

        if api_rows:
            lines.append("⚙️ Вызовы API за сутки:")
            for r in api_rows:
                lines.append(f"• {r['provider']}: {r['count']}")
        else:
            lines.append("⚙️ Вызовы API: нет данных")

        await update.message.reply_text("\n".join(lines))

    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")

# ---------- MAIN ----------

def main():
    load_env()

    token = os.getenv("ANALYTICS_BOT_TOKEN")
    if not token:
        raise RuntimeError("ANALYTICS_BOT_TOKEN не задан в переменных окружения")

    # На всякий случай убедимся, что таблицы есть
    try:
        init_db()
    except Exception as e:
        logger.warning("init_db() для аналитического бота: %r", e)

    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("summary", summary))
    app.add_handler(CommandHandler("errors", errors))

# --- Новые команды ---
    app.add_handler(CommandHandler("api_stats", api_stats))
    app.add_handler(CommandHandler("user_settings", user_settings))
    app.add_handler(CommandHandler("time_stats", time_stats))
    app.add_handler(CommandHandler("tz_stats", tz_stats))
    app.add_handler(CommandHandler("feedback_week", feedback_week))
    app.add_handler(CommandHandler("feedback_month", feedback_month))
    app.add_handler(CommandHandler("daily_digest", daily_digest))

    logger.info("Analytics bot started")
    app.run_polling()


if __name__ == "__main__":
    main()