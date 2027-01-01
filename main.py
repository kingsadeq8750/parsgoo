import os
import re
import logging
from datetime import date
from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI, HTTPException, Request, Depends, Header
from password_reset import (
    create_reset_token,
    consume_reset_token,
    send_reset_email,
)
import re as _re_pwreset
_EMAIL_RE_PWRESET = _re_pwreset.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
from fastapi.responses import FileResponse, JSONResponse, Response, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from normalize import normalize_persian
from tts_engine import synthesize, AUDIO_DIR, TTSServiceError, AudioFileError
from billing import (
    ensure_billing_tables, get_user_payments, create_pending_payment,
    get_effective_quota, get_user_quota, list_plans, get_user_subscription,
    get_usage_history,
)
from admin import router as admin_router
from errors import ERRORS
from db import init_db
from pronunciations import ensure_pronunciations_table, list_pronunciations, list_public_pronunciations, add_pronunciation, delete_pronunciation, apply_pronunciations
from history import ensure_history_table, add_history, get_history, delete_history_item, clear_history
from api_keys import ensure_api_keys_table, create_api_key, list_api_keys, revoke_api_key, verify_api_key
from auth import ensure_auth_schema, change_password, logout_all_sessions
from auth import (
    create_user, get_user_by_email, get_user_by_id,
    verify_password, create_token, decode_token,
    get_today_usage, add_usage,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("parsgoo")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_INDEX = os.path.join(BASE_DIR, "static", "index.html")

MAX_CHARS = int(os.getenv("MAX_CHARS", "3000"))
RATE_LIMIT = os.getenv("RATE_LIMIT", "20/minute")
DAILY_QUOTA_AUTH = int(os.getenv("DAILY_QUOTA_AUTH", "5000"))
DAILY_QUOTA_ANON = int(os.getenv("DAILY_QUOTA_ANON", "200"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")

limiter = Limiter(key_func=get_remote_address, default_limits=[RATE_LIMIT])

RESET_PASSWORD_HTML = """<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>تعیین رمز جدید — پارس‌گو</title>
<style>
  body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
       background:linear-gradient(135deg,#1e1b4b,#0f172a);color:#e5e7eb;
       font-family:Vazirmatn,Tahoma,sans-serif;padding:20px}
  .card{background:rgba(30,27,75,.85);border:1px solid rgba(167,139,250,.35);
        border-radius:18px;padding:32px;max-width:420px;width:100%;
        box-shadow:0 20px 60px rgba(0,0,0,.5)}
  h1{margin:0 0 18px;font-size:22px;color:#c4b5fd;text-align:center}
  input{width:100%;box-sizing:border-box;padding:12px 14px;margin:8px 0;
        background:#0f172a;border:1px solid #4c1d95;border-radius:10px;
        color:#e5e7eb;font-family:inherit;font-size:15px}
  input:focus{outline:none;border-color:#a78bfa}
  button{width:100%;padding:12px;margin-top:14px;border:none;border-radius:10px;
         background:linear-gradient(135deg,#7c3aed,#3b82f6);color:#fff;
         font-family:inherit;font-size:15px;font-weight:600;cursor:pointer}
  button:disabled{opacity:.6;cursor:not-allowed}
  .msg{margin-top:14px;padding:10px 12px;border-radius:8px;font-size:14px;display:none}
  .msg.ok{background:rgba(16,185,129,.15);color:#6ee7b7;border:1px solid rgba(16,185,129,.4);display:block}
  .msg.err{background:rgba(239,68,68,.15);color:#fca5a5;border:1px solid rgba(239,68,68,.4);display:block}
  .hint{font-size:12px;color:#9ca3af;margin-top:10px;text-align:center}
  a{color:#a78bfa}
</style>
</head>
<body>
<div class="card">
  <h1>تعیین رمز جدید</h1>
  <form id="f">
    <input type="password" id="p1" placeholder="رمز جدید (حداقل ۸ کاراکتر)" minlength="8" required>
    <input type="password" id="p2" placeholder="تکرار رمز جدید" minlength="8" required>
    <button type="submit" id="btn">تغییر رمز</button>
  </form>
  <div class="msg" id="msg"></div>
  <div class="hint">بعد از تغییر رمز، همه دستگاه‌ها از حساب خارج می‌شن.</div>
</div>
<script>
const TOKEN = new URLSearchParams(location.search).get('token') || '';
const f = document.getElementById('f');
const msg = document.getElementById('msg');
const btn = document.getElementById('btn');
if (!TOKEN) { msg.className='msg err'; msg.textContent='توکن بازیابی یافت نشد.'; btn.disabled=true; }
f.addEventListener('submit', async (e) => {
  e.preventDefault();
  const p1 = document.getElementById('p1').value;
  const p2 = document.getElementById('p2').value;
  if (p1 !== p2) { msg.className='msg err'; msg.textContent='رمزها یکسان نیستند.'; return; }
  if (p1.length < 8) { msg.className='msg err'; msg.textContent='رمز باید حداقل ۸ کاراکتر باشد.'; return; }
  btn.disabled = true; msg.className='msg'; msg.textContent='';
  try {
    const r = await fetch('/api/auth/reset-password', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({token: TOKEN, new_password: p1})
    });
    const d = await r.json().catch(()=>({}));
    if (r.ok && d.ok) {
      msg.className='msg ok';
      msg.innerHTML = 'رمز با موفقیت تغییر کرد. <a href="/">ورود به پارس‌گو</a>';
      f.style.display='none';
    } else {
      msg.className='msg err';
      msg.textContent = d.detail || 'خطا در تغییر رمز';
      btn.disabled = false;
    }
  } catch (err) {
    msg.className='msg err'; msg.textContent='خطای شبکه';
    btn.disabled = false;
  }
});
</script>
</body>
</html>"""


app = FastAPI(title="ParsGoo API")
app.include_router(admin_router)
app.mount("/static", StaticFiles(directory="static"), name="static")
app.state.limiter = limiter

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Duration", "X-Audio-Id"],
)

_anon_usage = {}


def get_anon_quota(ip: str) -> int:
    today = date.today().isoformat()
    entry = _anon_usage.get(ip)
    if entry and entry.get("date") == today:
        return entry.get("chars", 0)
    return 0


def add_anon_usage(ip: str, chars: int):
    today = date.today().isoformat()
    entry = _anon_usage.get(ip)
    if entry and entry.get("date") == today:
        entry["chars"] = entry.get("chars", 0) + chars
    else:
        _anon_usage[ip] = {"date": today, "chars": chars}


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def error_http(code: str) -> HTTPException:
    info = ERRORS.get(code, ERRORS["E9001"])
    return HTTPException(status_code=info["status"], detail=code)


def get_current_user(
    authorization: str = Header(None),
    x_api_key: str = Header(None),
):
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
        user_id = decode_token(token)
        if user_id:
            user = get_user_by_id(user_id)
            if user:
                return user
    if x_api_key:
        user_id = verify_api_key(x_api_key)
        if user_id:
            user = get_user_by_id(user_id)
            if user:
                return user
    return None


@app.on_event("startup")
def startup():
    ensure_billing_tables()
    ensure_auth_schema()
    ensure_api_keys_table()
    ensure_history_table()
    ensure_pronunciations_table()
    try:
        init_db()
        logger.info("Database initialized")
    except Exception:
        logger.exception("DB init failed")


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"detail": "E4001"})


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    code = "E1001"
    for err in exc.errors():
        loc = err.get("loc", [])
        err_type = err.get("type", "")
        if "voice" in loc:
            code = "E1003"
            break
        if "speed" in loc:
            code = "E1004"
            break
        if "pitch" in loc:
            code = "E1005"
            break
        if "text" in loc:
            code = "E1002" if err_type == "string_too_long" else "E1001"
            break
    return JSONResponse(status_code=400, content={"detail": code})


@app.exception_handler(Exception)
async def generic_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception")
    return JSONResponse(status_code=500, content={"detail": "E9001"})


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthRequest(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=72)


@app.post("/api/auth/signup")
def auth_signup(request: Request, body: AuthRequest):
    email = body.email.lower().strip()
    if not EMAIL_RE.match(email):
        raise error_http("E5004")
    if len(body.password) < 6:
        raise error_http("E5005")
    if get_user_by_email(email):
        raise error_http("E5003")
    try:
        user_id = create_user(email, body.password)
    except Exception:
        logger.exception("Signup failed")
        raise error_http("E9001")
    token = create_token(user_id)
    return {"token": token, "email": email, "user_id": user_id}


@app.post("/api/auth/login")
def auth_login(request: Request, body: AuthRequest):
    email = body.email.lower().strip()
    user = get_user_by_email(email)
    if not user or not verify_password(body.password, user["password_hash"]):
        raise error_http("E5002")
    token = create_token(user["id"])
    return {"token": token, "email": user["email"], "user_id": user["id"]}


@app.get("/api/auth/me")
def auth_me(user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    used = get_today_usage(user["id"])
    return {
        "user_id": user["id"],
        "email": user["email"],
        "quota": get_effective_quota(user["id"]),
        "used_today": used,
        "remaining": max(0, get_effective_quota(user["id"]) - used),
        "plan_name": get_user_quota(user["id"])[1],
    }


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_CHARS)
    voice: str = Field(default="male", pattern="^(male|female)$")
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    pitch: int = Field(default=0, ge=-50, le=50)


@app.post("/api/tts")
@limiter.limit(RATE_LIMIT)
def tts(request: Request, body: TTSRequest, user=Depends(get_current_user)):
    text = normalize_persian(body.text)
    if user:
        try:
            text = apply_pronunciations(text, user["id"])
        except Exception:
            logger.exception("apply_pronunciations failed")
    if not text:
        raise error_http("E1001")
    chars = len(text)
    ip = get_client_ip(request)

    if user:
        used = get_today_usage(user["id"])
        if used + chars > get_effective_quota(user["id"]):
            raise error_http("E5006")
    else:
        used = get_anon_quota(ip)
        if used + chars > DAILY_QUOTA_ANON:
            raise error_http("E5006")

    try:
        audio_id, duration = synthesize(text, voice=body.voice, speed=body.speed, pitch=body.pitch)
    except TTSServiceError:
        logger.exception("Edge TTS service error")
        raise error_http("E2001")
    except AudioFileError:
        logger.exception("Audio file generation error")
        raise error_http("E2002")
    except Exception:
        logger.exception("Unknown TTS error")
        raise error_http("E9001")

    audio_path = os.path.join(AUDIO_DIR, f"{audio_id}.mp3")
    if not os.path.exists(audio_path):
        logger.error(f"Audio file missing: {audio_path}")
        raise error_http("E2002")

    try:
        with open(audio_path, "rb") as f:
            audio_bytes = f.read()
    except Exception:
        logger.exception("Error reading audio file")
        raise error_http("E2003")

    if user:
        add_usage(user["id"], chars)
    else:
        add_anon_usage(ip, chars)

    logger.info(f"TTS done id={audio_id} duration={duration:.2f} size={len(audio_bytes)} user={user['email'] if user else 'anon'}")

    return Response(
        content=audio_bytes,
        media_type="audio/mpeg",
        headers={
            "X-Duration": str(round(duration, 2)),
            "X-Audio-Id": audio_id,
        },
    )


@app.get("/api/audio/{audio_id}.mp3")
def get_audio(audio_id: str):
    if "/" in audio_id or ".." in audio_id:
        raise error_http("E3002")
    path = os.path.join(AUDIO_DIR, f"{audio_id}.mp3")
    if not os.path.exists(path):
        raise error_http("E3001")
    return FileResponse(path, media_type="audio/mpeg")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/")
def home():
    return FileResponse(STATIC_INDEX, media_type="text/html")


@app.get("/errors", response_class=HTMLResponse)
def errors_page():
    rows = []
    for code, info in ERRORS.items():
        rows.append(
            f"<div style='margin:10px 0;padding:12px;border:1px solid #334155;border-radius:10px'>"
            f"<b>{code}</b> — {info['title']}<br><span style='color:#94a3b8'>{info['desc']}</span>"
            f"</div>"
        )
    html = (
        "<!doctype html><html lang='fa' dir='rtl'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>راهنمای خطاها</title></head>"
        "<body style='font-family:Tahoma;background:#0a0f1e;color:#f8fafc;padding:20px;max-width:600px;margin:auto'>"
        "<h1>راهنمای خطاها</h1>"
        + "".join(rows)
        + "<p><a href='/' style='color:#818cf8'>بازگشت به برنامه</a></p>"
        "</body></html>"
    )
    return HTMLResponse(html)



@app.get("/api/plans")
def api_plans():
    return {"plans": list_plans()}


@app.get("/api/subscription")
def api_subscription(user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    sub = get_user_subscription(user["id"])
    chars, plan_name = get_user_quota(user["id"])
    return {"subscription": sub, "plan_name": plan_name, "daily_chars": chars}



@app.get("/api/my/payments")
def api_my_payments(user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    return {"payments": get_user_payments(user["id"])}


class PaymentRequestIn(BaseModel):
    plan_id: int


@app.post("/api/payments/request")
def api_payment_request(body: PaymentRequestIn, user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    try:
        result = create_pending_payment(user["id"], body.plan_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        logger.exception("payment request failed")
        raise error_http("E9001")
    return result



@app.get("/api/payment-info")
def api_payment_info():
    return {
        "card_number": os.getenv("PAYMENT_CARD_NUMBER", ""),
        "card_holder": os.getenv("PAYMENT_CARD_HOLDER", ""),
        "support_email": os.getenv("PAYMENT_SUPPORT_EMAIL", ""),
        "support_telegram": os.getenv("PAYMENT_SUPPORT_TELEGRAM", ""),
    }



@app.get("/pricing", response_class=HTMLResponse)
def pricing_page():
    return FileResponse(os.path.join(BASE_DIR, "static", "pages", "pricing.html"), media_type="text/html")


@app.get("/terms", response_class=HTMLResponse)
def terms_page():
    return FileResponse(os.path.join(BASE_DIR, "static", "pages", "terms.html"), media_type="text/html")


@app.get("/privacy", response_class=HTMLResponse)
def privacy_page():
    return FileResponse(os.path.join(BASE_DIR, "static", "pages", "privacy.html"), media_type="text/html")



@app.get("/api/account")
def api_account(user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    sub = get_user_subscription(user["id"])
    chars, plan_name = get_user_quota(user["id"])
    used = get_today_usage(user["id"])
    return {
        "email": user["email"],
        "plan_name": plan_name,
        "plan_title": sub["title"] if sub else "رایگان",
        "daily_chars": chars,
        "used_today": used,
        "remaining": 0 if chars == 0 else max(0, chars - used),
        "subscription": sub,
        "usage_history": get_usage_history(user["id"], 7),
    }



@app.get("/account", response_class=HTMLResponse)
def account_page():
    return FileResponse(os.path.join(BASE_DIR, "static", "pages", "account.html"), media_type="text/html")


class ChangePasswordIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


@app.post("/api/auth/change-password")
def api_change_password(body: ChangePasswordIn, user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    ok = change_password(user["id"], body.old_password, body.new_password)
    if not ok:
        raise HTTPException(status_code=400, detail="رمز فعلی نادرست است")
    return {"ok": True, "message": "رمز تغییر کرد. لطفاً دوباره وارد شوید."}


@app.post("/api/auth/logout-all")
def api_logout_all(user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    logout_all_sessions(user["id"])
    return {"ok": True}


class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)


@app.post("/api/keys")
def api_create_key(body: ApiKeyIn, user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    try:
        result = create_api_key(user["id"], body.name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return result


@app.get("/api/keys")
def api_list_keys(user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    return {"keys": list_api_keys(user["id"])}


@app.delete("/api/keys/{key_id}")
def api_revoke_key(key_id: int, user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    if not revoke_api_key(user["id"], key_id):
        raise HTTPException(404, "کلید پیدا نشد")
    return {"ok": True}


@app.get("/api/history")
def api_get_history(limit: int = 50, offset: int = 0, user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    if limit > 200:
        limit = 200
    if limit < 1:
        limit = 50
    return get_history(user["id"], limit=limit, offset=offset)


@app.delete("/api/history/{item_id}")
def api_delete_history(item_id: int, user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    if not delete_history_item(user["id"], item_id):
        raise HTTPException(404, "آیتم پیدا نشد")
    return {"ok": True}


@app.delete("/api/history")
def api_clear_history(user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    n = clear_history(user["id"])
    return {"ok": True, "deleted": n}


@app.get("/history", response_class=HTMLResponse)
def history_page():
    return FileResponse(os.path.join(BASE_DIR, "static", "pages", "history.html"), media_type="text/html")


# ==================================================================
# Password Reset Endpoints
# ==================================================================
from fastapi.responses import HTMLResponse as _HTMLResponse_PWRESET

@app.post("/api/auth/forgot-password")
def forgot_password_endpoint(body: dict):
    email = (body.get("email") or "").strip().lower()
    if not _EMAIL_RE_PWRESET.match(email):
        raise HTTPException(400, "ایمیل نامعتبر است")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE email = %s", (email,))
        row = cur.fetchone()
    if row:
        try:
            token = create_reset_token(row[0])
            send_reset_email(email, token)
        except Exception as e:
            print(f"[forgot-password] err: {e}")
    return {"ok": True, "message": "اگر این ایمیل ثبت شده باشد، لینک بازیابی ارسال شد."}

@app.post("/api/auth/reset-password")
def reset_password_endpoint(body: dict):
    token = (body.get("token") or "").strip()
    new_password = body.get("new_password") or ""
    if not token:
        raise HTTPException(400, "توکن نامعتبر است")
    if len(new_password) < 8:
        raise HTTPException(400, "رمز جدید باید حداقل ۸ کاراکتر باشد")
    uid = consume_reset_token(token)
    if not uid:
        raise HTTPException(400, "لینک نامعتبر یا منقضی شده است")
    pw_hash = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE users SET password_hash = %s, "
            "token_version = COALESCE(token_version, 0) + 1 WHERE id = %s",
            (pw_hash, uid),
        )
        conn.commit()
    return {"ok": True, "message": "رمز با موفقیت تغییر کرد"}

@app.get("/reset-password", response_class=_HTMLResponse_PWRESET)
def reset_password_page(token: str = ""):
    safe_token = "".join(ch for ch in token if ch.isalnum() or ch in "-_")
    return _HTMLResponse_PWRESET(RESET_PASSWORD_HTML.replace("{{TOKEN}}", safe_token))


@app.get("/api/pronunciations/public")
def api_pronunciations_public():
    return {"items": list_public_pronunciations()}


@app.get("/api/pronunciations")
def api_pronunciations_list(user=Depends(get_current_user)):
    if not user:
        return {"items": list_public_pronunciations()}
    return {"items": list_pronunciations(user["id"])}


class PronIn(BaseModel):
    word: str = Field(min_length=1, max_length=100)
    replacement: str = Field(min_length=1, max_length=200)


@app.post("/api/pronunciations")
def api_pronunciations_add(body: PronIn, user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    try:
        return add_pronunciation(user["id"], body.word, body.replacement, is_public=False)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/pronunciations/{pron_id}")
def api_pronunciations_delete(pron_id: int, user=Depends(get_current_user)):
    if not user:
        raise error_http("E5001")
    if not delete_pronunciation(user["id"], pron_id):
        raise HTTPException(404, "تلفظ پیدا نشد یا عمومی است")
    return {"ok": True}
