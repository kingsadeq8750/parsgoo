import re
from db import get_conn


def ensure_pronunciations_table():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS pronunciations (
                    id SERIAL PRIMARY KEY,
                    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
                    word TEXT NOT NULL,
                    replacement TEXT NOT NULL,
                    is_public BOOLEAN NOT NULL DEFAULT FALSE,
                    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
                    UNIQUE(user_id, word)
                );
                CREATE INDEX IF NOT EXISTS idx_pron_user ON pronunciations(user_id);
                CREATE INDEX IF NOT EXISTS idx_pron_public ON pronunciations(is_public) WHERE is_public = TRUE;
            """)

            # چند تلفظ عمومی پیش‌فرض
            cur.execute("SELECT COUNT(*) FROM pronunciations WHERE is_public = TRUE")
            if cur.fetchone()[0] == 0:
                defaults = [
                    ('API', 'ای پی آی'),
                    ('URL', 'یو آر ال'),
                    ('HTTP', 'اچ تی تی پی'),
                    ('HTTPS', 'اچ تی تی پی اس'),
                    ('SQL', 'اس کیو ال'),
                    ('WiFi', 'وای فای'),
                    ('CEO', 'سی ای او'),
                    ('CTO', 'سی تی او'),
                    ('iOS', 'آی او اس'),
                    ('Android', 'اندروید'),
                    ('HTML', 'اچ تی ام ال'),
                    ('CSS', 'سی اس اس'),
                    ('JSON', 'جیسون'),
                    ('PDF', 'پی دی اف'),
                    ('VPN', 'وی پی ان'),
                ]
                for word, repl in defaults:
                    cur.execute(
                        "INSERT INTO pronunciations (word, replacement, is_public) VALUES (%s, %s, TRUE)",
                        (word, repl),
                    )


def list_pronunciations(user_id: str):
    """لیست عمومی + شخصی کاربر"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, word, replacement, is_public, user_id, created_at
                FROM pronunciations
                WHERE is_public = TRUE OR user_id = %s::uuid
                ORDER BY is_public DESC, word ASC
            """, (user_id,))
            return [
                {
                    "id": int(r[0]),
                    "word": r[1],
                    "replacement": r[2],
                    "is_public": bool(r[3]),
                    "is_mine": (str(r[4]) == user_id) if r[4] else False,
                    "created_at": r[5].isoformat() if r[5] else None,
                }
                for r in cur.fetchall()
            ]


def list_public_pronunciations():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, word, replacement FROM pronunciations
                WHERE is_public = TRUE ORDER BY word ASC
            """)
            return [{"id": int(r[0]), "word": r[1], "replacement": r[2]} for r in cur.fetchall()]


def add_pronunciation(user_id: str, word: str, replacement: str, is_public: bool = False) -> dict:
    word_clean = (word or "").strip()
    repl_clean = (replacement or "").strip()
    if not word_clean or not repl_clean:
        raise ValueError("واژه و تلفظ را وارد کنید")
    if len(word_clean) > 100 or len(repl_clean) > 200:
        raise ValueError("طولانی است")

    with get_conn() as conn:
        with conn.cursor() as cur:
            if is_public:
                # کاربر عادی نمی‌تونه عمومی اضافه کنه، فقط ادمین
                raise ValueError("فقط ادمین می‌تواند تلفظ عمومی اضافه کند")
            cur.execute("""
                INSERT INTO pronunciations (user_id, word, replacement, is_public)
                VALUES (%s::uuid, %s, %s, FALSE)
                ON CONFLICT (user_id, word)
                DO UPDATE SET replacement = EXCLUDED.replacement, created_at = NOW()
                RETURNING id
            """, (user_id, word_clean, repl_clean))
            rid = cur.fetchone()[0]
            return {"id": int(rid), "word": word_clean, "replacement": repl_clean, "is_public": False}


def delete_pronunciation(user_id: str, pron_id: int) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                DELETE FROM pronunciations
                WHERE id = %s AND user_id = %s::uuid AND is_public = FALSE
            """, (pron_id, user_id))
            return cur.rowcount > 0


def apply_pronunciations(text: str, user_id: str = None) -> str:
    """اعمال تلفظ‌های عمومی + شخصی کاربر روی متن"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            if user_id:
                cur.execute("""
                    SELECT word, replacement FROM pronunciations
                    WHERE is_public = TRUE OR user_id = %s::uuid
                """, (user_id,))
            else:
                cur.execute("SELECT word, replacement FROM pronunciations WHERE is_public = TRUE")
            rules = cur.fetchall()

    if not rules:
        return text

    # طولانی‌ترین واژه اول (برای جلوگیری از replace ناقص)
    rules.sort(key=lambda r: len(r[0]), reverse=True)

    for word, repl in rules:
        escaped = re.escape(word)
        has_latin = bool(re.search(r'[a-zA-Z]', word))
        has_persian = bool(re.search(r'[\u0600-\u06FF]', word))

        if has_latin and not has_persian:
            pattern = r'\b' + escaped + r'\b'
            text = re.sub(pattern, repl, text, flags=re.IGNORECASE)
        else:
            text = text.replace(word, repl)

    return text
