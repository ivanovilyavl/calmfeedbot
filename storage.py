import os
import json
import uuid
from datetime import datetime
from typing import Optional

STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "json")

try:
    from db import get_conn, init_db
except Exception:
    get_conn = None
    init_db = None

STORAGE_FILE = "users.json"


def load_storage():
    """Загружаем всех пользователей из файла (json backend)."""
    if STORAGE_BACKEND == "postgres" and get_conn:
        # для postgres load_storage не нужен
        return {}
    if not os.path.exists(STORAGE_FILE):
        return {}

    try:
        with open(STORAGE_FILE, "r", encoding="utf-8") as f:
            raw = f.read().strip()
            if not raw:
                return {}
            return json.loads(raw)
    except (json.JSONDecodeError, OSError, ValueError):
        # если файл пустой/битый — не падаем, а стартуем с нуля
        return {}


def save_storage(data: dict):
    """Сохраняем всех пользователей в файл (json backend). (как было: без tmp)"""
    if STORAGE_BACKEND == "postgres":
        return

    with open(STORAGE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)


# ==========================
# Billing + Referral + Internal defaults
# ==========================

def ensure_referral_defaults(user: dict) -> dict:
    """
    Поля для рефералки:
    - referral_code: строка (legacy)
    - invited_by: кто пригласил (int tg_id или invite_code 'r_xxx')
    - referral_rewarded: уже начислили бонус пригласившему за ЭТОГО юзера
    """
    if user is None:
        user = {}

    user.setdefault("referral_code", None)
    user.setdefault("invited_by", None)
    user.setdefault("referral_rewarded", False)
    return user


def gen_internal_id() -> str:
    """u_<10 hex>"""
    return "u_" + uuid.uuid4().hex[:10]


def ensure_internal_defaults(user: dict) -> dict:
    """
    - internal_id
    - invite_code (r_<...> на базе internal_id)
    """
    if user is None:
        user = {}

    if not user.get("internal_id"):
        user["internal_id"] = gen_internal_id()

    if not user.get("invite_code"):
        user["invite_code"] = user["internal_id"].replace("u_", "r_", 1)

    return user


def ensure_billing_defaults(user: dict) -> dict:
    """
    Гарантирует, что у пользователя есть все поля для биллинга.
    Ничего не перетираем, только добавляем отсутствующее.
    Формат под billing_service.py:
      balance (копейки), plan_status, last_charge_date, tz_offset, start_bonus_given
    """
    if user is None:
        user = {}

    # мягкая миграция balance_rub → balance (копейки)
    if "balance" not in user and "balance_rub" in user:
        try:
            user["balance"] = int(user.get("balance_rub", 0)) * 100
        except Exception:
            user["balance"] = 0
        try:
            del user["balance_rub"]
        except Exception:
            pass

    user.setdefault("balance", 0)
    user.setdefault("plan_status", "inactive")
    user.setdefault("last_charge_date", None)
    user.setdefault("tz_offset", None)
    user.setdefault("start_bonus_given", False)

    # referral + internal
    user = ensure_referral_defaults(user)
    user = ensure_internal_defaults(user)

    return user


# ==========================
# Core get/set
# ==========================

def get_user(user_id: int) -> dict:
    """Получаем данные конкретного пользователя."""
    if STORAGE_BACKEND == "postgres" and get_conn:
        if init_db:
            init_db()
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT data FROM users WHERE tg_id=%s", (int(user_id),))
            row = cur.fetchone()

        if not row:
            return ensure_billing_defaults({})

        # row может быть tuple (data,) или dict-like
        try:
            raw = row["data"]
        except Exception:
            raw = row[0]

        # data у нас хранится как JSON-строка
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                raw = {}

        return ensure_billing_defaults(raw or {})

    # json fallback
    data = load_storage()
    user = data.get(str(user_id), {})
    return ensure_billing_defaults(user)


def set_user(user_id: int, user_data: dict):
    """Сохраняем данные конкретного пользователя."""
    user_data = ensure_billing_defaults(user_data or {})

    if STORAGE_BACKEND == "postgres" and get_conn:
        if init_db:
            init_db()
        payload = json.dumps(user_data, ensure_ascii=False)
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (tg_id, data)
                VALUES (%s, %s)
                ON CONFLICT (tg_id)
                DO UPDATE SET data = EXCLUDED.data, updated_at = NOW()
                """,
                (int(user_id), payload),
            )
            # важно: commit НЕ глушим, иначе будет "тихо не записалось"
            conn.commit()
        return

    # json fallback
    data = load_storage()
    data[str(user_id)] = user_data
    save_storage(data)


# ==========================
# Topic/time helpers (compat)
# ==========================

def set_user_topic(user_id: int, topic_key: str):
    """Сохраняем выбранную тему (legacy)."""
    user = get_user(user_id)
    user["topic"] = topic_key
    set_user(user_id, user)


def set_user_time(user_id: int, time_slot: str):
    """Сохраняем выбранное время рассылки (legacy)."""
    user = get_user(user_id)
    user["time_slot"] = time_slot
    set_user(user_id, user)


def set_user_topics(user_id: int, topics: list[str]):
    user = get_user(user_id)
    user["topics"] = topics
    set_user(user_id, user)


def get_user_topics(user_id: int) -> list[str]:
    user = get_user(user_id)
    return user.get("topics", [])


def toggle_user_topic(user_id: int, topic_key: str):
    """Добавляет или убирает тему из списка тем пользователя."""
    user = get_user(user_id)
    topics = user.get("topics", [])

    if topic_key in topics:
        topics.remove(topic_key)
    else:
        topics.append(topic_key)

    user["topics"] = topics
    set_user(user_id, user)


# ==========================
# Billing helpers
# ==========================

def update_user(user_id: int, patch: dict) -> dict:
    user = get_user(user_id)
    user.update(patch or {})
    set_user(user_id, user)
    return user


def get_user_balance_kop(user_id: int) -> int:
    user = get_user(user_id)
    try:
        return int(user.get("balance", 0) or 0)
    except Exception:
        return 0


def set_user_balance_kop(user_id: int, balance_kop: int) -> dict:
    return update_user(user_id, {"balance": int(balance_kop)})


def add_user_balance_kop(user_id: int, delta_kop: int) -> dict:
    cur = get_user_balance_kop(user_id)
    return set_user_balance_kop(user_id, cur + int(delta_kop))


def get_plan_status(user_id: int) -> str:
    user = get_user(user_id)
    return user.get("plan_status", "inactive")


def set_plan_status(user_id: int, status: str) -> dict:
    status = "active" if status == "active" else "inactive"
    return update_user(user_id, {"plan_status": status})


def get_last_charge_date(user_id: int):
    user = get_user(user_id)
    return user.get("last_charge_date")


def set_last_charge_date(user_id: int, date_str: str) -> dict:
    return update_user(user_id, {"last_charge_date": date_str})


def today_str_server() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def set_user_tz_offset(user_id: int, tz_offset: int) -> dict:
    try:
        tz_offset = int(tz_offset)
    except Exception:
        tz_offset = None
    return update_user(user_id, {"tz_offset": tz_offset})


# ==========================
# Internal ids + referral API
# ==========================

def ensure_internal_ids(user_id: int) -> dict:
    user = get_user(user_id) or {}
    user = ensure_internal_defaults(user)
    set_user(user_id, user)
    return user


def find_user_by_invite_code(code: str) -> Optional[int]:
    """
    Ищем tg_id пригласившего по invite_code/referral_code.
    Работает и для json, и для postgres.
    """
    if not code:
        return None

    if STORAGE_BACKEND == "postgres" and get_conn:
        if init_db:
            init_db()
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT tg_id, data FROM users")
            rows = cur.fetchall() or []

        for row in rows:
    # row может быть tuple (tg_id, data) или dict {"tg_id": ..., "data": ...}
            if isinstance(row, dict):
                tg_id = row.get("tg_id")
                data = row.get("data")
            else:
                tg_id = row[0]
                data = row[1]

            if isinstance(data, str):
                try:
                    data = json.loads(data)
                except Exception:
                    data = {}

            u = ensure_billing_defaults(data or {})
            if u.get("invite_code") == code or u.get("referral_code") == code:
                try:
                    return int(tg_id)
                except Exception:
                    return None
        return None

    # json backend
    data = load_storage()
    for tg_id_str, u in data.items():
        u = ensure_billing_defaults(u or {})
        if u.get("invite_code") == code or u.get("referral_code") == code:
            try:
                return int(tg_id_str)
            except Exception:
                return None
    return None


def get_or_create_referral_code(user_id: int) -> str:
    """
    Уникальный код для ссылки.
    Приоритет — invite_code.
    fallback — referral_code (legacy).
    """
    user = get_user(user_id)
    code = user.get("invite_code") or user.get("referral_code")

    if not code:
        user = ensure_internal_defaults(user)
        code = user.get("invite_code") or str(user_id)
        user["referral_code"] = code
        set_user(user_id, user)

    return code


def set_invited_by(user_id: int, inviter_id: int):
    """
    inviter_id может быть:
    - telegram id (число / строка-число)
    - invite_code 'r_xxx' (строка)
    """
    user = get_user(user_id) or {}
    if user.get("invited_by"):
        return

    try:
        inviter_value = int(inviter_id)
    except Exception:
        inviter_value = str(inviter_id).strip() if inviter_id is not None else None

    if not inviter_value:
        return

    user["invited_by"] = inviter_value
    user["referral_rewarded"] = False
    set_user(user_id, user)


def mark_referral_rewarded(user_id: int):
    user = get_user(user_id)
    user["referral_rewarded"] = True
    set_user(user_id, user)