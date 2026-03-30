from perplexity import Perplexity
import os
import traceback

print("PERPLEXITY_API_KEY:", bool(os.getenv("PERPLEXITY_API_KEY")))

client = Perplexity()

try:
    completion = client.chat.completions.create(
        model="sonar",  # базовая модель из доки
        messages=[
            {"role": "system", "content": "Отвечай кратко на русском."},
            {"role": "user", "content": "Сделай краткий дайджест 3 новостей по теме технологии за последние 24 часа."},
        ],
        max_tokens=500,
        temperature=0.2,
    )

    print("OK, ответ от Perplexity:")
    print(completion.choices[0].message.content)

except Exception as e:
    print("ОШИБКА ПРИ ВЫЗОВЕ PERPLEXITY:")
    print(repr(e))
    # для SDK можно ещё попробовать вытащить статус и тело ответа
    try:
        import perplexity
        if isinstance(e, perplexity.APIStatusError):
            print("status_code:", e.status_code)
            print("response:", e.response)
    except Exception:
        pass

    traceback.print_exc()
