import os
from datetime import datetime, timedelta, timezone
import bcrypt
from jose import JWTError, jwt
from db import get_conn

SECRET_KEY = os.getenv("JWT_SECRET", "change-me-in-production-please")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 30

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False

def create_token(user_id: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    payload = {"sub": str(user_id), "exp": expire}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def decode_token(token: str):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload.get("sub")
    except JWTError:
        return None

def create_user(email: str, password: str) -> str:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING id",
                (email.lower().strip(), hash_password(password)),
            )
            return str(cur.fetchone()[0])

def get_user_by_email(email: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, email, password_hash FROM users WHERE email = %s",
                (email.lower().strip(),),
            )
            row = cur.fetchone()
            if row:
                return {"id": str(row[0]), "email": row[1], "password_hash": row[2]}
            return None

def get_user_by_id(user_id: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, email FROM users WHERE id = %s", (user_id,))
            row = cur.fetchone()
            if row:
                return {"id": str(row[0]), "email": row[1]}
            return None

def get_today_usage(user_id: str) -> int:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT chars_used FROM usage WHERE user_id = %s AND date = CURRENT_DATE",
                (user_id,),
            )
            row = cur.fetchone()
            return row[0] if row else 0

def add_usage(user_id: str, chars: int):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO usage (user_id, date, chars_used)
                VALUES (%s, CURRENT_DATE, %s)
                ON CONFLICT (user_id, date)
                DO UPDATE SET chars_used = usage.chars_used + EXCLUDED.chars_used
            """, (user_id, chars))


def ensure_auth_schema():
    """اگر ستون token_version نبود، اضافه کن"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 0"
            )


def _get_token_version(user_id: str) -> int:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT token_version FROM users WHERE id = %s", (user_id,))
            row = cur.fetchone()
            return int(row[0]) if row else 0


def create_token(user_id: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    payload = {"sub": str(user_id), "exp": expire, "ver": _get_token_version(user_id)}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None
    sub = payload.get("sub")
    ver = payload.get("ver")
    if sub is None or ver is None:
        return None
    if _get_token_version(sub) != int(ver):
        return None
    return sub


def change_password(user_id: str, old_password: str, new_password: str) -> bool:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id = %s", (user_id,))
            row = cur.fetchone()
            if not row:
                return False
            if not verify_password(old_password, row[0]):
                return False
            cur.execute(
                "UPDATE users SET password_hash = %s, token_version = token_version + 1 WHERE id = %s",
                (hash_password(new_password), user_id),
            )
            return True


def logout_all_sessions(user_id: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET token_version = token_version + 1 WHERE id = %s",
                (user_id,),
            )
