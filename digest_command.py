import re
import os
import asyncio
from typing import Optional

from datetime import datetime, timedelta, timezone

_SCHEDULED_INFLIGHT = set()

from cache import today_str
from telegram.constants import ParseMode
from telegram.ext import ContextTypes
from digest_service import generate_digest_for_topic, build_mascot_greeting
from image_service import generate_image
from openai import OpenAI
try:
    from analytics import log_event  # основной путь
except Exception:
    log_event = None  # чтобы имя существовало

def _safe_log_event(
    event_type: str,
    user_id=None,
    source: str = "bot",
    properties=None,
    **extra_props,
):
    """
    Safe wrapper around analytics.log_event that never breaks the bot.
    - properties: dict
    - extra_props: доп. ключи, которые сольём в properties
    """
    try:
        props = {}
        if isinstance(properties, dict):
            props.update(properties)
        # extra_props всегда поверх
        props.update(extra_props or {})

        if callable(log_event):
            # ВАЖНО: вызываем log_event с правильной сигнатурой
            log_event(
                event_type=event_type,
                user_id=user_id,
                source=source,
                properties=props,
            )
    except Exception:
        # никогда не роняем бота из-за логирования
        pass
try:
    from billing_service import today_str_for_user
except Exception:
    today_str_for_user = None

# Создаём клиент OpenAI один раз на уровне модуля, чтобы не пересоздавать его при каждом дайджесте.
gpt_client = OpenAI()

# Пробуем импортировать get_user/set_user из storage на уровне файла:
# это нужно, чтобы внутри функций не было локального присваивания get_user/set_user,
# иначе Python будет считать их локальными переменными и даст UnboundLocalError.
# Если storage не доступен (например, в раннем деве) — подставляем безопасные заглушки.
try:
    from storage import get_user, set_user
except Exception:
    def get_user(_uid):
        return {}
    def set_user(_uid, _data):
        return None


from datetime import datetime, timedelta, timezone, time as dtime
# datetime/timedelta/timezone нужны для вычисления дат/времени с учётом tz.
# dtime (alias time) используется как тип времени для JobQueue и конвертаций.


async def maybe_reward_referrer(user_id: int):
    """
    Начисляем бонус пригласившему, если:
    - у приглашённого есть invited_by
    - referral_rewarded == False

    Бонус: 21₽ = 2100 коп.
    Должно работать и на dev, и на prod, даже если в storage нет части функций.
    """
    # 1) читаем приглашённого
    invited = get_user(user_id) or {}

    inviter_ref = invited.get("invited_by")
    already = invited.get("referral_rewarded", False)

    if not inviter_ref or already:
        return

    # не даём саморефералку
    try:
        if str(inviter_ref) == str(user_id):
            return
    except Exception:
        pass

    # 2) резолвим inviter_ref -> inviter_user_id (tg_id)
    inviter_user_id = None

    # вариант A: inviter_ref = число (tg id)
    try:
        inviter_user_id = int(inviter_ref)
    except Exception:
        inviter_user_id = None

    # вариант B: inviter_ref = invite_code вида r_xxx (или другой строковый код)
    if not inviter_user_id:
        # пробуем разные функции, потому что на dev/prod они могли называться по-разному
        resolver_fns = []
        try:
            from storage import find_user_by_invite_code
            resolver_fns.append(find_user_by_invite_code)
        except Exception:
            pass
        try:
            from storage import find_user_by_referral_code
            resolver_fns.append(find_user_by_referral_code)
        except Exception:
            pass
        try:
            from storage import find_user_by_ref_code
            resolver_fns.append(find_user_by_ref_code)
        except Exception:
            pass

        ref_str = str(inviter_ref).strip()
        for fn in resolver_fns:
            try:
                res = fn(ref_str)
                # res может быть int, str-число, dict или None — нормализуем
                if isinstance(res, dict):
                    res = res.get("tg_id") or res.get("user_id") or res.get("id")
                if res is None:
                    continue
                inviter_user_id = int(res)
                break
            except Exception:
                continue

    if not inviter_user_id:
        # не смогли понять, кого награждать
        return

    # 3) начисляем бонус пригласившему (желательно через storage, но есть фолбэк)
    bonus_kop = 2100

    # 3.1 пробуем “правильные” функции storage
    added_ok = False
    try:
        from storage import add_user_balance_kop
        add_user_balance_kop(inviter_user_id, bonus_kop)
        added_ok = True
    except Exception:
        pass

    if not added_ok:
        try:
            from storage import add_user_balance  # иногда в рублях
            # если функция “в рублях”, 21 рубль
            add_user_balance(inviter_user_id, 21)
            added_ok = True
        except Exception:
            pass

    # 3.2 фолбэк: прямое изменение user dict (работает и для JSON и для Postgres-хранилища,
    # если storage.get_user/set_user нормально пишут data обратно)
    if not added_ok:
        try:
            inviter = get_user(inviter_user_id) or {}
            # храним баланс в копейках
            cur = inviter.get("balance")
            try:
                cur_int = int(cur) if cur is not None else 0
            except Exception:
                cur_int = 0
            inviter["balance"] = cur_int + bonus_kop
            set_user(inviter_user_id, inviter)
            added_ok = True
        except Exception:
            pass

    # 4) активируем план пригласившему (если есть такая функция)
    try:
        from storage import set_plan_status
        set_plan_status(inviter_user_id, "active")
    except Exception:
        # фолбэк — руками
        try:
            inviter = get_user(inviter_user_id) or {}
            inviter["plan_status"] = "active"
            set_user(inviter_user_id, inviter)
        except Exception:
            pass

    # 5) увеличим счётчик бонусов (если есть)
    try:
        from storage import inc_ref_bonus_count
        inc_ref_bonus_count(inviter_user_id, 1)
    except Exception:
        pass

    # 6) помечаем приглашённого как “бонус уже выдан”
    invited["referral_rewarded"] = True
    try:
        set_user(user_id, invited)
    except Exception:
        pass
def get_server_tz_offset_hours() -> int:
    """
    Возвращает GMT-смещение сервера в часах.
    В DEV (DEV_MODE=1) сервер считается GMT+3,
    в PROD — GMT+2.
    """
    return 3 if os.getenv("DEV_MODE") == "1" else 2


def local_time_to_server_time(local_time_str: str, user_tz_offset: int) -> dtime:
    """
    Конвертирует локальное время пользователя (HH:MM, в его GMT)
    во время сервера (HH:MM в GMT серверной зоны).
    Используется для корректного планирования run_daily на сервере.
    """

    # Разбираем строку времени пользователя "HH:MM".
    hour, minute = map(int, local_time_str.split(":"))

    # Создаём tz-объект пользователя и сервера по их смещениям.
    user_tz = timezone(timedelta(hours=user_tz_offset))
    server_tz = timezone(timedelta(hours=get_server_tz_offset_hours()))

    # Берём текущее UTC-время.
    now_utc = datetime.now(timezone.utc)

    # Переводим его в таймзону пользователя, чтобы привязать "сегодня" к его дню.
    user_now = now_utc.astimezone(user_tz)

    # Формируем datetime на "сегодня" у пользователя, но с нужным временем рассылки.
    user_dt = user_now.replace(hour=hour, minute=minute, second=0, microsecond=0)

    # Конвертируем этот datetime в таймзону сервера.
    server_dt = user_dt.astimezone(server_tz)

    # Возвращаем только время (HH:MM) для JobQueue.
    return server_dt.time()



def extract_first_news_point(digest_text: str) -> str:
    """
    Берёт текст дайджеста и вытаскивает формулировку первой новости.
    Нужна как короткий якорь для картинки/приветствия.
    """

    candidate = ""  # сюда соберём найденную первую новость

    # Проходим по строкам дайджеста в поисках пункта "1. ..."
    for line in digest_text.splitlines():
        clean = line.strip()

        # Вариант без markdown: "1. ..."
        if clean.startswith("1."):
            candidate = clean[2:].strip()
            break

        # Вариант с markdown жирным пунктом: "**1.** ..."
        if re.match(r"^\*\*?1\.\*\*?", clean):
            candidate = re.sub(r"^\*\*?1\.\*\*?", "", clean).strip()
            break

    # Если не нашли "1." — берём первую непустую строку.
    if not candidate:
        for line in digest_text.splitlines():
            clean = line.strip()
            if clean:
                candidate = clean
                break

    # Если текст пустой совсем — ставим дефолт.
    if not candidate:
        candidate = "новости дня"

    # Чистим HTML-теги.
    candidate = re.sub(r"<[^>]+>", "", candidate)

    # Убираем markdown-жирность и курсив.
    candidate = re.sub(r"\*\*(.+?)\*\*", r"\1", candidate)
    candidate = re.sub(r"\*(.+?)\*", r"\1", candidate)

    # Если в строке есть "Источник:" — обрезаем всё хвостом.
    candidate = candidate.split("Источник:")[0].strip()

    # Возвращаем итог или дефолт.
    return candidate or "новости дня"


async def translate_digests_into_action_and_scene(digests):
    """
    Превращает набор дайджестов в 2 коротких английских фрагмента:
    ACTION (что делает маскот) и SCENE (на каком фоне).
    Эти фрагменты идут в генерацию изображения.
    """

    # Склеиваем все тексты рубрик в один большой русский текст.
    combined_ru = "\n\n".join(text for _, text in digests)

    # Убираем технические заголовки дайджеста.
    combined_ru = re.sub(r"📰\s*Дайджест по теме:[^\n]*", "", combined_ru)

    # Убираем HTML.
    combined_ru = re.sub(r"<[^>]+>", "", combined_ru)

    # Убираем строки с источниками.
    combined_ru = re.sub(r"Источник:\s*https?://\S+", "", combined_ru)

    # Сжимаем лишние пустые строки.
    combined_ru = re.sub(r"\n{2,}", "\n", combined_ru).strip()

    # Если после чистки текст пуст — подставляем нейтральный контекст.
    if not combined_ru:
        combined_ru = "новости про экономику, технологии, науку и культуру"

    # Системный промпт заставляет модель выдать строго ACTION / SCENE
    # и запрещает «азиатские» визуальные элементы.
    system_prompt = (
        "You are a translator and visual scene designer for an image generation system. "
        "You receive a Russian news digest (several short summaries). "
        "Your task: choose ONE concrete action for a mascot (a funny dog or cat) "
        "and ONE background scene that visually reflects the news context. "
        "The scene must NOT reference Asia: no Chinese/Japanese lanterns, hieroglyphs, "
        "pagodas, temples, Asian markets, or Asian city streets. "
        "Respond in EXACTLY this format:\n\n"
        "ACTION: <short action>\n"
        "SCENE: <short scene>\n"
        "No extra text."
    )

    # Пользовательский промпт отдаёт модели текст и просит ACTION/SCENE.
    user_prompt = (
        f"Here is the digest text:\n{combined_ru}\n\n"
        "Produce ACTION and SCENE."
    )

    # Дёргаем модель OpenAI.
    resp = await asyncio.to_thread(
        lambda: gpt_client.responses.create(
            model="gpt-4.1-mini",
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            max_output_tokens=150,
        )
    )

    # Берём сырой текст ответа модели.
    text = resp.output_text.strip()

    action = ""  # сюда положим действие маскота
    scene = ""   # сюда положим описание сцены

    # Парсим строки ответа.
    for line in text.splitlines():
        if line.startswith("ACTION:"):
            action = line.replace("ACTION:", "").strip()
        elif line.startswith("SCENE:"):
            scene = line.replace("SCENE:", "").strip()

    # Если модель дала что-то не по формату — ставим дефолты.
    if not action:
        action = "reacts emotionally to the news"
    if not scene:
        scene = "a neutral modern European-style city environment"

    return action, scene


def build_unified_image_prompt(mascot: str, action: str, scene: str) -> str:
    """
    Собирает финальный промпт для генерации картинки:
    кто маскот + что он делает + какая сцена.
    """

    # В зависимости от выбранного маскота выбираем его описание.
    if mascot == "dog":
        mascot_desc = "a funny semi-realistic orange Shiba Inu dog"
    else:
        mascot_desc = "a funny semi-realistic white Maine Coon cat"

    # Собираем общий промпт без текста на картинке и без азиатских элементов.
    prompt = (
        "Highly detailed digital illustration. "
        f"Main character: {mascot_desc}. "
        f"Show the mascot {action}. "
        f"Background: {scene}. "
        "Environment must be modern, international or European — "
        "avoid ANY Asian visual elements (no lanterns, no hieroglyphs, no pagodas). "
        "No text, no captions."
    )
    return prompt


async def build_image_prompt_from_digests(digests, mascot: str) -> str:
    """
    Берёт дайджесты, вытаскивает из них ACTION/SCENE и строит промпт для картинки.
    """
    action, scene = await translate_digests_into_action_and_scene(digests)
    return build_unified_image_prompt(mascot, action, scene)


async def handle_digest(update, context):
    """
    Обработчик ручного /digest.
    Последовательность:
    1) подтянуть сохранённые настройки пользователя из users.json
    2) проверить биллинг (списать 3₽, если нужно)
    3) начислить реферальный бонус (если это первый дайджест)
    4) сгенерировать тексты рубрик (с кэшем)
    5) сгенерировать картинку (с кэшем)
    6) отправить картинку, потом тексты
    """

    # Локальный импорт os нужен здесь из-за использования os.getenv в DEV-логах.
    import os
    from onboarding import TOPICS

    # user_data — хранилище PTB для текущей сессии пользователя.
    user_data = context.user_data

    # chat_id — id чата, куда отправляем сообщения.
    chat_id = update.effective_chat.id

    # user_id — основной ключ пользователя для storage/billing.
    user_id = update.effective_user.id
# Пытаемся выдать реф-бонус как можно раньше (до биллинга и ранних return).
    try:
        await maybe_reward_referrer(user_id)
    except Exception:
        pass

    # Загружаем пользователя из users.json, чтобы восстановить настройки после перезапуска.
    try:
        saved_user = get_user(user_id) or {}
    except Exception:
        saved_user = {}

    # Если каких-то полей в user_data нет — подтягиваем их из saved_user.
    user_data.setdefault("topics", saved_user.get("topics", []))
    user_data.setdefault("tone", saved_user.get("tone", "calm"))
    user_data.setdefault("mascot", saved_user.get("mascot", "cat"))
    user_data.setdefault("weather_city", saved_user.get("weather_city"))
    user_data.setdefault("send_time", saved_user.get("send_time"))
    user_data.setdefault("tz_offset", saved_user.get("tz_offset"))

    # tz_offset нужен для биллинга и расчёта "сегодня" по локальной дате пользователя.
    tz_offset = user_data.get("tz_offset")
    try:
        tz_offset = int(tz_offset) if tz_offset is not None else None
    except Exception:
        tz_offset = None

    # Город погоды берём либо из user_data (сессия), либо из chat_data (для job).
    weather_city = user_data.get("weather_city") or context.chat_data.get("weather_city")

    # topics — выбранные рубрики; фильтруем по справочнику TOPICS.
    topics = user_data.get("topics", [])
    topics = [t for t in topics if t in TOPICS]

    # tone/mascot — текущие параметры формата.
    tone = user_data.get("tone", "calm")
    mascot = user_data.get("mascot", "cat")

    # ✏️ Лог: старт ручного дайджеста
    try:
        _safe_log_event(
            event_type="digest_start",
            user_id=user_id,
            chat_id=chat_id,
            extra={
                "source": "manual",
                "topics": topics,
                "tone": tone,
                "mascot": mascot,
            },
        )
    except Exception:
        pass

    # Пытаемся импортировать биллинговые функции.
    # Если биллинга нет — используем безопасные заглушки.
    try:
        from billing_service import (
            is_billing_enabled,
            charge_daily_if_needed,
            is_user_active,
            get_user_balance,
        )
    except Exception:
        is_billing_enabled = lambda: False
        charge_daily_if_needed = lambda _u: True
        is_user_active = lambda _u: True
        get_user_balance = lambda _u: 0

    # Если биллинг включён — проверяем и списываем суточную оплату.
    if is_billing_enabled():
        user = get_user(user_id) or {}

        # Прокидываем tz_offset в юзера, чтобы списание шло по локальному дню.
        if tz_offset is not None:
            user["tz_offset"] = tz_offset

        # Пытаемся списать деньги за день (если сегодня ещё не списывали).
        try:
            can_send = charge_daily_if_needed(user)
        except Exception:
            can_send = True

        # Сохраняем обновлённого пользователя обратно в users.json.
        try:
            set_user(user_id, user)
        except Exception:
            pass

        # Если денег нет или план не активен — уведомляем и выходим.
        if (not can_send) or (not is_user_active(user)):
            bal = get_user_balance(user)

            # ✏️ Лог: заблокировано биллингом
            try:
                _safe_log_event(
                    event_type="digest_blocked_billing",
                    user_id=user_id,
                    chat_id=chat_id,
                    extra={
                        "source": "manual",
                        "balance": bal,
                    },
                )
            except Exception:
                pass

            await update.message.reply_text(
                f"Подписка не активна. Пополни баланс через /menu, раздел 'кошелек' или по ссылке https://t.me/tribute/app?startapp=ppWp. Ты можешь пригласить друга по личной ссылке из /menu и получить еще 7 дней. Или расскажи, что останавливает от оплаты с помощью /feedback"
            )
            return

    # Пытаемся выдать реф-бонус (если это первый дайджест у приглашённого).
    try:
        await maybe_reward_referrer(user_id)
    except Exception:
        pass

    # Если темы не выбраны — просим пройти онбординг.
    if not topics:
        # ✏️ Лог: нет тем
        try:
            _safe_log_event(
                event_type="digest_no_topics",
                user_id=user_id,
                chat_id=chat_id,
                extra={"source": "manual"},
            )
        except Exception:
            pass

        await update.message.reply_text("Сначала выбери темы через /start 😊")
        return

    # Сообщаем пользователю, что начинаем сбор.
    await update.message.reply_text(
        "Собираю дайджест по темам: "
        f"{', '.join(TOPICS[t] for t in topics)}\n"
        f"Тональность: {tone}"
    )

    digests = []  # сюда сложим пары (название рубрики, текст)

    # Выбираем якорную рубрику для "мысли дня" и для картинки.
    anchor_topic = None
    for t in topics:
        if t not in ("weather", "thought_day"):
            anchor_topic = t
            break
    anchor_topic = anchor_topic or (topics[0] if topics else "economy")

    # В DEV-режиме печатаем параметры в консоль.
    if os.getenv("DEV_MODE") == "1":
        print("DEV_MODE ON")
        print("topics:", topics)
        print("anchor_topic:", anchor_topic)
        print("tone:", tone, "mascot:", mascot)

    # Пытаемся импортировать кэш.
    # Если кэш не готов — подставляем заглушки, чтобы бот работал как раньше.
    try:
        from cache import get_text, set_text, today_str, is_cache_enabled
    except Exception:
        def get_text(_key):
            return None
        def set_text(_key, _value):
            return None
        def today_str():
            from datetime import datetime as _dt
            return _dt.now().strftime("%Y-%m-%d")
        def is_cache_enabled():
            return False

    # Флаг включённости кэша берём из is_cache_enabled (можно отключать env-ом).
    cache_on = is_cache_enabled()

    # Генерируем дайджесты по каждой рубрике.
    for topic in topics:
        topic_title = TOPICS.get(topic, topic)

        # Формируем ключ кэша на день и параметры пользователя.
        cache_key = None
        if cache_on:
            day = today_str()
            if topic == "weather":
                city_norm = (weather_city or "").strip().lower()
                cache_key = f"digest|{day}|weather|{city_norm}|{tone}|{mascot}"
            elif topic == "thought_day":
                base = (anchor_topic or "economy").strip().lower()
                cache_key = f"digest|{day}|thought_day|{base}|{tone}|{mascot}"
            else:
                t_norm = topic.strip().lower()
                cache_key = f"digest|{day}|{t_norm}|{tone}|{mascot}"

        try:
            # Пробуем взять текст из кэша.
            text = None
            if cache_key:
                cached_text = get_text(cache_key)
                if cached_text:
                    text = cached_text

            # Если в кэше нет — генерируем.
            if text is None:
                if topic == "weather":
                    if not weather_city:
                        text = (
                            "🌤 Погода\n\n"
                            "Город не настроен. Открой /start и введи город на кириллице."
                        )
                    else:
                        text = await generate_digest_for_topic(
                            topic,
                            tone=tone,
                            weather_city=weather_city,
                            mascot=mascot,
                        )
                else:
                    text = await generate_digest_for_topic(
                        topic,
                        tone=tone,
                        mascot=mascot,
                        thought_anchor_topic=anchor_topic,
                    )

                # Сохраняем свежий текст в кэш.
                if cache_key and text:
                    try:
                        set_text(cache_key, text)
                    except Exception:
                        pass

        except Exception as e:
            # Если генерация упала — делаем мягкое сообщение об ошибке.
            text = (
                f"📰 Дайджест по теме: {topic_title}\n\n"
                f"Не удалось получить новости 😔\nОшибка: {e}"
            )

        digests.append((topic_title, text))

    # Пытаемся собрать и отправить картинку.
    try:
        img_prompt = None
        day = today_str()

        # Ключ промпта картинки зависит от дня, якоря и маскота.
        prompt_key = None
        if cache_on:
            prompt_key = f"imgprompt|{day}|{anchor_topic}|{tone}|{mascot}"
            img_prompt = get_text(prompt_key)

        # Если промпта нет в кэше — строим новый по якорной рубрике.
        if not img_prompt:
            anchor_digest = None
            for t_title, t_text in digests:
                if t_title == TOPICS.get(anchor_topic, anchor_topic):
                    anchor_digest = [(t_title, t_text)]
                    break
            if not anchor_digest:
                anchor_digest = digests[:1] if digests else []

            img_prompt = await build_image_prompt_from_digests(anchor_digest, mascot)

            if cache_on and img_prompt and prompt_key:
                try:
                    set_text(prompt_key, img_prompt)
                except Exception:
                    pass

        # Генерируем байты картинки.
        image_bytes = await asyncio.to_thread(generate_image, img_prompt)

        # Пытаемся собрать приветствие маскота.
        try:
            raw_for_greeting = ""
            for t_title, t_text in digests:
                for key, title in TOPICS.items():
                    if title == t_title and key == anchor_topic:
                        raw_for_greeting = t_text
                        break
                if raw_for_greeting:
                    break
            if not raw_for_greeting:
                raw_for_greeting = digests[0][1] if digests else ""

            # Ключ приветствия зависит от дня, якоря, тона и маскота.
            greeting = None
            greet_key = None
            if cache_on:
                greet_key = f"greeting|{day}|{anchor_topic}|{tone}|{mascot}"
                greeting = get_text(greet_key)

            # Если в кэше нет — генерируем новое приветствие.
            if not greeting:
                greeting = await build_mascot_greeting(mascot, tone, raw_for_greeting)
                if cache_on and greet_key:
                    try:
                        set_text(greet_key, greeting)
                    except Exception:
                        pass

        except Exception:
            greeting = "Привет! Я собрал для тебя свежий дайджест на сегодня 😊"

        # Отправляем картинку с подписью.
        await context.bot.send_photo(
            chat_id=chat_id,
            photo=image_bytes,
            caption=greeting,
            parse_mode=ParseMode.HTML,
        )

    except Exception as e:
        # Ошибка картинки не должна ломать тексты.
        print("Image generation error (single image for digest):", repr(e))

        # ✏️ Лог ошибки картинки
        try:
            _safe_log_event(
                event_type="digest_image_error",
                user_id=user_id,
                chat_id=chat_id,
                extra={
                    "source": "manual",
                    "error": repr(e),
                },
            )
        except Exception:
            pass

    # Отправляем тексты рубрик после картинки.
    for topic_title, text in digests:
        await update.message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=False,
        )

    # ✏️ Лог успешной отправки дайджеста
    try:
        _safe_log_event(
            event_type="digest_sent",
            user_id=user_id,
            chat_id=chat_id,
            extra={
                "source": "manual",
                "topics": [t for t, _ in digests],
                "tone": tone,
                "mascot": mascot,
                "topics_count": len(digests),
            },
        )
    except Exception:
        pass


async def scheduled_digest_job(context: ContextTypes.DEFAULT_TYPE):
    """
    Авто-дайджест, который запускается JobQueue.
    Он получает chat_id и job_data из запланированной джобы.
    """

    import os
    import asyncio
    from datetime import datetime, timezone
    from onboarding import TOPICS

    # ==========================
    # ✅ DEDUPLICATION (ADDED)
    # Цель: если два триггера (run_daily + run_once / дубль daily) стартуют почти одновременно,
    # второй НЕ должен отправлять дайджест повторно.
    #
    # Механика:
    # 1) per-chat async Lock внутри процесса (гарантирует, что "параллельно" не поедут две отправки)
    # 2) после успешной отправки записываем timestamp "last_sent" (в память процесса + в cache если он есть)
    # 3) при входе под lock проверяем last_sent; если < DEDUP_WINDOW_SEC — выходим
    #
    # Важно: мы НЕ ставим "sent" до успешной отправки (чтобы не потерять дайджест при падении).
    # ==========================
    DEDUP_WINDOW_SEC = 10 * 60  # 10 минут

    global _SCHEDULED_DEDUP_LOCKS, _SCHEDULED_DEDUP_LAST_SENT  # noqa: PLW0603
    try:
        _SCHEDULED_DEDUP_LOCKS
    except NameError:
        _SCHEDULED_DEDUP_LOCKS = {}  # chat_id -> asyncio.Lock()

    try:
        _SCHEDULED_DEDUP_LAST_SENT
    except NameError:
        _SCHEDULED_DEDUP_LAST_SENT = {}  # chat_id -> unix_ts (float)
    # ==========================

    # chat_id — чат, куда бот должен отправлять авто-дайджест.
    chat_id = getattr(context.job, "chat_id", None)
    try:
        chat_id = int(chat_id) if chat_id is not None else None
    except Exception:
        pass

    # job_data — параметры, с которыми джоба была создана (topics/tone/mascot/...).
    job_data = getattr(context.job, "data", None) or {}

    user_id = job_data.get("user_id") or chat_id
    try:
        user_id = int(user_id) if user_id is not None else None
    except Exception:
        user_id = None

    # ✅ DEDUPLICATION (ADDED): берём lock на чат, чтобы не было параллельных отправок
    if chat_id not in _SCHEDULED_DEDUP_LOCKS:
        _SCHEDULED_DEDUP_LOCKS[chat_id] = asyncio.Lock()
    _dedup_lock = _SCHEDULED_DEDUP_LOCKS[chat_id]

    async with _dedup_lock:
        # ✅ DEDUPLICATION (ADDED): читаем last_sent из памяти процесса + из cache (если доступен)
        now_ts = datetime.now(timezone.utc).timestamp()

        # Попробуем подтянуть last_sent из cache (если модуль cache доступен)
        cached_last_sent_ts = None
        try:
            from cache import get_text as _dedup_cache_get_text, is_cache_enabled as _dedup_is_cache_enabled
            if _dedup_is_cache_enabled():
                _dedup_key = f"dedup_last_sent|scheduled|{chat_id}"
                _raw = _dedup_cache_get_text(_dedup_key)
                if _raw:
                    try:
                        cached_last_sent_ts = float(_raw)
                    except Exception:
                        cached_last_sent_ts = None
        except Exception:
            cached_last_sent_ts = None

        mem_last_sent_ts = _SCHEDULED_DEDUP_LAST_SENT.get(chat_id)
        last_sent_ts = None
        if mem_last_sent_ts is not None and cached_last_sent_ts is not None:
            last_sent_ts = max(mem_last_sent_ts, cached_last_sent_ts)
        else:
            last_sent_ts = mem_last_sent_ts if mem_last_sent_ts is not None else cached_last_sent_ts

        # ✅ DEDUPLICATION (ADDED): если уже отправляли недавно — выходим
        if last_sent_ts is not None and (now_ts - float(last_sent_ts)) < DEDUP_WINDOW_SEC:
            print(
                f"[SCHEDULED_DEDUP_SKIP] chat_id={chat_id} user_id={user_id} "
                f"now_utc={datetime.now(timezone.utc).isoformat()} last_sent_ts={last_sent_ts}",
                flush=True
            )
            return

        print(
            f"[SCHEDULED_START] chat_id={chat_id} user_id={user_id} now_utc={datetime.now(timezone.utc).isoformat()}",
            flush=True
        )

        # job_data — параметры, с которыми джоба была создана (topics/tone/mascot/...).
        job_data = context.job.data or {}

        # Забираем topics из job_data и фильтруем их по доступному справочнику.
        topics = job_data.get("topics", [])
        topics = [t for t in topics if t in TOPICS]

        # Забираем tone/mascot из job_data (fallback на дефолты).
        tone = job_data.get("tone", "calm")
        mascot = job_data.get("mascot", "cat")

        # chat_data PTB хранит данные чата, которые переживают рестарт (если сериализация включена).
        chat_data = {}
        try:
            chat_data = context.application.chat_data.get(chat_id, {})
        except Exception:
            chat_data = {}

        # Город погоды берём из chat_data, если он там был сохранён.
        weather_city = chat_data.get("weather_city")

        # tz_offset берём из chat_data, иначе из job_data.
        tz_offset = chat_data.get("tz_offset")
        if tz_offset is None:
            tz_offset = job_data.get("tz_offset")
        try:
            tz_offset = int(tz_offset) if tz_offset is not None else None
        except Exception:
            tz_offset = None

        # user_id берём из job_data, иначе fallback к chat_id.
        # ВАЖНО: НЕ берём user_id из chat_data, чтобы не создавать "левых" пользователей.
        user_id = job_data.get("user_id") or chat_id
        try:
            user_id = int(user_id)
        except Exception:
            user_id = chat_id

        # Реф-бонус: если первый дайджест пришёл по расписанию (без ручного /digest)
        try:
            await maybe_reward_referrer(user_id)
        except Exception:
            pass

        # ✏️ Лог: старт авто-дайджеста
        try:
            _safe_log_event(
                event_type="digest_start",
                user_id=user_id,
                chat_id=chat_id,
                extra={
                    "source": "scheduled",
                    "topics": topics,
                    "tone": tone,
                    "mascot": mascot,
                },
            )
        except Exception:
            pass

        # Импортируем биллинговые функции (или заглушки).
        try:
            from billing_service import (
                is_billing_enabled,
                charge_daily_if_needed,
                is_user_active,
                get_user_balance,
            )
        except Exception:
            is_billing_enabled = lambda: False
            charge_daily_if_needed = lambda _u: True
            is_user_active = lambda _u: True
            get_user_balance = lambda _u: 0

        # Загружаем пользователя из users.json, чтобы восстановить настройки после рестарта.
        try:
            saved_user = get_user(user_id) or {}
        except Exception:
            saved_user = {}

        # Если topics в джобе пустые — берём их из users.json.
        if not topics:
            topics = saved_user.get("topics", []) or []
            topics = [t for t in topics if t in TOPICS]

        # Если tone/mascot в job_data не задан — восстанавливаем из users.json.
        if not job_data.get("tone") and saved_user.get("tone"):
            tone = saved_user.get("tone", tone)
        if not job_data.get("mascot") and saved_user.get("mascot"):
            mascot = saved_user.get("mascot", mascot)

        # Если город не задан в chat_data — восстанавливаем из users.json.
        if not weather_city and saved_user.get("weather_city"):
            weather_city = saved_user.get("weather_city")

        # Если tz_offset не задан — восстанавливаем из users.json.
        if tz_offset is None and saved_user.get("tz_offset") is not None:
            try:
                tz_offset = int(saved_user.get("tz_offset"))
            except Exception:
                tz_offset = None

        # Если биллинг включён — пытаемся списать деньги за сутки.
        if is_billing_enabled():
            user = get_user(user_id) or {}

            if tz_offset is not None:
                user["tz_offset"] = tz_offset

            try:
                can_send = charge_daily_if_needed(user)
            except Exception:
                can_send = True

            try:
                set_user(user_id, user)
            except Exception:
                pass

            if (not can_send) or (not is_user_active(user)):
                bal = get_user_balance(user)

                # ✏️ Лог: заблокировано биллингом
                try:
                    _safe_log_event(
                        "digest_blocked_billing",
                        user_id=user_id,
                        source="job",
                        properties={
                            "source": "scheduled",
                            "balance": bal,
                        },
                    )
                except Exception:
                    pass

                await context.bot.send_message(
                    chat_id=chat_id,
                    text=f"Подписка не активна. Баланс: {bal}₽. Пополни кошелёк, пригласи друга, или напиши /feedback, чего не хватило боту, чтобы убедить тебя",
                )
                return

        # Если тем нет — уведомляем пользователя.
        if not topics:
            # ✏️ Лог: нет тем
            try:
                _safe_log_event(
                    event_type="digest_no_topics",
                    user_id=user_id,
                    chat_id=chat_id,
                    extra={"source": "scheduled"},
                )
            except Exception:
                pass

            await context.bot.send_message(
                chat_id=chat_id,
                text="Кажется, темы не выбраны. Открой /start и выбери темы 😊",
            )
            return

        # Выбираем якорную рубрику.
        anchor_topic = None
        for t in topics:
            if t not in ("weather", "thought_day"):
                anchor_topic = t
                break
        anchor_topic = anchor_topic or (topics[0] if topics else "economy")

        # Импортируем кэш (или заглушки).
        try:
            from cache import get_text, set_text, today_str, is_cache_enabled
        except Exception:
            def get_text(_key):
                return None
            def set_text(_key, _value):
                return None
            def today_str():
                return datetime.now().strftime("%Y-%m-%d")
            def is_cache_enabled():
                return False

        cache_on = is_cache_enabled()

        # Считаем "сегодня" по таймзоне пользователя.
        try:
            if billing_today_str_for_user:
                from cache import today_str
                day = today_str()
                try:
                    day = billing_today_str_for_user(tz_offset)
                except Exception:
                    day = today_str()
            else:
                day = today_str()
        except NameError:
            day = today_str()

        digests = []

        # Генерируем тексты рубрик с кэшированием.
        for topic in topics:
            topic_title = TOPICS.get(topic, topic)

            cache_key = None
            if cache_on:
                if topic == "weather":
                    city_norm = (weather_city or "").strip().lower()
                    cache_key = f"digest|{day}|weather|{city_norm}|{tone}|{mascot}"
                elif topic == "thought_day":
                    base = (anchor_topic or "economy").strip().lower()
                    cache_key = f"digest|{day}|thought_day|{base}|{tone}|{mascot}"
                else:
                    t_norm = topic.strip().lower()
                    cache_key = f"digest|{day}|{t_norm}|{tone}|{mascot}"

            try:
                text = None
                if cache_key:
                    cached_text = get_text(cache_key)
                    if cached_text:
                        text = cached_text

                if text is None:
                    if topic == "weather":
                        if not weather_city:
                            text = (
                                "🌤 Погода\n\n"
                                "Город не настроен. Открой /start и выбери город."
                            )
                        else:
                            text = await generate_digest_for_topic(
                                topic,
                                tone=tone,
                                weather_city=weather_city,
                                mascot=mascot,
                            )
                    else:
                        text = await generate_digest_for_topic(
                            topic,
                            tone=tone,
                            mascot=mascot,
                            thought_anchor_topic=anchor_topic,
                        )

                    if cache_key and text:
                        try:
                            set_text(cache_key, text)
                        except Exception:
                            pass

            except Exception as e:
                text = (
                    f"📰 Дайджест по теме: {topic_title}\n\n"
                    f"Не удалось получить новости 😔\nОшибка: {e}"
                )

            digests.append((topic_title, text))

        # Генерируем и отправляем картинку.
        try:
            img_prompt = None
            if cache_on:
                prompt_key = f"imgprompt|{day}|{anchor_topic}|{tone}|{mascot}"
                img_prompt = get_text(prompt_key)

            if not img_prompt:
                anchor_digest = None
                for t_title, t_text in digests:
                    if t_title == TOPICS.get(anchor_topic, anchor_topic):
                        anchor_digest = [(t_title, t_text)]
                        break
                if not anchor_digest:
                    anchor_digest = digests[:1] if digests else []

                img_prompt = await build_image_prompt_from_digests(anchor_digest, mascot)

                if cache_on and img_prompt:
                    try:
                        set_text(prompt_key, img_prompt)
                    except Exception:
                        pass

            image_bytes = await asyncio.to_thread(generate_image, img_prompt)

            greeting = None
            if cache_on:
                greet_key = f"greeting|{day}|{anchor_topic}|{tone}|{mascot}"
                greeting = get_text(greet_key)

            if not greeting:
                raw_for_greeting = ""
                for t_title, t_text in digests:
                    if t_title == TOPICS.get(anchor_topic, anchor_topic):
                        raw_for_greeting = t_text
                        break
                if not raw_for_greeting:
                    raw_for_greeting = digests[0][1] if digests else ""

# === FIX: build_mascot_greeting is async, нельзя вызывать через to_thread ===
                greeting = await build_mascot_greeting(mascot, tone, raw_for_greeting)  # CHANGED
# === /FIX ===

                if cache_on:
                    try:
                        set_text(greet_key, greeting)
                    except Exception:
                        pass

            await context.bot.send_photo(
                chat_id=chat_id,
                photo=image_bytes,
                caption=greeting,
                parse_mode=ParseMode.HTML,
            )

        except Exception as e:
            print("Image generation error (scheduled digest):", repr(e))

            # ✏️ Лог ошибки картинки
            try:
                _safe_log_event(
                    event_type="digest_image_error",
                    user_id=user_id,
                    chat_id=chat_id,
                    extra={
                        "source": "scheduled",
                        "error": repr(e),
                    },
                )
            except Exception:
                pass

        # Отправляем тексты рубрик.
        for topic_title, text in digests:
            await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=False,
            )

        # ✅ DEDUPLICATION (ADDED): фиксируем успешную отправку (после всех send_*)
        _SCHEDULED_DEDUP_LAST_SENT[chat_id] = now_ts
        try:
            from cache import set_text as _dedup_cache_set_text, is_cache_enabled as _dedup_is_cache_enabled2
            if _dedup_is_cache_enabled2():
                _dedup_key = f"dedup_last_sent|scheduled|{chat_id}"
                _dedup_cache_set_text(_dedup_key, str(now_ts))
        except Exception:
            pass

        # ✏️ Лог успешной отправки авто-дайджеста
        try:
            _safe_log_event(
                event_type="digest_sent",
                user_id=user_id,
                chat_id=chat_id,
                extra={
                    "source": "scheduled",
                    "topics": [t for t, _ in digests],
                    "tone": tone,
                    "mascot": mascot,
                    "topics_count": len(digests),
                },
            )
        except Exception:
            pass