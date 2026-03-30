# cache.py
import os
import json
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Optional

# Папка и файл кэша
CACHE_DIR = Path(os.getenv("CACHE_DIR", "./cache_store"))
TEXT_CACHE_FILE = CACHE_DIR / "text_cache.json"
BYTES_CACHE_DIR = CACHE_DIR / "bytes"

def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")

def is_cache_enabled() -> bool:
    """
    Включение кэша через переменные окружения.

    PROD (DEV_MODE != 1):
        - кэш ВКЛ по умолчанию
        - выключить можно CACHE_ENABLED=0

    DEV (DEV_MODE == 1):
        - кэш ВЫКЛ по умолчанию, чтобы не мешал разработке
        - включить можно ЯВНО: CACHE_ENABLED=1
    """
    cache_flag = os.getenv("CACHE_ENABLED")
    dev_mode = os.getenv("DEV_MODE") == "1"

    if dev_mode:
        # в деве по умолчанию off, но можно явно включить
        return cache_flag == "1"

    # в проде по умолчанию on
    return (cache_flag or "1") == "1"

def _ensure_dirs():
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    BYTES_CACHE_DIR.mkdir(parents=True, exist_ok=True)

def _load_text_cache() -> dict:
    _ensure_dirs()
    if not TEXT_CACHE_FILE.exists():
        return {}
    try:
        raw = TEXT_CACHE_FILE.read_text(encoding="utf-8").strip()
        if not raw:
            return {}
        return json.loads(raw)
    except Exception:
        # если файл битый/пустой — кэш считаем пустым
        return {}

def _save_text_cache(cache: dict):
    """
    Сохраняем атомарно:
    пишем во временный файл → заменяем основной.
    Это защищает от частичного JSON при параллельных записях.
    """
    _ensure_dirs()

    tmp_file = TEXT_CACHE_FILE.with_suffix(".tmp")
    tmp_file.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    tmp_file.replace(TEXT_CACHE_FILE)

def get_text(key: str) -> Optional[str]:
    cache = _load_text_cache()
    return cache.get(key)

def set_text(key: str, value: str):
    cache = _load_text_cache()
    cache[key] = value
    _save_text_cache(cache)

# -------- bytes cache (для картинок) --------

def _key_to_filename(key: str) -> str:
    h = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return f"{h}.bin"

def get_bytes(key: str) -> Optional[bytes]:
    _ensure_dirs()
    fn = BYTES_CACHE_DIR / _key_to_filename(key)
    if not fn.exists():
        return None
    try:
        return fn.read_bytes()
    except Exception:
        return None

def set_bytes(key: str, data: bytes):
    _ensure_dirs()
    fn = BYTES_CACHE_DIR / _key_to_filename(key)
    fn.write_bytes(data)

def cache_get(key: str) -> Optional[str]:
    return get_text(key)

def cache_set(key: str, value: str, ttl_seconds: Optional[int]=None):
    set_text(key, value)
