import os
import re
import logging
from datetime import date
from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI, HTTPException, Request, Depends, Header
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
