from datetime import datetime
from typing import Optional
from perplexity import Perplexity, APIStatusError
from onboarding import TOPICS
from cache import get_text, set_text, today_str
from openai import OpenAI  # ← НОВОЕ
from analytics import log_api_call
import re
import os
import httpx  # он уже у тебя есть в зависимостях из-за PTB
import asyncio


PERPLEXITY_API_KEY = os.getenv("PERPLEXITY_API_KEY")

# Клиенты
client = Perplexity()
gpt_client = OpenAI()      # ← НОВОЕ

# Карта тем -> ссылки на Telegram-каналы (и при желании сайты)
TOPIC_SOURCES = {
    # Экономика — Мир и немного Россия, с упором на тренды и технологии
    "economy": [
        "https://vc.ru",
        "https://www.vedomosti.ru",
        "https://www.kommersant.ru/theme/1963",
        "https://www.forbes.ru",
    ],

    # Бьюти — индустрия красоты, мода, здоровье, lifestyle
    "beauty": [
        "https://allure.com",
        "https://hbeautypapers.com",
        "https://hdazedbeauty.com",
        "https://Mirror-mirror.nl",
        "https://theblueprint.ru",
    ],

    # Наука и космос — открытия, исследования, исследования, космические миссии
    "science_space": [
        "https://nplus1.ru",
        "https://naked-science.ru",
        "https://www.popularmechanics.com",
        "https://www.techinsider.ru/news",
    ],

    # Культура — тренды, дизайн, история, арт
    "culture": [
        "https://arzamas.academy",
        "https://vertigo.com",
        "https://www.culturepartnership.eu",
        "https://://kultprosvet.by",
    ],

    # Высокие технологии — ИИ, робототехника, hi-tech
    "hightech": [
        "https://habr.com",
        "https://hightech.fm",
        "https://www.wired.com",
        "https://techcrunch.com",
    ],
}

# ==== НОВОЕ: конфиг промптов Perplexity по рубрикам ====

DEFAULT_PERPLEXITY_SYSTEM_PROMPT = (
    "Ты новостной аналитик. Ты делаешь подробный, но структурированный обзор по теме, "
    "опираясь на свежие данные из веба. Пиши на русском."
)

# тот же текст, что был в user_prompt, но как шаблон с {topic_title}
DEFAULT_PERPLEXITY_USER_PROMPT_TEMPLATE = (
    "Сделай подробный обзор свежих и самых интересных новостей и контекста по теме «{topic_title}» "
    "выбирай самые интересные и значимые новости, которые могут вызвать живой отклик у читателя"
    "Только за последние сутки.\n\n"
    "- Приоритет для событий, которые встречаются чаще всего.\n"
    "- Выбери только три события.\n"
    "- Расскажи с деталями, цифрами, ссылками, контекстом.\n"
    "- Пиши в виде связного текста с подзаголовками и ссылками на источники внутри.\n"
    "- Абсоолютно всегда оставляй полную ссылку на источник информации в формате начиная с 'https://' .\n"
    "- Ограничивайся 3 пунктами, сделай нормальный 'сырой' обзор, до 800–1000 слов."
)

# Пока для всех рубрик используем один и тот же текст,
# но структура уже позволяет переопределить промпт под каждую тему.
PERPLEXITY_TOPIC_PROMPTS = {

    "economy": {
        "system_prompt": (
            "Ты эксперт по мировой экономике, который делает спокойные, "
            "Понятные обзоры, ориентируясь на действительно значимые для Мира события"
        ),
        "user_prompt": (
            "Собери 3 ключевых новости только за последние сутки по теме «Экономика».\n"
            "- Ориентируйся на западные издания и сайты и события мирового значения.\n"
            "- Максимум одна новость может касаться России. Остальные - про Мир.\n"
            "- Приоритет новостям, которые встречаются чаще всего в Интернете за сутки\n"
            "- По возможности добавляй цифры, динамику и контекст.\n"
            "- Покажи влияние на рынки и жизнь людей.\n"
            "- Обязательно ВСЕГДА вставляй ссылки на источники (https://...)\n"
            "- Объём 800–1000 слов."
        ),
    },

    "beauty": {
        "system_prompt": (
            "Ты редактор модного журнала, который делает нетоксичные, "
            "Понятные обзоры, ориентируясь на пользу и значимость конвента для читателя"
        ),
        "user_prompt": (
            "Собери 3 ключевых статьи, тренда, новости только за последние сутки по теме «lifestyle».\n"
            "- Ориентируйся исключительно на западные издания и сайты.\n"
            "- Максимум одна статья может касаться России. Остальные - про Мир.\n"
            "- Приоритет новостям, которые будут интересны и полезны читателям, "
            "- и не содержат признаков рекламы\n"
            "- Покажи влияние новостей и трендов на жизнь людей.\n"
            "- Обязательно ВСЕГДА вставляй ссылки на источники (https://...)\n"
            "- Объём 800–1000 слов."
        ),
    },

    "science_space": {
        "system_prompt": (
            "Ты редактор научного журнала, который делает простые и понятные обзоры, "
            "Даже если разбираешь очень сложное научное открытие или новости"
        ),
        "user_prompt": (
            "Собери 3 ключевых статьи, научных открытия или новости только за последние сутки по теме «наука и космос».\n"
            "- Ориентируйся исключительно на западные издания и сайты.\n"
            "- Максимум одна статья может касаться космоса. Остальные - про науку.\n"
            "- Приоритет новостям, которые будут интересны и полезны читателям, "
            "- и не содержат признаков рекламы и явного кликбейта\n"
            "- Покажи влияние этих научных открытий на жизнь людей.\n"
            "- Обязательно ВСЕГДА вставляй ссылки на источники (https://...)\n"
            "- Объём 800–1000 слов."
        ),
    },

    "culture": {
        "system_prompt": (
            "Ты редактор журнала о культуре, который делает простые и понятные обзоры, "
            "О самых популярных или значимых явлениях современной культуры, "
            "А также об истории культуры человечества и источниках современных трендов "
        ),
        "user_prompt": (
            "Собери 3 ключевых статьи или новости только за последние сутки, связанные с мировой культурой.\n"
            "- Ориентируйся исключительно на западные издания и сайты.\n"
            "- Максимум одна статья может касаться культуры России. Остальные - про Мир.\n"
            "- Приоритет статьям, которые будут интересны и полезны читателям, "
            "- не содержат признаков рекламы и явного кликбейта,\n"
            "- а также объясняет поведение масс людей и развитие культуры в целом.\n"
            "- Обязательно ВСЕГДА вставляй ссылки на источники (https://...)\n"
            "- Объём 800–1000 слов."
        ),
    },

    "hightech": {
        "system_prompt": (
            "Ты редактор журнала о современных технологиях, который делает увлекательные обзоры,"
            "О самых или значимых изобретениях, стартапах и технологиях "
        ),
        "user_prompt": (
            "Собери 3 ключевых новости только за последние сутки, связанные с презентацией или открытием новых технологий.\n"
            "- Ориентируйся исключительно на западные издания и сайты.\n"
            "- Максимум одна статья может касаться России. Остальные - про Мир.\n"
            "- Выбирай новости, потенциал которых вели в мировом масштабе, "
            "- не содержат признаков рекламы и явного кликбейта,\n"
            "- и объясняй как они вписываются в тренды (ИИ, роботизация и так далее).\n"
            "- Обязательно ВСЕГДА вставляй ссылки на источники (https://...)\n"
            "- Объём 800–1000 слов."
        ),
    },
}


def get_today_key(topic: str) -> str:
    """Если потом вернёшь кэш — ключ: тема + дата."""
    today = datetime.now().strftime("%Y-%m-%d")
    return f"{topic}_{today}"


async def call_perplexity_for_topic_plain(topic: str) -> str:
    """
    Вызов Perplexity:
    даёт максимально подробный обзор по теме (длинный текст),
    который потом будет ужимать и стилизовать GPT.

    Теперь промпт задаётся отдельно для каждой рубрики через PERPLEXITY_TOPIC_PROMPTS,
    но текст дефолтного промпта остался тем же.
    """
    topic_title = TOPICS.get(topic, topic)

    # достаём настройки промпта для конкретной рубрики (или дефолт)
    cfg = PERPLEXITY_TOPIC_PROMPTS.get(topic, {})
    system_prompt = cfg.get("system_prompt", DEFAULT_PERPLEXITY_SYSTEM_PROMPT)
    user_prompt_template = cfg.get("user_prompt", DEFAULT_PERPLEXITY_USER_PROMPT_TEMPLATE)

    # подставляем название рубрики
    user_prompt = user_prompt_template.format(topic_title=topic_title)

    try:
        completion = await asyncio.to_thread(
            lambda: client.chat.completions.create(
                model="sonar",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=1600,
                temperature=0.3,
            )
        )
        # ===== добавляем логирование API =====
        try:
            log_api_call(
                provider="perplexity",
                endpoint="chat.completions",
                user_id=None,  # здесь user_id нет, можно потом протащить, если захочешь
                ok=True,
                extra={"topic": topic, "model": "sonar"},
            )
        except Exception:
            pass
    except APIStatusError as e:
        print("Perplexity APIStatusError:", e.status_code, e.response)
        # логируем неуспешный вызов
        try:
            log_api_call(
                provider="perplexity",
                endpoint="chat.completions",
                user_id=None,
                ok=False,
                extra={"topic": topic, "status": e.status_code},
            )
        except Exception:
            pass
        raise
    except Exception as e:
        print("Perplexity unknown error:", repr(e))
        try:
            log_api_call(
                provider="perplexity",
                endpoint="chat.completions",
                user_id=None,
                ok=False,
                extra={"topic": topic, "error": repr(e)},
            )
        except Exception:
            pass
        raise

    content = completion.choices[0].message.content
    return content.strip()


async def fetch_weather_from_perplexity(city: str, tone: str = "calm", mascot: str = "cat") -> str:
    """
    Запрашивает у Perplexity краткий прогноз погоды для города на сегодня и завтра.
    Добавляет тональность + совет маскота.
    Очищает разметку/табуляции.
    """
    if not PERPLEXITY_API_KEY:
        raise RuntimeError("PERPLEXITY_API_KEY не задан")

    url = "https://api.perplexity.ai/chat/completions"
    headers = {
        "Authorization": f"Bearer {PERPLEXITY_API_KEY}",
        "Content-Type": "application/json",
    }

    # ---- Тональность ----
    if tone == "calm":
        tone_instruction = (
            "Пиши спокойным, поддерживающим голосом. Ясно, мягко, без паники. Посыл = все будет хорошо. Изредка используй эмодзи"
        )
    elif tone == "light":
        tone_instruction = (
            "Пиши чуть дружелюбно, как будто рассказываешь хорошем другу - с иронией и юмором. Изредка используй эмодзи"
        )
    elif tone == "serious":
        tone_instruction = (
            "Пиши делово, чётко и структурированно, как хороший аналитик или журналист."
        )
    elif tone == "thug":
        tone_instruction = (
            "Пиши просто, по-дворовому, иногда грубовато и со сленгом, но без оскорблений. Изредка используй эмодзи"
        )
    else:
        tone_instruction = "Пиши нейтрально."

    # ---- Маскот: совет ----
    if mascot == "cat":
        mascot_tip_style = (
            "Добавь в конце один короткий дружелюбный совет от умного белого кота. "
            "Старайся не повторяться и быть чуть более оригинальным, чем примеры"
            "Примеры советов: 'я бы прихватил зонт', "
            "'я бы надел что-то потеплее', 'береги голову — давление скачет'."
        )
    else:
        mascot_tip_style = (
            "Добавь в конце один короткий энергичный совет от добродушного рыжего пса. "
            "Старайся не повторяться и быть чуть более оригинальным, чем примеры"
            "Примеры советов: 'я бы взял зонт, мало ли!', "
            "'одевайся теплее — я бы так сделал', 'побереги себя, дружище'."
        )

    system_prompt = (
        "Ты — погодный ассистент, который делает краткий и понятный прогноз погоды "
        "для СЕГОДНЯ и ЗАВТРА. Пиши короткими абзацами, без воды.\n"
        f"{tone_instruction}\n"
        "Всегда указывай температуру, осадки, ветер, облачность, важные детали вроде давления.\n"
        "После основного прогноза ОБЯЗАТЕЛЬНО добавь строку со словом 'Источник: ...'\n"
        f"{mascot_tip_style}\n"
        "Убери лишние табы, лишние пустые строки и разметку."
    )

    user_prompt = (
        f"Сделай прогноз погоды для города {city} на сегодня и завтра.\n"
        "Если город не найден — напиши честно, что не нашёл."
    )

    payload = {
        "model": "sonar",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.4,
    }

    async with httpx.AsyncClient(timeout=20.0) as client_http:
        resp = await client_http.post(url, headers=headers, json=payload)
        ok = resp.status_code == 200
        try:
            log_api_call(
                provider="perplexity",
                endpoint="chat.completions",
                user_id=None,
                ok=ok,
                extra={"city": city, "status": resp.status_code},
            )
        except Exception:
            pass
        resp.raise_for_status()
        data = resp.json()

    try:
        content = data["choices"][0]["message"]["content"].strip()
    except Exception:
        content = str(data)

    # финальная очистка
    content = re.sub(r"\t+", " ", content)
    content = re.sub(r"\n{3,}", "\n\n", content)
    content = content.strip()
    # Удаляем футноты вида [1], [12], [3][5] и любые их комбинации
    content = re.sub(r"(?:\[\d+\])+", "", content)
    content = re.sub(r"\*\*[А-Я0-9 ,\.–\-]+\*\*", "", content)

    if not content:
        content = "Не удалось получить прогноз. Попробуй позже."

    return content


def markdown_to_html(text: str) -> str:
    """
    Простейший конвертер Markdown -> HTML
    - **bold** → <b>bold</b>
    - *italic* → <i>italic</i>
    Никак не трогаем URL!
    """
    # Сначала жирный
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)

    # Потом курсив, но аккуратно, чтобы не зацепить "* http://... *"
    text = re.sub(r"\*(?!\s)(.+?)(?<!\s)\*", r"<i>\1</i>", text)

    return text


def extract_urls(text: str):
    """Достаём все http/https-ссылки из текста, в порядке появления."""
    pattern = r"https?://[^\s<)]+"
    urls = re.findall(pattern, text)
    # Уберём дубликаты, сохранив порядок
    seen = set()
    unique = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            unique.append(u)
    return unique


async def build_mascot_greeting(mascot: str, tone: str, raw_text: str) -> str:
    """
    Создаёт короткое приветствие от маскота перед дайджестом.
    Зависит от маскота, тона и общего характера новостей.
    """

    # кто мы
    if mascot == "cat":
        persona = (
            "Ты — белый кот мейн-кун, умный, наблюдательный, слегка высокомерный, "
            "но доброжелательный. "
        )
    else:
        persona = (
            "Ты — рыжий пёс сиба-ину, эмоциональный, энергичный, дружелюбный и честный. "
            "Пиши от первого лица. "
        )

    # описание тона
    tone_map = {
        "calm": "спокойный, мягкий, поддерживающий и успокаивающий тон",
        "light": "лёгкий, дружелюбный, с юмором",
        "serious": "деловой, аккуратный, уверенный тон как у ассистента",
        "thug": "разговорный, слегка дворовый, много сленга, но без оскорблений",
    }
    tone_descr = tone_map.get(tone, "нейтральный тон")

    system_prompt = (
        "Ты создаёшь короткое приветствие в начале новостного дайджеста. "
        "Приветствие должно быть от имени маскота, очень короткое и оригинальное (1–2 фразы). "
        "Ты не знаешь гендер, к кому обращаешься, используй нейтральные приветствия. "
        "Не добавляй фактов. Просто настрой настроение. Изредка используй эмодзи\n\n"
        f"{persona}"
    )

    user_prompt = (
        f"Тон: {tone_descr}.\n\n"
        "Вот краткий сырой контекст новостей. "
        "По нему просто пойми настроение, но не пересказывай новости:\n"
        f"{raw_text[:600]}\n\n"
        "Сделай 1–2 фразы приветствия. Без списка, без заголовков. Обращаешься к одному человеку"
    )

    resp = await asyncio.to_thread(
        lambda: gpt_client.responses.create(
            model="gpt-4.1-mini",
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_output_tokens=80,
        )
    )
    try:
        log_api_call(
            provider="openai",
            endpoint="responses",
            user_id=None,  # сюда можно потом пробросить user_id
            ok=True,
            extra={"context": "build_mascot_greeting"},
        )
    except Exception:
        pass

    try:
        return resp.output_text.strip()
    except Exception:
        return "Привет! Давай посмотрим, что сегодня происходит в мире."


def rewrite_with_gpt(
    topic_title: str,
    raw_text: str,
    tone: str = "calm",
    mascot: str = "cat",   # ← ДОБАВИЛИ
) -> str:
    """
    GPT-надстройка:
    - сокращает длинный текст Perplexity
    - меняет тональность
    - адаптирует под пользователя
    - рассказывает новости от имени маскота с личными реакциями
    """

    if tone == "calm":
        tone_instruction = (
            "Тон: очень спокойный, поддерживающий, успокаивающий. "
            "Фокус на ясности, пользе и ощущении, что мир не рушится. "
            "Можно значительно менять форму подачи, не меняя контекст."
        )
    elif tone == "light":
        tone_instruction = (
            "Тон: лёгкий, дружелюбный, с явно заметным юмором и шутками. "
            "Можно использовать ироничные формулировки, без токсичности и очень грубых шуток. "
            "Можно значительно менять форму подачи, не меняя контекст."
        )
    elif tone == "serious":
        tone_instruction = (
            "Тон: деловой, серьёзный, структурированный. "
            "Похоже на хороший аналитический обзор: минимум лишних эмоций, максимум смысла, "
            "но не сухо, а как умный друг, который всё разложил по полочкам. "
            "Можно значительно менять форму подачи, не меняя контекст."
        )
    elif tone == "thug":
        tone_instruction = (
            "Тон: грубый, дворовый, как простой парень из района, который объясняет новости. "
            "Можно использовать разговорные выражения и стёб, но без мата и ненависти, "
            "с явным перегибом в комичность. Не переходи на личности и не унижай людей или группы людей. "
            "Можно значительно менять форму подачи, не меняя контекст."
        )
    else:
        tone_instruction = "Тон: нейтральный и спокойный."

    # ---- ХАРАКТЕР МАСКОТА ----
    if mascot == "cat":
        mascot_persona = (
            "Ты — умный и наблюдательный белый кот. "
            "Говоришь мягко, спокойно, иногда чуть пафосничаешь. "
            "Не начинай каждую мысль с 'я'. Вместо этого вплетай своё отношение "
            "внутрь текста естественно: 'кажется', 'выглядит любопытно', "
            "'слегка удивило', 'честно говоря, это занятно'. "
            "Реакции краткие, аккуратные, но живые."
        )
    else:
        mascot_persona = (
            "Ты — добродушный и эмоциональный рыжий пёс сиба-ину. "
            "Говоришь тепло и дружелюбно, всегда рад читателю, без перегибов. "
            "Избегай частого 'я'. Вплетай реакции естественно: "
            "'хочется поддержать', 'выглядит вдохновляюще', "
            "'немного волнительно', 'звучит круто'. "
            "Реакции короткие и органичные."
        )

    system_prompt = (
        "Ты маскот пользователя и 'анти-думскролл' редактор. "
        "Ты рассказываешь новости ОТ ПЕРВОГО ЛИЦА, как живой персонаж. "
        "Факты НЕ искажаешь. "
        "В каждом пункте есть 1–3 коротких реакции маскота: удивление, радость, лёгкая тревога, "
        "личные мысли или ассоциации. Изредка используй эмодзи"
        "Реакции не добавляют новых фактов и не меняют смысл — только оживляют подачу.\n\n"
        f"{mascot_persona}"
    )

    user_prompt = (
        f"{tone_instruction}\n\n"
        f"Тема дайджеста: «{topic_title}».\n\n"
        f"Вот сырой материал (от другого ИИ):\n"
        f"---\n{raw_text}\n---\n\n"
        "Сделай дайджест:\n"
        "- РОВНО 3 пункта.\n"
        "- Каждый пункт: короткий заголовок + 1–2 предложения сути.\n"
        "- В каждом пункте ДОЛЖНА быть 1 короткая, органичная реакция маскота.\n"
        "- Пиши от первого лица , но НЕ начинай реакции со слова 'я'. Реакции должны быть естественными вставками в основной текст, а не отдельными фразами.\n"
        "- Не придумывай новые факты.\n"
        "- Сохраняй URL из оригинального текста.\n"
        "- В конце каждого пункта ОБЯЗАТЕЛЬНО:\n"
        "  Источник: https://...\n"
        "- Не добавляй вступление, не добавляй вывод. Сразу пункты."
        "- Сделай табуляцию и разметку, понятную Telegram."
    )

    response = gpt_client.responses.create(
        model="gpt-4.1-mini",
        input=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        max_output_tokens=600,
    )

    try:
        return response.output_text.strip()
    except Exception:
        return str(response)


async def rewrite_thought_of_day_with_gpt(
    raw_text: str,
    tone: str = "calm",
    mascot: str = "cat",
) -> str:
    """
    Делает 'Мысль дня' на основе сегодняшних новостей:
    3–4 предложения: умная цитата/рефлексия + мягкий совет.
    Воодушевляюще, в выбранной тональности, от имени маскота.
    """

    if tone == "calm":
        tone_instruction = (
            "Тон: спокойный, поддерживающий, мягко воодушевляющий."
        )
    elif tone == "light":
        tone_instruction = (
            "Тон: лёгкий, дружелюбный, с тёплой улыбкой и юмором."
        )
    elif tone == "serious":
        tone_instruction = (
            "Тон: серьёзный, мудрый, структурный, как короткая аналитическая философская заметка."
        )
    elif tone == "thug":
        tone_instruction = (
            "Тон: разговорный, чуть дворовый, иногда грубо, но без оскорблений."
        )
    else:
        tone_instruction = "Тон: нейтральный."

    if mascot == "cat":
        mascot_persona = (
            "Ты — умный белый кот мейн-кун: наблюдательный, спокойный, "
            "иногда с кошачьим высокомерием, но доброжелательный."
        )
    else:
        mascot_persona = (
            "Ты — рыжий пёс сиба-ину: живой, добрый, эмоциональный, "
            "но умеешь говорить по делу но иногда слишком радуешься мелочам, как 'хороший мальчик'"
        )

    system_prompt = (
        "Ты маскот пользователя и редактор рубрики «Мысль дня». "
        "Ты читаешь сырой контекст сегодняшних новостей и выдаёшь "
        "одну короткую рефлексию дня.\n\n"
        "Формат ответа:\n"
        "- 3–4 предложения, не больше.\n"
        "- Первое предложение может быть как умная цитата/афоризм или перефразированная мысль.\n"
        "- Дальше 1–2 предложения про смысл/контекст дня.\n"
        "- Заверши мягким практичным советом/установкой.\n"
        "- Пиши воодушевляюще, без морализаторства и без паники.\n"
        "- Никаких списков, никаких заголовков.\n"
        "- Не придумывай факты — только вывод/настроение.\n\n"
        f"{mascot_persona}\n"
        f"{tone_instruction}"
    )

    user_prompt = (
        "Вот краткий сырой контекст сегодняшних новостей (может быть сумбурным):\n"
        f"{raw_text[:1200]}\n\n"
        "Сделай «Мысль дня» в нужном формате."
    )

    resp = await asyncio.to_thread(
        lambda: gpt_client.responses.create(
            model="gpt-4.1-mini",
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_output_tokens=200,
        )
    )
    try:
        log_api_call(
            provider="openai",
            endpoint="responses",
            user_id=None,  # сюда можно потом пробросить user_id
            ok=True,
            extra={"context": "build_mascot_greeting"},
        )
    except Exception:
        pass

    try:
        return resp.output_text.strip()
    except Exception:
        return "Сегодня хороший день, чтобы держаться за смысл и спокойствие — маленькие шаги тоже двигают мир."


def replace_urls_with_link_word(text: str) -> str:
    """
    Находит 'Источник: https://...' или 'Source: https://...'
    и превращает в:
    'Источник: <a href="...">Читать в источнике</a>'
    Работает для КАЖДОЙ ссылки в тексте.
    """
    pattern = r"(Источник:|Source:)\s*(https?://[^\s<]+)"

    def repl(match: re.Match) -> str:
        label = match.group(1)           # 'Источник:' или 'Source:'
        url = match.group(2).rstrip(").,;")  # срезаем хвостовые знаки, если GPT их прилепил
        return f'{label} <a href="{url}">Читать в источнике</a>'

    return re.sub(pattern, repl, text, flags=re.IGNORECASE)


async def generate_digest_for_topic(
    topic: str,
    tone: str = "calm",
    weather_city: Optional[str] = None,
    mascot: str = "cat",
    thought_anchor_topic: Optional[str] = None,
) -> str:

    # ==== КЭШИРОВАНИЕ (добавлено) ====
    # Безопасно подцепляем слой кэша. Если cache.py ещё пустой/выключен — просто не кэшируем.
    try:
        from cache import cache_get, cache_set, is_cache_enabled
    except Exception:
        cache_get = None
        cache_set = None

        def is_cache_enabled() -> bool:
            return False

    def _make_cache_key(*parts: str) -> str:
        today_local = datetime.now().strftime("%Y-%m-%d")
        return f"{today_local}|" + "|".join(parts)

    def _try_get_cached(key: str) -> Optional[str]:
        if is_cache_enabled() and cache_get:
            try:
                return cache_get(key)
            except Exception:
                return None
        return None

    def _try_set_cached(key: str, value: str):
        if is_cache_enabled() and cache_set:
            try:
                # если cache_set принимает ttl — отлично, если нет, просто проигнорим
                try:
                    cache_set(key, value, ttl_seconds=24 * 60 * 60)
                except TypeError:
                    cache_set(key, value)
            except Exception:
                pass
    # ==== /КЭШИРОВАНИЕ ====

    # --- МЫСЛЬ ДНЯ ---
    if topic == "thought_day":
        # якорная рубрика (приходит от digest_command)
        base_topic = thought_anchor_topic or "economy"
        base_title = TOPICS.get(base_topic, base_topic)

        # --- кэш мысли дня (добавлено) ---
        thought_cache_key = _make_cache_key("thought_day", base_topic, tone, mascot)
        cached_thought = _try_get_cached(thought_cache_key)
        if cached_thought:
            return cached_thought
        # --- /кэш мысли дня ---

        try:
            raw_body = await call_perplexity_for_topic_plain(base_topic)
        except Exception as e:
            return (
                "✨ Мысль дня\n\n"
                f"Не получилось собрать контекст по теме «{base_title}» 😔\n"
                f"Ошибка: {e}"
            )

        # короткая рефлексия 3–4 предложения
        system_prompt = (
            "Ты маскот пользователя. На основе новостей одной рубрики "
            "выдай воодушевляющую 'мысль дня': умная цитата/рефлексия + мягкий совет. "
            "3–4 предложения. Без списков. Без новых фактов. "
            "Тональность соблюдай."
        )

        # тон
        tone_map = {
            "calm": "спокойно и поддерживающе",
            "light": "лёгко, тепло и чуть с юмором",
            "serious": "собранно и по делу",
            "thug": "просто, по-дворовому, без грубостей",
        }
        tone_descr = tone_map.get(tone, "нейтрально")

        # маскот-персона
        if mascot == "cat":
            persona = "Ты белый кот мейн-кун, наблюдательный и умный, говоришь мягко."
        else:
            persona = "Ты рыжий пёс сиба-ину, бодрый и дружелюбный, говоришь тепло."

        user_prompt = (
            f"Рубрика: {base_title}.\n"
            f"Тон: {tone_descr}.\n"
            f"{persona}\n\n"
            f"Вот контекст новостей рубрики (сырой):\n"
            f"{raw_body[:1200]}"
        )

        resp = await asyncio.to_thread(
            lambda: gpt_client.responses.create(
                model="gpt-4.1-mini",
                input=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_output_tokens=220,
            )
        )
        try:
            log_api_call(
                provider="openai",
                endpoint="responses",
                user_id=None,  # сюда можно потом пробросить user_id
                ok=True,
                extra={"context": "build_mascot_greeting"},
            )
        except Exception:
            pass

        thought_text = resp.output_text.strip()
        result = f"✨ Мысль дня ✨\n\n{thought_text}"

        # --- сохранить в кэш (добавлено) ---
        _try_set_cached(thought_cache_key, result)
        # --- /сохранить в кэш ---

        return result

    # --- ПОГОДА ---
    if topic == "weather":
        if not weather_city:
            return (
                "🌤 Погода\n\n"
                "Город не настроен. Открой /start и введи город на кириллице."
            )

        # --- кэш погоды (добавлено) ---
        weather_cache_key = _make_cache_key("weather", weather_city.strip().lower(), tone, mascot)
        cached_weather = _try_get_cached(weather_cache_key)
        if cached_weather:
            return cached_weather
        # --- /кэш погоды ---

        try:
            weather_text = await fetch_weather_from_perplexity(weather_city, tone=tone, mascot=mascot)
        except Exception as e:
            return (
                f"🌤 Погода для города {weather_city}\n\n"
                f"Не удалось получить прогноз 😔\nОшибка: {e}"
            )

        result = f"🌤 Погода для города {weather_city}\n\n{weather_text}"

        # --- сохранить в кэш (добавлено) ---
        _try_set_cached(weather_cache_key, result)
        # --- /сохранить в кэш ---

        return result

    topic_title = TOPICS.get(topic, topic)

    # --- кэш обычной рубрики (добавлено) ---
    digest_cache_key = _make_cache_key("digest", topic, tone, mascot)
    cached_digest = _try_get_cached(digest_cache_key)
    if cached_digest:
        return cached_digest
    # --- /кэш обычной рубрики ---

    try:
        raw_body = await call_perplexity_for_topic_plain(topic)
    except Exception as e:
        return (
            f"📰 Дайджест по теме: {topic_title}\n\n"
            f"Сейчас не удалось получить сырой обзор по этой теме 😔\n"
            f"Техническая ошибка Perplexity: {e}"
        )

    if not raw_body:
        return f"📰 Дайджест по теме: {topic_title}\n\nСвежих новостей не нашлось 😔"

    urls = extract_urls(raw_body)

    try:
        final_body = await asyncio.to_thread(
            lambda: rewrite_with_gpt(topic_title, raw_body, tone=tone, mascot=mascot)
        )
    except Exception as e:
        print("GPT rewrite error:", repr(e))
        final_body = raw_body

    text = f"📰 Дайджест по теме: {topic_title}\n\n{final_body}"


    text = markdown_to_html(text)
    text = replace_urls_with_link_word(text)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)

    MAX_TELEGRAM_LEN = 3500
    if len(text) > MAX_TELEGRAM_LEN:
        text = text[: MAX_TELEGRAM_LEN - 3] + "..."

    # --- сохранить в кэш (добавлено) ---
    _try_set_cached(digest_cache_key, text)
    # --- /сохранить в кэш ---

    return text