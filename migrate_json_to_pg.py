import os
from dotenv import load_dotenv

# грузим env так же, как main.py
env_file = os.getenv("ENV_FILE")
if env_file:
    load_dotenv(env_file)
else:
    load_dotenv(".env.dev")

from dotenv import load_dotenv
load_dotenv(".env.dev")

import json
from storage import load_storage, ensure_billing_defaults
from db import init_db, get_conn

def main():
    init_db()
    data = load_storage()
    if not data:
        print("users.json пуст, мигрировать нечего")
        return

    with get_conn() as conn, conn.cursor() as cur:
        for tg_id_str, user in data.items():
            tg_id = int(tg_id_str)
            user = ensure_billing_defaults(user)
            cur.execute("""
                INSERT INTO users (tg_id, data)
                VALUES (%s, %s)
                ON CONFLICT (tg_id)
                DO UPDATE SET data = EXCLUDED.data, updated_at = NOW()
            """, (tg_id, json.dumps(user)))
        conn.commit()

    print(f"Мигрировано пользователей: {len(data)}")

if __name__ == "__main__":
    main()