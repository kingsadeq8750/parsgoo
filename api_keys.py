import secrets
import hashlib
from datetime import datetime
from db import get_conn


def ensure_api_keys_table():
    with get_conn() as conn:
        with conn.cursor() as cur:
            # حذف جدول قدیمی (اگر به دلیل خطا ناقص ساخته شده)
            cur.execute("DROP TABLE IF EXISTS api_keys CASCADE")
            cur.execute("""
                CREATE TABLE api_keys (
                    id SERIAL PRIMARY KEY,
                    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    key_prefix TEXT NOT NULL,
                    key_hash TEXT NOT NULL UNIQUE,
                    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
                    last_used_at TIMESTAMP,
                    is_active BOOLEAN NOT NULL DEFAULT TRUE
                );
                CREATE INDEX IF NOT EXISTS idx_api_keys_user ON api_keys(user_id);
                CREATE INDEX IF NOT EXISTS idx_api_keys_hash ON api_keys(key_hash);
            """)


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def create_api_key(user_id: str, name: str):
    clean_name = (name or "").strip()[:100]
    if not clean_name:
        raise ValueError("نام کلید را وارد کنید")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM api_keys WHERE user_id = %s::uuid AND is_active = TRUE",
                (user_id,)
            )
            count = cur.fetchone()[0]
            if count >= 10:
                raise ValueError("حداکثر ۱۰ کلید فعال مجاز است")

            raw_key = "pg_" + secrets.token_hex(24)
            prefix = raw_key[:11]
            key_hash = _hash_key(raw_key)

            cur.execute("""
                INSERT INTO api_keys (user_id, name, key_prefix, key_hash)
                VALUES (%s::uuid, %s, %s, %s) RETURNING id
            """, (user_id, clean_name, prefix, key_hash))
            key_id = cur.fetchone()[0]

            return {
                "id": int(key_id),
                "name": clean_name,
                "prefix": prefix,
                "full_key": raw_key,
                "created_at": datetime.utcnow().isoformat(),
            }


def list_api_keys(user_id: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, name, key_prefix, created_at, last_used_at
                FROM api_keys
                WHERE user_id = %s::uuid AND is_active = TRUE
                ORDER BY id DESC
            """, (user_id,))
            return [
                {
                    "id": int(r[0]),
                    "name": r[1],
                    "prefix": r[2],
                    "created_at": r[3].isoformat() if r[3] else None,
                    "last_used_at": r[4].isoformat() if r[4] else None,
                }
                for r in cur.fetchall()
            ]


def revoke_api_key(user_id: str, key_id: int) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE api_keys SET is_active = FALSE
                WHERE id = %s AND user_id = %s::uuid AND is_active = TRUE
            """, (key_id, user_id))
            return cur.rowcount > 0


def verify_api_key(raw_key: str):
    if not raw_key or not raw_key.startswith("pg_"):
        return None
    key_hash = _hash_key(raw_key)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT user_id, is_active FROM api_keys WHERE key_hash = %s
            """, (key_hash,))
            row = cur.fetchone()
            if not row or not row[1]:
                return None
            cur.execute(
                "UPDATE api_keys SET last_used_at = NOW() WHERE key_hash = %s",
                (key_hash,),
            )
            return str(row[0])
