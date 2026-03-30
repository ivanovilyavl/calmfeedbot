import os
import requests
from cache import get_bytes, set_bytes, today_str, is_cache_enabled
from analytics import log_api_call

STABILITY_API_KEY = os.getenv("STABILITY_API_KEY")


def generate_image(prompt: str) -> bytes:
    """
    Генерирует картинку через Stable Diffusion 3.5 Flash.
    Использует multipart/form-data, как требует SD3 endpoint.
    Возвращает сырые байты PNG (подходят для Telegram send_photo).
    """

    # --------- КЭШ (НОВОЕ) ---------
    # ключ = день + промпт (промпт уже зависит от маскота/рубрики)
    cache_key = f"image:{today_str()}:{prompt}"
    if is_cache_enabled():
        cached = get_bytes(cache_key)
        if cached is not None:
            return cached
    # -------------------------------

    if not STABILITY_API_KEY:
        raise RuntimeError("STABILITY_API_KEY не задан в переменных окружения")

    url = "https://api.stability.ai/v2beta/stable-image/generate/sd3"

    headers = {
        "authorization": f"Bearer {STABILITY_API_KEY}",
        "accept": "image/*",
    }

    data = {
        "model": "sd3.5-flash",
        "prompt": prompt,
        "mode": "text-to-image",
        "output_format": "png",
        "aspect_ratio": "1:1",
    }

    # ---- HTTP-запрос + логирование ----
    try:
        response = requests.post(
            url,
            headers=headers,
            data=data,
            files={"none": ""},
            timeout=60,
        )
    except Exception as e:
        # Логируем сам факт неудачного запроса (до получения response)
        try:
            log_api_call(
                provider="stability",
                endpoint="stable-image/generate/sd3",
                user_id=None,
                ok=False,
                extra={
                    "error": str(e),
                    "stage": "request_exception",
                },
            )
        except Exception:
            pass
        # Поведение функции сохраняем — дальше пусть падает как обычно
        raise

    # Логируем ответ API (успех/ошибка по коду)
    try:
        log_api_call(
            provider="stability",
            endpoint="stable-image/generate/sd3",
            user_id=None,
            ok=(response.status_code == 200),
            extra={
                "status_code": response.status_code,
            },
        )
    except Exception:
        pass
    # ---- /HTTP-запрос + логирование ----

    if response.status_code != 200:
        raise RuntimeError(
            f"Stability SD3.5 error {response.status_code}: {response.text}"
        )

    img_bytes = response.content

    # --------- КЭШ (НОВОЕ) ---------
    if is_cache_enabled():
        try:
            set_bytes(cache_key, img_bytes)
        except Exception:
            pass
    # -------------------------------

    return img_bytes