# menu.py
# Меню/кабинет пользователя: баланс, настройки, время, рефералка.

from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from telegram.constants import ParseMode
import os
from onboarding import (
    TOPICS,
    TONES,
    MASCOTS,
    SEND_TIMES,
    build_topics_keyboard,
    build_tones_keyboard,
    build_mascot_keyboard,
    build_global_time_keyboard,
    build_tz_keyboard,
    get_server_gmt_offset,
    calc_server_time_str,
    HOW_IT_WORKS_TEXT,
    INTRO_HOW_NEWS_SELECTION_TEXT,
    INTRO_WHAT_IS_TONE_TEXT,
    INTRO_WHO_IS_MASCOT_TEXT,
    INTRO_IS_IT_FREE_TEXT,
)
from storage import get_user, set_user
from analytics import log_event  # ← ДОБАВЛЕНО

# Если токен формы оплаты будет позже — пока заглушка
PAYMENT_PLACEHOLDER_URL = "https://example.com/pay"


def build_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 Баланс", callback_data="menu_balance")],
        [InlineKeyboardButton("🧩 Настройки дайджеста", callback_data="menu_settings")],
        [InlineKeyboardButton("⏰ Время отправки", callback_data="menu_time")],
        [InlineKeyboardButton("🤝 Пригласить друга", callback_data="menu_invite")],
        [InlineKeyboardButton("❓ Как это работает", callback_data="menu_how")],
    ])


def build_back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Назад в меню", callback_data="menu_back")]
    ])


def _build_menu_how_keyboard() -> InlineKeyboardMarkup:
    """
    Клавиатура раздела «Как это работает» внутри /menu.
    Без кнопок «Давай начнем», только инфо.
    """
    buttons = [
        [InlineKeyboardButton("Как работает подбор новостей", callback_data="menu_how_news")],
        [InlineKeyboardButton("Что такое тональность", callback_data="menu_how_tone")],
        [InlineKeyboardButton("Кто такой маскот", callback_data="menu_how_mascot")],
        [InlineKeyboardButton("Это бесплатно?", callback_data="menu_how_pricing")],
        [InlineKeyboardButton("⬅️ Назад к меню", callback_data="menu_back")],
    ]
    return InlineKeyboardMarkup(buttons)


def _build_menu_info_back_keyboard() -> InlineKeyboardMarkup:
    """
    Клавиатура для подэкранов «Как это работает» (тональность, маскот и т.п.).
    Возвращает обратно в «Как это работает».
    """
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Назад", callback_data="menu_how")],
        [InlineKeyboardButton("⬅️ В меню", callback_data="menu_back")],
    ])


# ==========================
# МЕНЮ-КЛАВИАТУРЫ (menu_*)
# ==========================

def build_menu_topics_keyboard(selected_topics):
    """Клавиатура мультивыбора тем для меню."""
    buttons = []
    selected_topics = selected_topics or []

    for key, title in TOPICS.items():
        mark = "✅ " if key in selected_topics else ""
        buttons.append([
            InlineKeyboardButton(
                f"{mark}{title}",
                callback_data=f"menu_topic_{key}",
            )
        ])

    buttons.append([
        InlineKeyboardButton("Готово ✅", callback_data="menu_finish_topics")
    ])
    return InlineKeyboardMarkup(buttons)


def build_menu_tones_keyboard(selected_tone):
    """Клавиатура выбора тональности для меню."""
    buttons = []
    for key, title in TONES.items():
        mark = "✅ " if key == selected_tone else ""
        buttons.append([
            InlineKeyboardButton(
                f"{mark}{title}",
                callback_data=f"menu_tone_{key}",
            )
        ])
    return InlineKeyboardMarkup(buttons)


def build_menu_mascot_keyboard(selected_mascot):
    """Клавиатура выбора маскота для меню."""
    buttons = []
    for key, title in MASCOTS.items():
        mark = "✅ " if key == selected_mascot else ""
        buttons.append([
            InlineKeyboardButton(
                f"{mark}{title}",
                callback_data=f"menu_mascot_{key}",
            )
        ])
    return InlineKeyboardMarkup(buttons)


def build_menu_time_keyboard(selected_time=None):
    """Клавиатура выбора единого времени для меню."""
    buttons = []
    for t in SEND_TIMES:
        mark = "✅ " if t == selected_time else ""
        buttons.append([
            InlineKeyboardButton(
                f"{mark}{t}",
                callback_data=f"menu_time_all_{t}",
            )
        ])
    return InlineKeyboardMarkup(buttons)


# Список доступных таймзон пользователя (GMT+10 ... GMT+0)
TZ_OFFSETS = list(range(10, -1, -1))

TZ_LABELS = {
    10: "GMT+10 — Владивосток",
    9:  "GMT+9 — Якутск, Токио",
    8:  "GMT+8 — Иркутск, Пекин",
    7:  "GMT+7 — Красноярск, Бангкок",
    6:  "GMT+6 — Омск, Алматы",
    5:  "GMT+5 — Екатеринбург, Ташкент",
    4:  "GMT+4 — Самара, Баку",
    3:  "GMT+3 — Москва, Санкт-Петербург, Минск",
    2:  "GMT+2 — Киев, Вильнюс, Тель-Авив",
    1:  "GMT+1 — Берлин, Париж, Рим",
    0:  "GMT+0 — Лондон, Лиссабон",
}


def build_menu_tz_keyboard(selected_offset=None):
    """Клавиатура выбора таймзоны для меню (с городами)."""
    buttons = []

    for off in TZ_OFFSETS:
        label = TZ_LABELS.get(off, f"GMT+{off}")
        mark = "✅ " if off == selected_offset else ""
        buttons.append([
            InlineKeyboardButton(
                f"{mark}{label}",
                callback_data=f"menu_tz_{off}",
            )
        ])

    buttons.append([
        InlineKeyboardButton("Готово ✅", callback_data="menu_finish_tz")
    ])

    return InlineKeyboardMarkup(buttons)


# ==========================
# ФОРМАТТЕРЫ
# ==========================

def _format_user_settings(user: dict) -> str:
    topics = user.get("topics", []) or []
    topics = [t for t in topics if t in TOPICS]
    topics_str = ", ".join(TOPICS[t] for t in topics) if topics else "не выбраны"

    tone_key = user.get("tone", "calm")
    tone_str = TONES.get(tone_key, tone_key)

    mascot_key = user.get("mascot", "cat")
    mascot_str = MASCOTS.get(mascot_key, mascot_key)

    weather_city = user.get("weather_city")
    if "weather" in topics:
        city_str = weather_city or "не указан"
        city_line = f"\n**Город для погоды:** {city_str}"
    else:
        city_line = ""

    return (
        f"**Рубрики:** {topics_str}\n"
        f"**Тональность:** {tone_str}\n"
        f"**Маскот:** {mascot_str}"
        f"{city_line}\n"
    )


def _format_user_time(user: dict) -> str:
    send_time = user.get("send_time")
    if send_time not in SEND_TIMES:
        send_time = None

    tz_offset = user.get("tz_offset")
    try:
        tz_offset = int(tz_offset) if tz_offset is not None else None
    except Exception:
        tz_offset = None

    time_str = send_time or "не выбрано"
    tz_str = f"GMT+{tz_offset}" if tz_offset is not None else "не выбрана"

    return f"**Время:** {time_str}\n**Таймзона:** {tz_str}\n"


def _get_balance_text(user: dict) -> str:
    """
    Баланс показываем в рублях, но храним в копейках.
    Новый источник — user["balance"] (копейки).
    Fallback — старый user["balance_rub"] (рубли).
    """
    # пробуем новое поле balance (копейки)
    balance_kop = user.get("balance")
    try:
        balance_kop = int(balance_kop) if balance_kop is not None else None
    except Exception:
        balance_kop = None

    # если нового поля нет — берём старое balance_rub (рубли)
    if balance_kop is None:
        try:
            old_rub = int(user.get("balance_rub", 0) or 0)
        except Exception:
            old_rub = 0
        balance_kop = old_rub * 100

    # вывод в рублях
    balance_rub = balance_kop // 100

    # 3 рубля = 300 копеек
    days = balance_kop // 300

    return (
        f"💰 **Баланс:** {balance_rub}₽\n"
        f"📆 **Осталось дней спокойствия: ** ~{days}\n\n"
        f"Ты можешь пополнить баланс по ссылке https://t.me/tribute/app?startapp=ppWp, или пригласить друга и получить 7 дней спокойствия!"
        f"Мы списываем 3 рубля в день как оплату подписки"
    )


def _ensure_invite_code(user: dict, user_id: int) -> str:
    """
    Гарантирует, что у пользователя есть invite_code.
    Простой вариант: invite_code = str(user_id)
    """
    code = user.get("invite_code")
    if not code:
        code = str(user_id)
        user["invite_code"] = code
    return code


def _build_invite_link(invite_code: str) -> str:
    BOT_USERNAME = os.getenv("BOT_USERNAME", "Clearfeeddev_bot")
    return f"https://t.me/{BOT_USERNAME}?start=ref_{invite_code}"


def _update_digest_job_data(context, chat_id: int, topics, tone, mascot, weather_city=None):
    """Обновляем data у существующей ежедневной джобы без запуска поста."""
    job_queue = context.application.job_queue
    if job_queue is None:
        return

    jobs = job_queue.get_jobs_by_name(f"digest_{chat_id}") or []
    for j in jobs:
        try:
            data = j.data or {}
            data["topics"] = topics
            data["tone"] = tone
            data["mascot"] = mascot
            if weather_city:
                data["weather_city"] = weather_city
            j.data = data
        except Exception:
            pass


def _reschedule_digest_job_time(context, chat_id: int, send_time: str, tz_offset: int):
    """Переназначаем ежедневную джобу на новое время/таймзону без run_once."""
    job_queue = context.application.job_queue
    if job_queue is None:
        return

    from datetime import time as dtime, timedelta, timezone
    from digest_command import scheduled_digest_job

    # удаляем старые
    for j in job_queue.get_jobs_by_name(f"digest_{chat_id}"):
        j.schedule_removal()

    # достаём текущие параметры из users.json, чтобы не потерять их
    user_id = chat_id
    try:
        user_id = int(context.user_data.get("user_id") or user_id)
    except Exception:
        pass

    u = get_user(user_id) or {}
    topics = u.get("topics", []) or []
    tone = u.get("tone", "calm")
    mascot = u.get("mascot", "cat")

    job_data = {
        "topics": topics,
        "tone": tone,
        "mascot": mascot,
        "tz_offset": tz_offset,
    }

    hour, minute = map(int, send_time.split(":"))
    user_send_time = dtime(hour=hour, minute=minute)

    tzinfo = timezone(timedelta(hours=tz_offset))
    try:
        job_queue.run_daily(
            scheduled_digest_job,
            time=user_send_time,
            name=f"digest_{chat_id}",
            chat_id=chat_id,
            data=job_data,
            timezone=tzinfo,
        )
    except TypeError:
        server_time_str = calc_server_time_str(send_time, tz_offset)
        sh, sm = map(int, server_time_str.split(":"))
        server_send_time = dtime(hour=sh, minute=sm)
        job_queue.run_daily(
            scheduled_digest_job,
            time=server_send_time,
            name=f"digest_{chat_id}",
            chat_id=chat_id,
            data=job_data,
        )


# ==========================
# ПУБЛИЧНЫЕ ХЕНДЛЕРЫ
# ==========================

async def menu_command(update, context):
    """
    /menu — показывает главное меню.
    """
    # ЛОГИРОВАНИЕ ОТКРЫТИЯ МЕНЮ
    try:
        user_id = update.effective_user.id if update.effective_user else None
        chat_id = update.effective_chat.id if update.effective_chat else None
        log_event(
            "menu_open",
            user_id=user_id,
            chat_id=chat_id,
            payload={},
        )
    except Exception:
        pass

    await update.message.reply_text(
        "Меню 👇",
        reply_markup=build_menu_keyboard(),
    )


async def handle_menu_callback(update, context):
    """
    Все callback из меню.
    """
    query = update.callback_query
    await query.answer()
    data = query.data

    # ====== Блок «Как это работает» ======
    if data == "menu_how":
        # Корневой экран «Как это работает»
        await query.edit_message_text(
            HOW_IT_WORKS_TEXT,
            reply_markup=_build_menu_how_keyboard(),
        )
        return

    if data == "menu_how_news":
        await query.edit_message_text(
            INTRO_HOW_NEWS_SELECTION_TEXT,
            reply_markup=_build_menu_info_back_keyboard(),
        )
        return

    if data == "menu_how_tone":
        await query.edit_message_text(
            INTRO_WHAT_IS_TONE_TEXT,
            reply_markup=_build_menu_info_back_keyboard(),
        )
        return

    if data == "menu_how_mascot":
        await query.edit_message_text(
            INTRO_WHO_IS_MASCOT_TEXT,
            reply_markup=_build_menu_info_back_keyboard(),
        )
        return

    if data == "menu_how_pricing":
        await query.edit_message_text(
            INTRO_IS_IT_FREE_TEXT,
            reply_markup=_build_menu_info_back_keyboard(),
        )
        return

    # ========= Дальше — существующая логика меню =========

    user_id = query.from_user.id
    chat_id = query.message.chat_id
    user = get_user(user_id) or {}

    # всегда подстрахуем ключевые поля
    user.setdefault("topics", [])
    user.setdefault("tone", "calm")
    user.setdefault("mascot", "cat")
    user.setdefault("send_time", None)
    user.setdefault("tz_offset", None)
    user.setdefault("weather_city", None)
    user.setdefault("balance_rub", 0)
    user.setdefault("plan_status", "inactive")
    user.setdefault("invite_code", None)

    # ---------- BACK ----------
    if data == "menu_back":
        # лог: возврат в главное меню
        try:
            log_event(
                "menu_back",
                user_id=user_id,
                chat_id=chat_id,
                payload={"source": "menu"},
            )
        except Exception:
            pass

        await query.edit_message_text(
            "Меню 👇",
            reply_markup=build_menu_keyboard(),
        )
        return

    # ---------- BALANCE ----------
    if data == "menu_balance":
        # лог: заход в баланс
        try:
            log_event(
                "menu_balance_open",
                user_id=user_id,
                chat_id=chat_id,
                payload={
                    "balance": user.get("balance"),
                    "plan_status": user.get("plan_status"),
                },
            )
        except Exception:
            pass

        text = _get_balance_text(user)
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=build_back_keyboard(),
            disable_web_page_preview=True,
        )
        return

    # ---------- SETTINGS ROOT ----------
    if data == "menu_settings":
        # лог: открытие настроек
        try:
            log_event(
                "menu_settings_open",
                user_id=user_id,
                chat_id=chat_id,
                payload={
                    "topics": user.get("topics", []),
                    "tone": user.get("tone"),
                    "mascot": user.get("mascot"),
                },
            )
        except Exception:
            pass

        text = "Текущие настройки:\n\n" + _format_user_settings(user) + "\nХочешь изменить?"
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔁 Перевыбрать настройки", callback_data="menu_repick_settings")],
                [InlineKeyboardButton("⬅️ Назад в меню", callback_data="menu_back")],
            ]),
        )
        return

    # ---------- SETTINGS FLOW START ----------
    if data == "menu_repick_settings":
        # лог: начало перевыбора настроек
        try:
            log_event(
                "menu_settings_repick_start",
                user_id=user_id,
                chat_id=chat_id,
                payload={
                    "prev_topics": user.get("topics", []),
                    "prev_tone": user.get("tone"),
                    "prev_mascot": user.get("mascot"),
                },
            )
        except Exception:
            pass

        context.user_data["menu_reconfig_mode"] = "settings"
        context.user_data["topics"] = user.get("topics", []) or []
        context.user_data["tone"] = user.get("tone", "calm")
        context.user_data["mascot"] = user.get("mascot", "cat")
        context.user_data["weather_city"] = user.get("weather_city")
        context.user_data["awaiting_weather_city"] = False

        await query.edit_message_text(
            "Выбери рубрики заново:",
            reply_markup=build_menu_topics_keyboard(context.user_data["topics"]),
        )
        return

    # --- SETTINGS: topic toggle ---
    if data.startswith("menu_topic_"):
        if context.user_data.get("menu_reconfig_mode") != "settings":
            return

        topic_key = data.replace("menu_topic_", "")
        topics = context.user_data.get("topics", []) or []

        if topic_key in topics:
            topics.remove(topic_key)
            selected = False
        else:
            if topic_key in TOPICS:
                topics.append(topic_key)
            selected = True

        context.user_data["topics"] = topics

        # лог: переключение темы
        try:
            log_event(
                "menu_topics_toggle",
                user_id=user_id,
                chat_id=chat_id,
                payload={
                    "topic": topic_key,
                    "selected": selected,
                    "current_topics": topics,
                },
            )
        except Exception:
            pass

        await query.edit_message_reply_markup(
            reply_markup=build_menu_topics_keyboard(topics)
        )
        return

    # --- SETTINGS: finish topics ---
    if data == "menu_finish_topics":
        if context.user_data.get("menu_reconfig_mode") != "settings":
            return

        topics = context.user_data.get("topics", []) or []
        topics = [t for t in topics if t in TOPICS]
        context.user_data["topics"] = topics

        # лог: завершение выбора рубрик
        try:
            log_event(
                "menu_topics_finish",
                user_id=user_id,
                chat_id=chat_id,
                payload={"topics": topics},
            )
        except Exception:
            pass

        if not topics:
            await query.edit_message_text("Пожалуйста, выбери хотя бы одну рубрику.")
            return

        if "weather" in topics and not context.user_data.get("weather_city"):
            context.user_data["awaiting_weather_city"] = True
            await query.edit_message_text(
                "Ты выбрал рубрику «Погода» 🌤\n"
                "Напиши, пожалуйста, название города на кириллице "
                "(например: Москва, Санкт-Петербург, Екатеринбург)."
            )
            return

        current_tone = context.user_data.get("tone", "calm")
        await query.edit_message_text(
            "Теперь выбери тональность дайджеста:",
            reply_markup=build_menu_tones_keyboard(current_tone),
        )
        return

    # --- SETTINGS: tone select ---
    if data.startswith("menu_tone_"):
        if context.user_data.get("menu_reconfig_mode") != "settings":
            return

        tone_key = data.replace("menu_tone_", "")
        if tone_key not in TONES:
            tone_key = "calm"
        context.user_data["tone"] = tone_key

        # лог: выбор тональности
        try:
            log_event(
                "menu_tone_select",
                user_id=user_id,
                chat_id=chat_id,
                payload={"tone": tone_key},
            )
        except Exception:
            pass

        current_mascot = context.user_data.get("mascot", "cat")
        await query.edit_message_text(
            "Теперь выбери маскота:",
            reply_markup=build_menu_mascot_keyboard(current_mascot),
        )
        return

    # --- SETTINGS: mascot select + APPLY ---
    if data.startswith("menu_mascot_"):
        if context.user_data.get("menu_reconfig_mode") != "settings":
            return

        mascot_key = data.replace("menu_mascot_", "")
        if mascot_key not in MASCOTS:
            mascot_key = "cat"
        context.user_data["mascot"] = mascot_key

        topics = context.user_data.get("topics", []) or []
        tone = context.user_data.get("tone", "calm")
        mascot = context.user_data.get("mascot", "cat")
        weather_city = context.user_data.get("weather_city")

        # лог: выбор маскота и применение настроек
        try:
            log_event(
                "menu_mascot_select_and_apply",
                user_id=user_id,
                chat_id=chat_id,
                payload={
                    "mascot": mascot_key,
                    "topics": topics,
                    "tone": tone,
                    "weather_city": weather_city,
                },
            )
        except Exception:
            pass

        try:
            user["topics"] = topics
            user["tone"] = tone
            user["mascot"] = mascot
            user["weather_city"] = weather_city
            set_user(user_id, user)
        except Exception:
            pass

        _update_digest_job_data(context, chat_id, topics, tone, mascot, weather_city)

        context.user_data.pop("menu_reconfig_mode", None)

        await query.edit_message_text(
            "✅ Настройки применены.\n\n"
            "Рубрики, город (если нужен), тональность и маскот обновлены.",
            reply_markup=build_back_keyboard(),
        )
        return

    # ---------- TIME ROOT ----------
    if data == "menu_time":
        # лог: открытие блока времени
        try:
            log_event(
                "menu_time_open",
                user_id=user_id,
                chat_id=chat_id,
                payload={
                    "send_time": user.get("send_time"),
                    "tz_offset": user.get("tz_offset"),
                },
            )
        except Exception:
            pass

        text = "Текущее время отправки:\n\n" + _format_user_time(user) + "\nИзменить?"
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔁 Перевыбрать время", callback_data="menu_repick_time")],
                [InlineKeyboardButton("⬅️ Назад в меню", callback_data="menu_back")],
            ]),
        )
        return

    # ---------- TIME FLOW START ----------
    if data == "menu_repick_time":
        # лог: старт перевыбора времени
        try:
            log_event(
                "menu_time_repick_start",
                user_id=user_id,
                chat_id=chat_id,
                payload={
                    "prev_send_time": user.get("send_time"),
                    "prev_tz_offset": user.get("tz_offset"),
                },
            )
        except Exception:
            pass

        context.user_data["menu_reconfig_mode"] = "time"
        context.user_data["send_time"] = user.get("send_time")
        context.user_data["tz_offset"] = user.get("tz_offset")

        current_time = context.user_data.get("send_time")
        await query.edit_message_text(
            "Выбери новое время отправки:",
            reply_markup=build_menu_time_keyboard(current_time),
        )
        return

    # --- TIME: pick time ---
    if data.startswith("menu_time_all_"):
        if context.user_data.get("menu_reconfig_mode") != "time":
            return

        time_str = data.replace("menu_time_all_", "")
        if time_str not in SEND_TIMES:
            return
        context.user_data["send_time"] = time_str

        # лог: выбор времени
        try:
            log_event(
                "menu_time_select_time",
                user_id=user_id,
                chat_id=chat_id,
                payload={"send_time": time_str},
            )
        except Exception:
            pass

        await query.edit_message_text(
            "Теперь выбери свою таймзону:",
            reply_markup=build_menu_tz_keyboard(context.user_data.get("tz_offset")),
        )
        return

    # --- TIME: pick tz ---
    if data.startswith("menu_tz_"):
        if context.user_data.get("menu_reconfig_mode") != "time":
            return

        try:
            off = int(data.replace("menu_tz_", ""))
        except Exception:
            off = None
        if off not in TZ_OFFSETS:
            off = None

        context.user_data["tz_offset"] = off

        # лог: выбор таймзоны
        try:
            log_event(
                "menu_time_select_tz",
                user_id=user_id,
                chat_id=chat_id,
                payload={"tz_offset": off},
            )
        except Exception:
            pass

        await query.edit_message_reply_markup(
            reply_markup=build_menu_tz_keyboard(off)
        )
        return

    # --- TIME: finish tz + APPLY ---
    if data == "menu_finish_tz":
        if context.user_data.get("menu_reconfig_mode") != "time":
            return

        tz_offset = context.user_data.get("tz_offset")
        if tz_offset is None:
            tz_offset = get_server_gmt_offset()
            context.user_data["tz_offset"] = tz_offset

        send_time = context.user_data.get("send_time")
        if send_time not in SEND_TIMES:
            send_time = user.get("send_time")

        # лог: финальное применение времени
        try:
            log_event(
                "menu_time_finish",
                user_id=user_id,
                chat_id=chat_id,
                payload={
                    "send_time": send_time,
                    "tz_offset": tz_offset,
                },
            )
        except Exception:
            pass

        try:
            user["send_time"] = send_time
            user["tz_offset"] = tz_offset
            set_user(user_id, user)
        except Exception:
            pass

        if send_time and tz_offset:
            try:
                _reschedule_digest_job_time(context, chat_id, send_time, int(tz_offset))
            except Exception:
                pass

        context.user_data.pop("menu_reconfig_mode", None)

        await query.edit_message_text(
            "✅ Настройки применены.\n\n"
            f"Новое время: {send_time}\n"
            f"Таймзона: GMT+{tz_offset}",
            reply_markup=build_back_keyboard(),
        )
        return

    # ---------- INVITE ----------
    if data == "menu_invite":
        # лог: открытие блока приглашений
        try:
            log_event(
                "menu_invite_open",
                user_id=user_id,
                chat_id=chat_id,
                payload={},
            )
        except Exception:
            pass

        try:
            from storage import get_or_create_referral_code
            code = get_or_create_referral_code(user_id)
        except Exception:
            code = str(user_id)

        link = _build_invite_link(code)

        try:
            set_user(user_id, user)
        except Exception:
            pass

        await query.edit_message_text(
            "🤝 Твоя личная ссылка-приглашение:\n\n"
            f"{link}\n\n"
            "Если друг пройдёт онбординг и получит первый дайджест — ты получишь еще 7 дней свободы от инфошума",
            reply_markup=build_back_keyboard(),
            disable_web_page_preview=True,
        )
        return