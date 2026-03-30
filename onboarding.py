from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from telegram.error import BadRequest
from analytics import log_event
from telegram.constants import ParseMode

# Импортируем функции работы с users.json:
# get_user(id) — прочитать запись пользователя
# set_user(id, data) — сохранить/обновить запись пользователя
from storage import get_user, set_user


# Словарь доступных рубрик дайджеста:
# ключ — внутренний id темы, значение — человекочитаемое название
TOPICS = {
    "economy": "Экономика",
    "beauty": "Бьюти и лайфстайл",
    "science_space": "Наука и космос",
    "culture": "Культура",
    "hightech": "Высокие технологии",
    "weather": "Погода",
    "thought_day": "Мысль дня",
}


# Словарь тональностей:
# ключ — код тональности, значение — название, показываемое пользователю
TONES = {
    "calm": "Успокаивающая",
    "light": "Забавная",
    "serious": "Серьёзная",
    "thug": "Дворовая",
}


# Словарь маскотов:
# ключ — код маскота, значение — имя/эмодзи, показываемые пользователю
MASCOTS = {
    "cat": "Белый котик 😺",
    "dog": "Рыжий пёс 🐶",
}


# Список доступных вариантов времени отправки (один выбор для всех тем)
SEND_TIMES = [
    "08:00", "09:00", "10:00", "11:00", "12:00", "13:00", "17:00",
    "18:00", "19:00", "20:00", "21:00", "22:00"
]

TZ_CITIES = {
    10: "Владивосток / Хабаровск",
    9:  "Якутск / Южно-Сахалинск",
    8:  "Иркутск / Улан-Удэ",
    7:  "Красноярск / Кемерово",
    6:  "Омск / Новокузнецк",
    5:  "Екатеринбург / Пермь",
    4:  "Самара / Ижевск",
    3:  "Москва / Санкт-Петербург",
    2:  "Калининград",
    1:  "Берлин / Варшава / Прага",
    0:  "Лондон / Дублин / Лиссабон",
}

# ==========================
# ТЕКСТЫ ДЛЯ ОНБОРДИНГА
# ==========================

ONB_WELCOME_TEXT = (
    "Привет! мы команда Calm Feed Bot! \n\n"
    "Мы сделали этот бот, чтобы избавить всех нас от инфошума и подписок на сотни одинаковых новостных каналов.\n\n"
    "Просто выбери интересные тебе темы и время рассылки - каждый день мы будем перебирать все актуальные новостные источники присылать тебе дайджест"
)

ONB_HOW_IT_WORKS_TEXT = (
    "Ты выбираешь:\n"
    "- Интересные темы\n"
    "- Тональность (спокойно, весело, серьезно, ...)\n"
    "- Маскота, который будет твоим проводником в мире новостейn"
    "- Время отправки дайджеста\n\n"
    "Каждый мы день будем отправлять тебе персонализированную подборку новостей. "
    "Натренированнный AI выбирает самые значимые новости за сутки в России и Мире.\n\n"
    "Так ты останешься в курсе всех событий и трендов, не думскролля сотни телеграм-каналов с одинаковым контентом."
)

ONB_HOW_NEWS_SELECTION_TEXT = (
    "Нейросети ищут по всему Российском и Мировому интернету новости и статьи по выбранным темам за последние 24 часа. "
    "И подбирают по три самые интересные и популярные статьи и кратко их пересказывают, сохраняя ссылку на первоисточник. \n\n"
    "Наша редакция постоянно дополняет качественные источники для новостей и статей. Если у тебя есть идеи для источников по темам, "
    "не стесняйся присылать их нам по команде /feedback\n\n"
    "Дисклеймер: Список тем будет дополняться, но их количество ограничено и зависит от того, насколько популярным и монетизируемым станет бот. "
    "Мы уже платим за каждое обращение к нейросетям, поэтому это справедливо."
)

ONB_WHAT_IS_TONE_TEXT = (
    "Мы хотим, чтобы бот был человечным и разговаривал на близком для каждого языке. Одни и те же новости он может рассказать по-разному: "
    "успокаивающе, весело, серьезно или как пацанчик с района. Выбирай и экспериментируй, чтобы сделать новостную рассылку приятной лично для тебя.\n\n"
    "Когда появятся идеи для новых тональностей, не стесняйся присылать их нам по команде /feedback\n\n"
    "Дисклеймер: Варианты тональностей будут дополняться, но их количество ограничено и тоже зависит от того, "
    "насколько популярным и монетизируемым станет бот."
)

ONB_WHO_IS_MASCOT_TEXT = (
    "Маскот - это приятный нейросетевой зверек (рыжий пес или белый котик), который будет рассказывать новости, приветствовать и даже расскажет "
    "что-нибудь интересное и ободряющее, если выберешь тему \"мысль дня\"\n\n"
    "Каждая рассылка будет сопровождаться картинкой с милым зверьком. Да, качество генерации не всегда будет идеальным, но это точно сделает бота теплее.\n\n"
    "Дисклеймер: выбор маскотов будет дополняться, как и качество генерируемых картинок. Но их количество и качество ограничено и зависит от того, "
    "насколько популярным и монетизируемым станет бот."
)

ONB_IS_IT_FREE_TEXT = (
    "Мы только запустили бота и следим за его развитием и активностью. Дальнейшее развитие зависит в первую очередь от вас:\n\n"
    "Делись ботом с помощью личной ссылки (тут ссылка) и получай 7 дней доступа к боту за каждого друга, получившего первый дайджест\n\n"
    "Или пополняй счет и пользуйтесь ботом всего за 3 рубля в день\n\n"
    "Мы будем развивать бот и научим его парсить именно ваши источники информации - но для этого нам нужна ваша финансовая поддержка"

)


INTRO_TEXT = ONB_WELCOME_TEXT
HOW_IT_WORKS_TEXT = ONB_HOW_IT_WORKS_TEXT
INTRO_HOW_NEWS_SELECTION_TEXT = ONB_HOW_NEWS_SELECTION_TEXT
INTRO_WHAT_IS_TONE_TEXT = ONB_WHAT_IS_TONE_TEXT
INTRO_WHO_IS_MASCOT_TEXT = ONB_WHO_IS_MASCOT_TEXT
INTRO_IS_IT_FREE_TEXT = ONB_IS_IT_FREE_TEXT

# ==========================
# ХЕЛПЕРЫ ЭКРАНОВ ОНБОРДИНГА
# ==========================

def build_intro_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Как это работает", callback_data="intro_how")],
        [InlineKeyboardButton("Давай начнем", callback_data="intro_start")],
    ])
    return _build_welcome_keyboard()


def _build_how_it_works_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Как работает подбор новостей", callback_data="intro_more_news")],
        [InlineKeyboardButton("Что такое тональность", callback_data="intro_more_tone")],
        [InlineKeyboardButton("Кто такой маскот", callback_data="intro_more_mascot")],
        [InlineKeyboardButton("Это бесплатно?", callback_data="intro_more_pricing")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="intro_back")],
    ])


def _build_info_back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Назад", callback_data="intro_how")],
        [InlineKeyboardButton("Давай начнем", callback_data="intro_start")],
    ])


def build_topics_keyboard(selected_topics):
    """Создаёт клавиатуру мультивыбора рубрик с галочками."""
    buttons = []

    # Для каждой темы добавляем кнопку; выбранные помечаем ✅
    for key, title in TOPICS.items():
        mark = "✅ " if key in selected_topics else ""
        buttons.append([
            InlineKeyboardButton(
                f"{mark}{title}",
                callback_data=f"topic_{key}",
            )
        ])

    # Кнопка завершения выбора тем
    buttons.append([InlineKeyboardButton("✨ Готово ✨ ", callback_data="finish_topics")])

    return InlineKeyboardMarkup(buttons)


def build_tones_keyboard(selected_tone):
    """Создаёт клавиатуру выбора одной тональности с галочкой."""
    buttons = []

    for key, title in TONES.items():
        mark = "✅ " if key == selected_tone else ""
        buttons.append([
            InlineKeyboardButton(
                f"{mark}{title}",
                callback_data=f"tone_{key}",
            )
        ])

    return InlineKeyboardMarkup(buttons)


def build_mascot_keyboard(selected_mascot):
    """Создаёт клавиатуру выбора маскота с галочкой."""
    buttons = []

    for key, title in MASCOTS.items():
        mark = "✅ " if key == selected_mascot else ""
        buttons.append([
            InlineKeyboardButton(
                f"{mark}{title}",
                callback_data=f"mascot_{key}",
            )
        ])

    return InlineKeyboardMarkup(buttons)


def build_global_time_keyboard(selected_time=None):
    """Создаёт клавиатуру выбора времени отправки с галочкой."""
    buttons = []

    for t in SEND_TIMES:
        mark = "✅ " if t == selected_time else ""
        buttons.append([
            InlineKeyboardButton(
                f"{mark}{t}",
                callback_data=f"time_all_{t}",
            )
        ])

    return InlineKeyboardMarkup(buttons)


# Список доступных таймзон пользователя (GMT+10 ... GMT+2)
TZ_OFFSETS = list(range(10, -1, -1))


def build_tz_keyboard(selected_offset=None):
    """Создаёт клавиатуру выбора таймзоны с подсказками городов и галочкой."""
    buttons = []

    for off in TZ_OFFSETS:
        mark = "✅ " if off == selected_offset else ""
        cities = TZ_CITIES.get(off, "")
        label = f"{mark}GMT+{off} — {cities}" if cities else f"{mark}GMT+{off}"

        buttons.append([
            InlineKeyboardButton(
                label,
                callback_data=f"tz_{off}",
            )
        ])

    return InlineKeyboardMarkup(buttons)


def get_server_gmt_offset():
    """
    Возвращает часовой пояс сервера:
    DEV = GMT+3 (если DEV_MODE=1),
    PROD = GMT+2 (по умолчанию).
    """
    import os
    return 3 if os.getenv("DEV_MODE") == "1" else 2


def calc_server_time_str(user_time_str: str, user_gmt_offset: int) -> str:
    """
    Fallback-пересчёт времени пользователя (GMT пользователя) во время сервера (GMT сервера).
    Нужно для PTB версий без параметра timezone= в run_daily.
    """
    from datetime import datetime, timedelta

    server_offset = get_server_gmt_offset()
    delta_hours = server_offset - user_gmt_offset

    hh, mm = map(int, user_time_str.split(":"))
    dt = datetime(2000, 1, 1, hh, mm) + timedelta(hours=delta_hours)

    return dt.strftime("%H:%M")


def ensure_referral_defaults(user: dict) -> dict:
    """
    Добавляет в dict пользователя поля рефералки, если их не было:
    referral_code — уникальный код пользователя для ссылки,
    invited_by — id того, кто пригласил,
    referral_rewarded — флаг, что пригласивший уже получил бонус за этого юзера.

    ВАЖНО: дефолты задаём мягко через setdefault, ничего не перетираем.
    """
    if user is None:
        user = {}

    user.setdefault("referral_code", None)
    user.setdefault("invited_by", None)
    user.setdefault("referral_rewarded", False)

    return user


def get_or_create_referral_code(user_id: int) -> str:
    """
    Возвращает referral_code пользователя.
    Теперь referral_code создаётся/хранится в storage как внутренний ID.
    Здесь — только прокси-вызов, чтобы не плодить логику в двух местах.
    """
    try:
        # алиас, чтобы не было рекурсии по имени
        from storage import get_or_create_referral_code as storage_get_or_create_referral_code
        return storage_get_or_create_referral_code(user_id)
    except Exception:
        # fallback на старую логику, если storage недоступен
        user = ensure_referral_defaults(get_user(user_id))
        code = user.get("referral_code")
        if not code:
            code = str(user_id)
            user["referral_code"] = code
            set_user(user_id, user)
        return code


def set_invited_by(user_id: int, inviter_id):
    """
    Записывает, кто пригласил пользователя.
    inviter_id может быть:
    - телеграм-id (int или строка числа)
    - строковый invite_code (новый формат)

    Основная логика — в storage.set_invited_by, но делаем мягкий fallback.
    """
    try:
        from storage import set_invited_by as storage_set_invited_by
        # Не преобразуем к int — storage сам решит, как это хранить
        storage_set_invited_by(user_id, inviter_id)
        return
    except Exception:
        # fallback на старую логику — просто пишем, что есть
        user = ensure_referral_defaults(get_user(user_id))
        if not user.get("invited_by"):
            # НЕ делаем int(inviter_id), чтобы не падать на строковых кодах
            user["invited_by"] = inviter_id
            user["referral_rewarded"] = False
            set_user(user_id, user)


def mark_referral_rewarded(user_id: int):
    """
    Помечает пользователя как уже «отработанного» для рефералки.
    Основная логика — в storage.
    """
    try:
        from storage import mark_referral_rewarded as storage_mark_referral_rewarded
        storage_mark_referral_rewarded(user_id)
        return
    except Exception:
        # fallback на старую логику
        user = ensure_referral_defaults(get_user(user_id))
        user["referral_rewarded"] = True
        set_user(user_id, user)


async def begin_onboarding(update_or_query, context):
    """
    Универсальная функция старта онбординга.
    Её можно вызвать:
    - из /start (update.message),
    - из callback «Давай начнем» (update.callback_query).
    """

    # Определяем источник вызова: callback или обычное сообщение
    if hasattr(update_or_query, "callback_query") and update_or_query.callback_query:
        query = update_or_query.callback_query
        message = query.message
        is_callback = True
    else:
        message = getattr(update_or_query, "message", None)
        query = None
        is_callback = False

    # Если вдруг нет message (какой-то нестандартный апдейт) — просто выходим
    if not is_callback and message is None:
        return

    # ==========================
    # FIX: записываем invited_by из payload /start ref_<code>
    # Теперь code = invite_code (строка) или telegram_id (число/строка-число).
    # ==========================
    args = getattr(context, "args", None) or []
    payload = (context.user_data.get("start_payload") or (args[0] if args else "")).strip()

    if isinstance(payload, str) and payload.startswith("ref_"):
        ref_code = payload.replace("ref_", "").strip()

        invited_id = (
            query.from_user.id
            if is_callback and query and query.from_user
            else (message.from_user.id if message and message.from_user else None)
        )

        if ref_code and invited_id:
            # Пытаемся "по-умному" резолвить ref_code в inviter_user_id
            resolved_inviter_id = None

            # 1) если это число — считаем telegram-id
            try:
                resolved_inviter_id = int(ref_code)
            except Exception:
                # 2) если нет — пробуем найти по invite_code в storage
                try:
                    from storage import find_user_by_invite_code
                    resolved_inviter_id = find_user_by_invite_code(ref_code)
                except Exception:
                    resolved_inviter_id = None

            # Гарантируем внутренние поля у приглашённого
            try:
                from storage import ensure_internal_ids
                ensure_internal_ids(invited_id)
            except Exception:
                pass

            # Записываем "кто пригласил":
            # в invited_by кладём ИМЕННО ref_code (invite_code или raw id),
            # чтобы maybe_reward_referrer мог с этим работать.
            try:
                set_invited_by(invited_id, resolved_inviter_id or ref_code)
            except Exception:
                pass

            # 🔴 ЛОГИРОВАНИЕ РЕФЕРАЛЬНОГО ВХОДА
            try:
                log_payload = {
                    "inviter_ref_code": ref_code,
                    "payload_raw": payload,
                    "source": "start_ref",
                }
                if resolved_inviter_id:
                    log_payload["inviter_id"] = resolved_inviter_id

                log_event(
                    event_type="referral_attached",
                    user_id=invited_id,
                    chat_id=message.chat_id if message else None,
                    payload=log_payload,
                )
            except Exception:
                # логирование никогда не должно ломать онбординг
                pass

    # чтобы payload не "прилипал" к следующим действиям
    context.user_data.pop("start_payload", None)

    # ==========================
    # /FIX
    # ==========================
    # Сбрасываем и инициализируем онбординг-настройки в user_data
    context.user_data["topics"] = []
    context.user_data["tone"] = "calm"
    context.user_data["mascot"] = "cat"
    context.user_data["send_time"] = None
    context.user_data["weather_city"] = None
    context.user_data["awaiting_weather_city"] = False

    # Если tz_offset ещё не был задан — создаём ключ с None
    if "tz_offset" not in context.user_data:
        context.user_data["tz_offset"] = None

    text = "Для начала спокойной жизни выбери темы:"

    # Редактируем сообщение, если вызов из callback,
    # либо отправляем новое, если вызов через /start
    if is_callback and query is not None:
        await query.edit_message_text(
            text,
            reply_markup=build_topics_keyboard(context.user_data["topics"]),
        )
    elif message is not None:
        await message.reply_text(
            text,
            reply_markup=build_topics_keyboard(context.user_data["topics"]),
        )

async def start_command(update, context):
    """
    /start — показывает приветственный экран с кнопками
    'Как это работает' и 'Давай начнем'.
    """
    message = getattr(update, "message", None)
    if not message:
        return
    # сохраняем payload рефералки, чтобы не потерять его после нажатия кнопки "Давай начнем"
    args = getattr(context, "args", None) or []
    if args:
         context.user_data["start_payload"] = (args[0] or "").strip()

    await message.reply_text(
        INTRO_TEXT,
        reply_markup=build_intro_keyboard(),  # <- та самая клавиатура
        parse_mode=ParseMode.HTML,  # можно убрать, если не нужен HTML
    )

async def handle_callback(update, context):
    """
    Главный обработчик всех callback-кнопок онбординга:
    intro_how / intro_start / выбор рубрик / тональности / маскота / времени / таймзоны.
    """
    query = update.callback_query
    await query.answer()
    data = query.data

    # Если пользователь нажал «Как это работает?» — показываем описание
    if data == "intro_how":
        await query.edit_message_text(
            HOW_IT_WORKS_TEXT,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("Как работает подбор новостей", callback_data="intro_more_news")],
                [InlineKeyboardButton("Что такое тональность", callback_data="intro_more_tone")],
                [InlineKeyboardButton("Кто такой маскот", callback_data="intro_more_mascot")],
                [InlineKeyboardButton("Это бесплатно?", callback_data="intro_more_pricing")],
                [InlineKeyboardButton("⬅️ Назад", callback_data="intro_back")],
                [InlineKeyboardButton("Давай начнем", callback_data="intro_start")],
            ]),
        )
        return

    # Назад к самому первому экрану (INTRO_TEXT)
    if data == "intro_back":
        await query.edit_message_text(
            INTRO_TEXT,
            reply_markup=build_intro_keyboard(),
        )
        return

    # Подэкран: «Как работает подбор новостей»
    if data == "intro_more_news":
        await query.edit_message_text(
            INTRO_HOW_NEWS_SELECTION_TEXT,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("⬅️ Назад", callback_data="intro_how")],
                [InlineKeyboardButton("Давай начнем", callback_data="intro_start")],
            ]),
        )
        return

    # Подэкран: «Что такое тональность»
    if data == "intro_more_tone":
        await query.edit_message_text(
            INTRO_WHAT_IS_TONE_TEXT,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("⬅️ Назад", callback_data="intro_how")],
                [InlineKeyboardButton("Давай начнем", callback_data="intro_start")],
            ]),
        )
        return

    # Подэкран: «Кто такой маскот»
    if data == "intro_more_mascot":
        await query.edit_message_text(
            INTRO_WHO_IS_MASCOT_TEXT,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("⬅️ Назад", callback_data="intro_how")],
                [InlineKeyboardButton("Давай начнем", callback_data="intro_start")],
            ]),
        )
        return

    # Подэкран: «Это бесплатно?»
    if data == "intro_more_pricing":
        await query.edit_message_text(
            INTRO_IS_IT_FREE_TEXT,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("⬅️ Назад", callback_data="intro_how")],
                [InlineKeyboardButton("Давай начнем", callback_data="intro_start")],
            ]),
        )
        return

    # Если пользователь нажал «Давай начнем» — запускаем онбординг с рубрик
    if data == "intro_start":
        await begin_onboarding(update, context)
        return

    user_data = context.user_data

    # Гарантируем, что topics есть и он список
    if "topics" not in user_data or not isinstance(user_data["topics"], list):
        user_data["topics"] = []

    topics = user_data["topics"]

    # Нажатие на конкретную тему: переключаем её в списке topics
    if data.startswith("topic_"):
        topic_key = data.replace("topic_", "")

        if topic_key in topics:
            topics.remove(topic_key)
        else:
            if topic_key in TOPICS:
                topics.append(topic_key)

        user_data["topics"] = topics

        # Обновляем клавиатуру, чтобы галочки отрисовались
        try:
            await query.edit_message_reply_markup(
                reply_markup=build_topics_keyboard(topics)
            )
        except BadRequest as e:
            if "Message is not modified" in str(e):
                pass
            else:
                raise

        return

    # Кнопка «Готово» после выбора тем
    if data == "finish_topics":
        topics = [t for t in topics if t in TOPICS]
        user_data["topics"] = topics

        # Если пользователь не выбрал ничего — просим выбрать хотя бы одну
        if not topics:
            await query.edit_message_text("Пожалуйста, выбери хотя бы одну рубрику.")
            return

        # Если выбрана погода и город ещё не задан — просим ввести город текстом
        if "weather" in topics and not user_data.get("weather_city"):
            user_data["awaiting_weather_city"] = True
            await query.edit_message_text(
                "Ты выбрал рубрику «Погода» 🌤"
                "Напиши, пожалуйста, название города на кириллице "
                "(например: Москва, Санкт-Петербург, Екатеринбург)."
            )
            return

        # Иначе переходим к выбору тональности
        chosen = ", ".join(TOPICS[t] for t in topics)
        current_tone = user_data.get("tone", "calm")

        await query.edit_message_text(
            f"Отлично! Ты выбрал рубрики: {chosen}.\n\n"
            "Теперь выбери тональность рассылки:",
            reply_markup=build_tones_keyboard(current_tone),
        )
        return

    # Нажатие на тональность
    if data.startswith("tone_"):
        tone_key = data.replace("tone_", "")
        if tone_key not in TONES:
            tone_key = "calm"

        user_data["tone"] = tone_key
        current_mascot = user_data.get("mascot", "cat")

        # После выбора тона переходим к выбору маскота
        await query.edit_message_text(
            "Кого сделаем маскотом твоего дайджеста? Он будет рассказывать новости, не обижай его",
            reply_markup=build_mascot_keyboard(current_mascot),
        )
        return

    # Нажатие на маскота
    if data.startswith("mascot_"):
        mascot_key = data.replace("mascot_", "")
        if mascot_key not in MASCOTS:
            mascot_key = "cat"

        user_data["mascot"] = mascot_key

        # После выбора маскота переходим к выбору времени отправки
        current_time = user_data.get("send_time")
        await query.edit_message_text(
            "Теперь выбери время, когда я буду присылать дайджесты каждый день:",
            reply_markup=build_global_time_keyboard(current_time),
        )
        return

    # Нажатие на время отправки
    if data.startswith("time_all_"):
        time_str = data.replace("time_all_", "")

        # Игнорируем странные значения времени
        if time_str not in SEND_TIMES:
            return

        user_data["send_time"] = time_str

        # После времени идём к выбору таймзоны
        await query.edit_message_text(
            "Теперь выбери свой часовой пояс, чтобы мы прислали дайджест вовремя:",
            reply_markup=build_tz_keyboard(user_data.get("tz_offset")),
        )
        return

    # Нажатие на таймзону
    if data.startswith("tz_"):
        try:
            off = int(data.replace("tz_", ""))
        except Exception:
            off = None

        if off not in TZ_OFFSETS:
            off = None

        user_data["tz_offset"] = off

        # Можно оставить обновление клавиатуры (галочка мигнёт),
        # но сразу идём в ветку finish_tz — без отдельной кнопки.
        try:
            await query.edit_message_reply_markup(
                reply_markup=build_tz_keyboard(off)
            )
        except BadRequest as e:
            if "Message is not modified" in str(e):
                pass
            else:
                raise

        # КРИТИЧЕСКОЕ МЕСТО: делаем вид, что нажали finish_tz
        data = "finish_tz"
        # не делаем return — даём коду ниже дойти до блока `if data == "finish_tz":`


    # Кнопка «Готово» после выбора таймзоны — финал онбординга
    # Кнопка «Готово» после выбора таймзоны — финал онбординга
    if data == "finish_tz":
        tz_offset = user_data.get("tz_offset")
        if tz_offset is None:
            tz_offset = get_server_gmt_offset()
            user_data["tz_offset"] = tz_offset

        topics = user_data.get("topics", [])
        tone_key = user_data.get("tone", "calm")
        mascot_key = user_data.get("mascot", "cat")
        time_str = user_data.get("send_time")

        tone_name = TONES.get(tone_key, tone_key)
        mascot_name = MASCOTS.get(mascot_key, mascot_key)
        lines = [f"• {TOPICS.get(t, t)}" for t in topics]

        job_queue = context.application.job_queue
        chat_id = query.message.chat_id
        user_id = query.from_user.id  # ← пригодится и для job_data, и для биллинга

        scheduling_note = (
            "В течение пары минут появится первый дайджест! Дальше - строго по расписанию. Контент обновляется раз в сутки."
            "Мы уже активировали 7 дней бесплатной подписки (включая сегодня), далее - 3 рубля в день. Пополнить счет можно в /menu - кошелек\n\n" 
            "Мы подарим еще 7 дней за приглашенного друга, который создаст первый дайджест по твоей ссылке из /menu \n\n"
            "Бот хочет развиваться (в будущем — персональные источники и Telegram-каналы). Поддержи проект: пополняй баланс, приглашай друзей, присылай обратную связь через /feedback. Спасибо!"
        )

        if job_queue is not None:
            from datetime import time as dtime, timedelta, timezone
            from digest_command import scheduled_digest_job

            hour, minute = map(int, time_str.split(":"))
            user_send_time = dtime(hour=hour, minute=minute)

            # Удаляем предыдущие daily-джобы этого чата, чтобы не было дублей
            for j in job_queue.get_jobs_by_name(f"digest_{chat_id}"):
                j.schedule_removal()

            # 🔹 ВАЖНО: job_data согласовано с контрактом scheduled_digest_job
            job_data = {
                "topics": topics,
                "tone": tone_key,
                "mascot": mascot_key,
                "tz_offset": tz_offset,
                "weather_city": user_data.get("weather_city"),
                "user_id": user_id,
            }

            tzinfo = timezone(timedelta(hours=tz_offset))
            try:
                # Запускаем ежедневную рассылку по времени пользователя
                job_queue.run_daily(
                    scheduled_digest_job,
                    time=user_send_time,
                    name=f"digest_{chat_id}",
                    chat_id=chat_id,
                    data=job_data,
                    timezone=tzinfo,
                )
            except TypeError:
                server_time_str = calc_server_time_str(time_str, tz_offset)
                sh, sm = map(int, server_time_str.split(":"))
                server_send_time = dtime(hour=sh, minute=sm)

                job_queue.run_daily(
                    scheduled_digest_job,
                    time=server_send_time,
                    name=f"digest_{chat_id}",
                    chat_id=chat_id,
                    data=job_data,
                )
            from datetime import datetime, timedelta, timezone

            now_utc = datetime.now(timezone.utc)
            tz = timezone(timedelta(hours=tz_offset))
            now_local = now_utc.astimezone(tz)

            hh, mm = map(int, time_str.split(":"))
            slot_local = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if slot_local <= now_local:
                slot_local = slot_local + timedelta(days=1)

            print(
                f"[SCHEDULE] chat_id={chat_id} user_id={user_id} "
                f"send_time={time_str} tz_offset={tz_offset} "
                f"next_local={slot_local.isoformat()} next_utc={slot_local.astimezone(timezone.utc).isoformat()}",
                flush=True
            )
            # удалить старую first-job (если была)
            for j in job_queue.get_jobs_by_name(f"digest_first_{chat_id}"):
                j.schedule_removal()

            delay_sec = (slot_local.astimezone(timezone.utc) - now_utc).total_seconds()
            if delay_sec < 60:
                delay_sec = 60

            job_queue.run_once(
                scheduled_digest_job,
                when=delay_sec,
                name=f"digest_first_{chat_id}",
                chat_id=chat_id,
                data=job_data,
            )
            print(f"[SCHEDULE_FIRST] chat_id={chat_id} in_sec={int(delay_sec)}", flush=True)
            # ⛔️ УБИРАЕМ run_once — первый дайджест будем слать через handle_digest ниже
            # job_queue.run_once(...)

        else:
            scheduling_note = (
                "Время я запомнил, но авто-рассылка сейчас недоступна — "
                "можно вызывать дайджест вручную командой /digest."
            )

        # Сохраняем выбор в users.json + выдаём стартовый бонус один раз
        try:
            user_id = query.from_user.id
            u = get_user(user_id) or {}

            try:
                from billing_service import ensure_start_bonus
                ensure_start_bonus(u)  # сама обновит balance/start_bonus_given/plan_status
            except Exception:
                # fallback на старую логику, если billing_service недоступен
                if not u.get("start_bonus_given"):
                    u["balance"] = int(u.get("balance", 0) or 0) + 2100
                    u["start_bonus_given"] = True

            u["plan_status"] = "active" if int(u.get("balance", 0) or 0) > 0 else "inactive"
            u["topics"] = topics
            u["tone"] = tone_key
            u["mascot"] = mascot_key
            u["send_time"] = time_str
            u["tz_offset"] = tz_offset

            if user_data.get("weather_city"):
                u["weather_city"] = user_data.get("weather_city")

            set_user(user_id, u)
        except Exception:
            pass

        summary = (
            "Готово! Настройки сохранены.\n\n"
            "Рубрики:\n" +
            "\n".join(lines) +
            f"\n\nТональность: {tone_name}"
            f"\nМаскот: {mascot_name}"
            f"\nЕдиное время рассылки: {time_str}"
            f"\nТаймзона: GMT+{tz_offset}\n\n"
            f"{scheduling_note}"
        )

        try:
            await query.edit_message_text(summary)
        except BadRequest as e:
            if "Message is not modified" in str(e):
                pass
            else:
                raise

        # 🔥 ПОСЛЕ ОНБОРДИНГА СРАЗУ ВЫЗЫВАЕМ handle_digest С ФЕЙКОВЫМ UPDATE
        try:
            from types import SimpleNamespace
            from digest_command import handle_digest

            fake_update = SimpleNamespace(
                message=query.message,              # чтобы handle_digest мог делать reply_text
                effective_chat=query.message.chat, # для chat_id
                effective_user=query.from_user,    # для user_id
            )

            await handle_digest(fake_update, context)
        except Exception as e:
            # Логируем, но не ломаем онбординг
            try:
                log_event(
                    event_type="digest_after_onboarding_error",
                    user_id=user_id,
                    chat_id=chat_id,
                    extra={"error": repr(e)},
                )
            except Exception:
                pass

        return


async def handle_weather_city(update, context):
    """
    Обрабатывает ввод города, если в онбординге выбрана тема «Погода»
    и бот ждёт текстовое сообщение от пользователя.
    """
    user_data = context.user_data

    message = getattr(update, "message", None)
    if not message:
        return

    text = (message.text or "").strip()
    if not text:
        return

    # Если мы сейчас не ждём город — ничего не делаем
    awaiting = bool(user_data.get("awaiting_weather_city"))

    # Fallback: если флаг слетел, но мы в потоке погоды и город ещё не задан — всё равно принимаем ввод
    topics = user_data.get("topics") or []
    if (not awaiting) and ("weather" in topics) and (not user_data.get("weather_city")):
        awaiting = True

    if not awaiting:
        return

    # Нормализуем: "Москва, Россия" -> "Москва"
    city = text.split(",", 1)[0].strip()

    # Проверяем, что город введён кириллицей
    import re
    if not re.match(r"^[А-Яа-яЁё\s\-]+$", city):
        await message.reply_text(
            "Пожалуйста, введи название города на кириллице (например: Москва)."
        )
        return

    # Сохраняем город в user_data и снимаем флаг ожидания
    user_data["weather_city"] = city
    user_data["awaiting_weather_city"] = False

    # Также сохраняем город в chat_data, чтобы scheduled job имел к нему доступ
    context.chat_data["weather_city"] = city

    # (без UX) сохраняем в профиль, чтобы пережить рестарт
    try:
        user_id = update.effective_user.id
        u = get_user(user_id) or {}
        u["weather_city"] = city
        set_user(user_id, u)
    except Exception:
        pass

    # Сообщаем пользователю, что город принят
    await message.reply_text(
        f"Отлично! Буду искать погоду для города: *{city}*.\n"
        "Теперь возвращаемся к настройкам — выбери тональность 😉",
        parse_mode="Markdown",
    )

    # Продолжаем онбординг: показываем выбор тональности
    current_tone = user_data.get("tone", "calm")
    await message.reply_text(
        "Теперь выбери тональность дайджеста:",
        reply_markup=build_tones_keyboard(current_tone),
    )