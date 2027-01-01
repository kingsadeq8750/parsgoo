import os, hashlib, secrets, smtplib
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from db import get_conn

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USER)
APP_URL   = os.getenv("APP_URL", "https://193.5.44.197.sslip.io")

TOKEN_TTL_MINUTES = 60

def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

def create_reset_token(user_id: int) -> str:
    raw = secrets.token_urlsafe(32)
    h = _hash(raw)
    expires = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_TTL_MINUTES)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO password_resets (user_id, token_hash, expires_at) VALUES (%s,%s,%s)",
            (user_id, h, expires),
        )
        conn.commit()
    return raw

def consume_reset_token(raw: str) -> int | None:
    """Returns user_id if valid, else None. Marks used."""
    h = _hash(raw)
    now = datetime.now(timezone.utc)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT id, user_id, expires_at, used_at FROM password_resets
               WHERE token_hash = %s ORDER BY id DESC LIMIT 1""",
            (h,),
        )
        row = cur.fetchone()
        if not row:
            return None
        rid, uid, exp, used = row
        if used is not None or exp < now:
            return None
        cur.execute("UPDATE password_resets SET used_at = %s WHERE id = %s", (now, rid))
        cur.execute(
            "UPDATE password_resets SET used_at = NOW() WHERE user_id = %s AND used_at IS NULL",
            (uid,),
        )
        conn.commit()
        return uid

def send_reset_email(to_email: str, token: str) -> bool:
    if not SMTP_USER or not SMTP_PASS:
        print("[password_reset] SMTP not configured")
        return False
    link = f"{APP_URL}/reset-password?token={token}"
    html = f"""
    <div dir="rtl" style="font-family:Tahoma,sans-serif;max-width:520px;margin:auto">
      <h2>بازیابی رمز عبور پارس‌گو</h2>
      <p>برای تعیین رمز جدید روی دکمه زیر بزنید. این لینک تا ۱ ساعت معتبر است.</p>
      <p style="text-align:center;margin:24px 0">
        <a href="{link}" style="background:#7c3aed;color:#fff;padding:12px 24px;
           border-radius:8px;text-decoration:none">تعیین رمز جدید</a>
      </p>
      <p style="color:#666;font-size:13px">اگر این درخواست از طرف شما نبوده، این ایمیل را نادیده بگیرید.</p>
      <p style="color:#999;font-size:12px;word-break:break-all">{link}</p>
    </div>"""
    msg = MIMEMultipart("alternative")
    msg["Subject"] = "بازیابی رمز عبور — پارس‌گو"
    msg["From"] = SMTP_FROM
    msg["To"] = to_email
    msg.attach(MIMEText(html, "html", "utf-8"))
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as s:
            s.starttls()
            s.login(SMTP_USER, SMTP_PASS)
            s.send_message(msg)
        return True
    except Exception as e:
        print(f"[password_reset] send failed: {e}")
        return False
