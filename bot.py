import os
from dotenv import load_dotenv

# === ЗАГРУЗКА ENV ===
env_file = os.getenv("ENV_FILE")
if env_file:
    load_dotenv(env_file)
else:
    load_dotenv()

import logging
from storage import load_storage
from datetime import time as dtime
from digest_command import scheduled_digest_job
from onboarding import calc_server_time_str
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    JobQueue,
    Defaults,
)

from zoneinfo import ZoneInfo

from onboarding import begin_onboarding, handle_callback, handle_weather_city, start_command
from digest_command import handle_digest


# если menu уже импортируется у тебя — оставляем
from menu import menu_command, handle_menu_callback
from analytics import log_feedback


logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.WARNING,
)
logger = logging.getLogger(__name__)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise RuntimeError(
        "Ошибка: TELEGRAM_BOT_TOKEN не найден. "
        "Положи токен в .env или передай через ENV_FILE=.env.dev"
    )


async def feedback_command(update, context):
    """
    /feedback — пользователь пишет обратную связь.
    Формат:
      1) /feedback текст
      2) /feedback  -> дальше следующим сообщением
    """
    message = update.message
    if not message:
        return

    user_id = update.effective_user.id
    full_text = (message.text or "").strip()

    # Отделяем сам текст после команды
    parts = full_text.split(" ", 1)
    feedback_text = parts[1].strip() if len(parts) > 1 else ""

    # Вариант 2: включаем режим ожидания
    if not feedback_text:
        context.user_data["awaiting_feedback"] = True
        await message.reply_text(
            "Ок! Напиши следующим сообщением свою обратную связь — я запишу и передам 📝\n\n"
            "Если передумал — просто ничего не пиши или вызови /feedback ещё раз."
        )
        return

    # Вариант 1: текст прямо в команде
    context.user_data.pop("awaiting_feedback", None)

    try:
        log_feedback(user_id=user_id, text=feedback_text, source="bot")
    except Exception as e:
        print("feedback log error:", repr(e))

    await message.reply_text("Спасибо за обратную связь! Я её записал 📝")

    # Пересылаем админу от имени аналитического бота
    try:
        admin_chat_id = os.getenv("FEEDBACK_CHAT_ID") or os.getenv("ADMIN_CHAT_ID")
        if admin_chat_id:
            text = f"📝 FEEDBACK\nuser_id={user_id}\n\n{feedback_text}"
            analytics_token = os.getenv("ANALYTICS_BOT_TOKEN")
            if analytics_token:
                from telegram import Bot
                a_bot = Bot(token=analytics_token)
                await a_bot.send_message(chat_id=int(admin_chat_id), text=text)
            else:
                await context.bot.send_message(chat_id=int(admin_chat_id), text=text)
    except Exception as e:
        try:
            logger.error("feedback forward error: %r", e)
        except Exception:
            print("feedback forward error:", repr(e))

from telegram.ext import ApplicationHandlerStop

async def feedback_reply_handler(update, context):
    """
    Ловим следующее сообщение после /feedback и трактуем как текст обратной связи.
    """
    message = update.message
    if not message:
        return

    if not context.user_data.get("awaiting_feedback"):
        return

    feedback_text = (message.text or "").strip()
    if not feedback_text:
        return

    # выключаем режим ожидания
    context.user_data.pop("awaiting_feedback", None)

    user_id = update.effective_user.id

    # 1) пишем в БД
    try:
        log_feedback(user_id=user_id, text=feedback_text, source="bot")
    except Exception as e:
        print("feedback log error:", repr(e))

    # 2) отвечаем пользователю
    await message.reply_text("Спасибо! Я записал 📝")

    # 3) пересылаем админу от имени аналитического бота
    try:
        admin_chat_id = os.getenv("FEEDBACK_CHAT_ID") or os.getenv("ADMIN_CHAT_ID")
        if admin_chat_id:
            text = f"📝 FEEDBACK\nuser_id={user_id}\n\n{feedback_text}"
            analytics_token = os.getenv("ANALYTICS_BOT_TOKEN")
            if analytics_token:
                from telegram import Bot
                a_bot = Bot(token=analytics_token)
                await a_bot.send_message(chat_id=int(admin_chat_id), text=text)
            else:
                await context.bot.send_message(chat_id=int(admin_chat_id), text=text)
    except Exception as e:
        try:
            logger.error("feedback forward error: %r", e)
        except Exception:
            print("feedback forward error:", repr(e))

    # важно: не даём этому же сообщению улететь в handle_weather_city и др.
    raise ApplicationHandlerStop()

def main():
    logger.info("Бот запускается...")

    # ====== TZ на основании dev/prod ======
    if os.getenv("DEV_MODE") == "1":
        server_tz = ZoneInfo("Etc/GMT-3")   # DEV = GMT+3
    else:
        server_tz = ZoneInfo("Etc/GMT-2")   # PROD = GMT+2

    # ВАЖНО: defaults создаём ВСЕГДА и ДО builder
    defaults = Defaults(tzinfo=server_tz)

    # JobQueue тоже создаём до builder
    job_queue = JobQueue()
    # ====== /TZ ======

    application = (
        Application.builder()
        .token(TOKEN)
        .defaults(defaults)
        .job_queue(job_queue)
        .build()
    )

    # ====== ВОССТАНОВЛЕНИЕ ЕЖЕДНЕВНЫХ JOB ПОСЛЕ РЕСТАРТА (json storage) ======
    try:
        users = load_storage() or {}
        for chat_id_str, u in users.items():
            try:
                chat_id = int(chat_id_str)
            except Exception:
                continue

            time_str = u.get("send_time")
            tz_offset = u.get("tz_offset")
            if not time_str or tz_offset is None:
                continue

            # Не создаём дубликаты, если job уже есть
            if application.job_queue.get_jobs_by_name(f"digest_{chat_id}"):
                continue

            topics = u.get("topics") or []
            tone = u.get("tone") or "friendly"
            mascot = u.get("mascot") or "lumi"
            weather_city = u.get("weather_city")

            job_data = {
                "topics": topics,
                "tone": tone,
                "mascot": mascot,
                "tz_offset": tz_offset,
                "weather_city": weather_city,
                "user_id": chat_id,
            }

            h, m = map(int, time_str.split(":"))
            user_send_time = dtime(hour=h, minute=m)

            # PTB 22.5 умеет timezone=, но на всякий случай оставляем fallback
            tzinfo = ZoneInfo(f"Etc/GMT-{int(tz_offset)}")
            try:
                application.job_queue.run_daily(
                    scheduled_digest_job,
                    time=user_send_time,
                    name=f"digest_{chat_id}",
                    chat_id=chat_id,
                    data=job_data,
                    timezone=tzinfo,
                )
            except TypeError:
                server_time_str = calc_server_time_str(time_str, int(tz_offset))
                sh, sm = map(int, server_time_str.split(":"))
                server_send_time = dtime(hour=sh, minute=sm)
                application.job_queue.run_daily(
                    scheduled_digest_job,
                    time=server_send_time,
                    name=f"digest_{chat_id}",
                    chat_id=chat_id,
                    data=job_data,
                )

        logger.info("Восстановление job'ов: OK")
    except Exception as e:
        logger.warning("Не смог восстановить ежедневные рассылки: %r", e)


    # ---- РЕГИСТРАЦИЯ ХЕНДЛЕРОВ ----
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("digest", handle_digest))
    application.add_handler(CommandHandler("menu", menu_command))
    application.add_handler(CommandHandler("feedback", feedback_command))

    application.add_handler(CallbackQueryHandler(handle_menu_callback, pattern="^menu_"))
    application.add_handler(CallbackQueryHandler(handle_callback))

    # ВАЖНО: в PTB в рамках одной group срабатывает только первый подходящий handler.
    # Поэтому разводим обработчики по группам: сначала онбординг-погода, затем feedback-reply.
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_weather_city),
        group=0,
    )
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, feedback_reply_handler),
        group=1,
    )
    # ---- /РЕГИСТРАЦИЯ ХЕНДЛЕРОВ ----

    logger.info("Бот запущен, начинаем polling")
    application.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()