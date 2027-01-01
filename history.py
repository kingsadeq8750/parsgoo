from datetime import datetime
from db import get_conn


def ensure_history_table():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS tts_history (
                    id SERIAL PRIMARY KEY,
                    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
                    audio_id TEXT NOT NULL,
                    text_preview TEXT NOT NULL,
                    text_length INTEGER NOT NULL,
                    voice TEXT NOT NULL,
                    speed REAL NOT NULL DEFAULT 1.0,
                    pitch INTEGER NOT NULL DEFAULT 0,
                    duration REAL NOT NULL DEFAULT 0,
                    created_at TIMESTAMP NOT NULL DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS idx_history_user_created
                    ON tts_history(user_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_history_audio_id
                    ON tts_history(audio_id);
            """)


def add_history(user_id: str, audio_id: str, text: str, voice: str,
                speed: float, pitch: int, duration: float):
    """ذخیره یک ردیف تاریخچه. اگر user_id نداشت (anon) ذخیره نمی‌شود."""
    if not user_id:
        return None
    preview = text[:200] if len(text) > 200 else text
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO tts_history
                    (user_id, audio_id, text_preview, text_length, voice, speed, pitch, duration)
                VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (user_id, audio_id, preview, len(text), voice, speed, pitch, duration))
            return int(cur.fetchone()[0])


def get_history(user_id: str, limit: int = 50, offset: int = 0):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, audio_id, text_preview, text_length,
                       voice, speed, pitch, duration, created_at
                FROM tts_history
                WHERE user_id = %s::uuid
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
            """, (user_id, limit, offset))
            rows = cur.fetchall()

            cur.execute("SELECT COUNT(*) FROM tts_history WHERE user_id = %s::uuid", (user_id,))
            total = cur.fetchone()[0]

    items = [
        {
            "id": int(r[0]),
            "audio_id": r[1],
            "audio_url": f"/api/audio/{r[1]}.mp3",
            "text_preview": r[2],
            "text_length": int(r[3]),
            "voice": r[4],
            "speed": float(r[5]),
            "pitch": int(r[6]),
            "duration": float(r[7]),
            "created_at": r[8].isoformat() if r[8] else None,
        }
        for r in rows
    ]
    return {"items": items, "total": int(total), "limit": limit, "offset": offset}


def delete_history_item(user_id: str, item_id: int) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                DELETE FROM tts_history WHERE id = %s AND user_id = %s::uuid
            """, (item_id, user_id))
            return cur.rowcount > 0


def clear_history(user_id: str) -> int:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tts_history WHERE user_id = %s::uuid", (user_id,))
            return cur.rowcount
