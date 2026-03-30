# billing_service.py
# Логика биллинга (без привязки к Telegram/JobQueue).
# Все суммы храним в копейках, чтобы не ловить float-ошибки.

import os
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Optional, Callable, Any


# ====== НАСТРОЙКИ ТАРИФА ======
DAILY_PRICE = 300      # 3 рубля = 300 копеек
START_BONUS = 2100     # 21 рубль = 2100 копеек (7 дней по 3 руб)
REF_BONUS = 2100       # за приглашенного друга тоже +21 руб

STATUS_ACTIVE = "active"
STATUS_INACTIVE = "inactive"


# ====== ВНУТРЕННИЕ ХЭЛПЕРЫ ДЛЯ dict / object ======
def _get(user: Any, key: str, default=None):
    if isinstance(user, dict):
        return user.get(key, default)
    return getattr(user, key, default)

def _set(user: Any, key: str, value):
    if isinstance(user, dict):
        user[key] = value
    else:
        setattr(user, key, value)

def _call(user: Any, method: str, *args, **kwargs):
    fn = _get(user, method, None)
    if callable(fn):
        return fn(*args, **kwargs)
    return None
# ====== /ХЭЛПЕРЫ ======


# ====== ФЛАГ БЫСТРОГО ВЫКЛЮЧЕНИЯ ======
def is_billing_enabled() -> bool:
    """
    BILLING_ENABLED=0  → биллинг полностью выключен (как кэш).
    По умолчанию включён.
    """
    return os.getenv("BILLING_ENABLED", "1") == "1"


# ====== ВРЕМЯ / ДАТА ПО ТАЙМЗОНЕ ПОЛЬЗОВАТЕЛЯ ======
def today_str_for_user(user_tz_offset: Optional[int]) -> str:
    """
    Возвращает YYYY-MM-DD по локальному времени пользователя.
    user_tz_offset — смещение относительно GMT в часах (например, +3, +2, +10).
    Если None — считаем по серверу (UTC).
    """
    try:
        offset = int(user_tz_offset or 0)
    except Exception:
        offset = 0

    tz = timezone(timedelta(hours=offset))
    return datetime.now(tz=tz).strftime("%Y-%m-%d")


# ====== МИНИ-ИНТЕРФЕЙС ПОЛЬЗОВАТЕЛЯ ======

@dataclass
class BillingUserAdapter:
    """
    Если у тебя нет отдельного класса User — можешь в коде
    просто привести dict к этому адаптеру.
    """
    chat_id: int
    balance: int = 0  # копейки
    plan_status: str = STATUS_ACTIVE
    last_charge_date: Optional[str] = None  # "YYYY-MM-DD" по локали пользователя
    tz_offset: Optional[int] = None  # GMT offset in hours

    # функции хранилища (можно подменить на свои)
    save_fn: Optional[Callable[[Any], None]] = None
    ledger_fn: Optional[Callable[[int, str, int, Optional[dict]], None]] = None

    def save(self):
        if self.save_fn:
            self.save_fn(self)

    def add_ledger(self, kind: str, amount: int, meta: Optional[dict] = None):
        if self.ledger_fn:
            self.ledger_fn(self.chat_id, kind, amount, meta or {})


# ====== ИНИЦИАЛЬНЫЙ БОНУС ======
def ensure_start_bonus(user: Any) -> bool:
    """
    Даём стартовый бонус 21 руб *один раз*.
    Возвращает True если бонус начислили, False если уже был.
    Ожидаем, что в user есть флаг start_bonus_given (bool) — если нет, просто создадим.
    """
    if not is_billing_enabled():
        return False

    already = bool(_get(user, "start_bonus_given", False))
    if already:
        return False

    balance = int(_get(user, "balance", 0))
    _set(user, "balance", balance + START_BONUS)
    _set(user, "start_bonus_given", True)
    _set(user, "plan_status", STATUS_ACTIVE)

    try:
        _call(user, "add_ledger", "start_bonus", START_BONUS, {"rub": START_BONUS / 100})
    except Exception:
        pass

    try:
        _call(user, "save")
    except Exception:
        pass

    return True


# ====== РЕФЕРАЛЬНЫЙ БОНУС ======
def add_referral_bonus(user: Any, invited_chat_id: Optional[int] = None) -> None:
    """
    Начисляем +21 руб за приглашенного пользователя.
    """
    if not is_billing_enabled():
        return

    balance = int(_get(user, "balance", 0))
    _set(user, "balance", balance + REF_BONUS)
    _set(user, "plan_status", STATUS_ACTIVE)

    try:
        _call(
            user,
            "add_ledger",
            "referral_bonus",
            REF_BONUS,
            {"invited_chat_id": invited_chat_id, "rub": REF_BONUS / 100},
        )
    except Exception:
        pass

    try:
        _call(user, "save")
    except Exception:
        pass


# ====== ЕЖЕДНЕВНОЕ СПИСАНИЕ ======
def charge_daily_if_needed(user: Any) -> bool:
    """
    Основная функция для scheduled_digest_job.
    Делает списание 3 руб *не чаще 1 раза в сутки по локали пользователя*.
    Возвращает:
      True  → можно отправлять авто-дайджест
      False → нельзя (денег нет)

    ВАЖНО: если списание прошло — доступ есть ВЕСЬ текущий день,
    даже если баланс стал 0 (это и даёт 7 полных дней).
    """
    # Если биллинг выключен — всегда разрешаем
    if not is_billing_enabled():
        return True

    tz_offset = _get(user, "tz_offset", None)
    today = today_str_for_user(tz_offset)

    last_charge = _get(user, "last_charge_date", None)

    # НЮАНС 2: если сегодня уже списывали/пытались — повторно не списываем
    if last_charge == today:
        return _get(user, "plan_status", STATUS_INACTIVE) == STATUS_ACTIVE

    balance = int(_get(user, "balance", 0))

    # денег хватает → списываем РОВНО 3р, минуса не будет
    if balance >= DAILY_PRICE:
        new_balance = balance - DAILY_PRICE
        _set(user, "balance", new_balance)
        _set(user, "last_charge_date", today)

        # УСПЕШНО СПИСАЛИ → active НА ВЕСЬ ДЕНЬ, даже если new_balance == 0
        _set(user, "plan_status", STATUS_ACTIVE)

        try:
            _call(
                user,
                "add_ledger",
                "daily_charge",
                -DAILY_PRICE,
                {"date": today, "rub": DAILY_PRICE / 100}
            )
        except Exception:
            pass

        try:
            _call(user, "save")
        except Exception:
            pass

        return True

    # денег нет → inactive, но фиксируем дату попытки (чтобы не спамить сегодня)
    _set(user, "plan_status", STATUS_INACTIVE)
    _set(user, "last_charge_date", today)

    try:
        _call(user, "add_ledger", "daily_charge_failed", 0, {"date": today})
    except Exception:
        pass

    try:
        _call(user, "save")
    except Exception:
        pass

    return False


# ====== ПРОВЕРКА ДОСТУПА ДЛЯ РУЧНОГО /digest ======
def can_send_manual_digest(user: Any) -> bool:
    """
    Для ручного дайджеста:
    - не списываем ничего
    - если пользователь уже активен сегодня — можно
    - иначе проверяем что хватает на оплату дня
    """
    if not is_billing_enabled():
        return True

    if _get(user, "plan_status", STATUS_INACTIVE) == STATUS_ACTIVE:
        return True

    balance = int(_get(user, "balance", 0))
    return balance >= DAILY_PRICE


# ====== АЛИАСЫ ДЛЯ СОВМЕСТИМОСТИ С БОТОМ ======
def ensure_daily_charge(user: Any) -> bool:
    return charge_daily_if_needed(user)

def is_user_active(user: Any) -> bool:
    return _get(user, "plan_status", STATUS_INACTIVE) == STATUS_ACTIVE

def get_user_balance(user: Any) -> int:
    kop = int(_get(user, "balance", 0))
    return kop // 100
# ====== /АЛИАСЫ ======