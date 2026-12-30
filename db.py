import os
import time
import psycopg2
from contextlib import contextmanager

DATABASE_URL = os.getenv("DATABASE_URL")

@contextmanager
def get_conn():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL تنظیم نشده")
    conn = psycopg2.connect(DATABASE_URL)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db(retries: int = 15, delay: float = 2.0):
    last_err = None
    for _ in range(retries):
        try:
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        CREATE TABLE IF NOT EXISTS users (
                            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                            email TEXT UNIQUE NOT NULL,
                            password_hash TEXT NOT NULL,
                            created_at TIMESTAMPTZ DEFAULT NOW(),
                            is_active BOOLEAN DEFAULT TRUE
                        )
                    """)
                    cur.execute("""
                        CREATE TABLE IF NOT EXISTS usage (
                            id BIGSERIAL PRIMARY KEY,
                            user_id UUID REFERENCES users(id) ON DELETE CASCADE,
                            date DATE NOT NULL,
                            chars_used INT DEFAULT 0,
                            UNIQUE(user_id, date)
                        )
                    """)
                    cur.execute("""
                        CREATE INDEX IF NOT EXISTS idx_usage_user_date ON usage(user_id, date)
                    """)
            return
        except Exception as e:
            last_err = e
            time.sleep(delay)
    if last_err:
        raise last_err
