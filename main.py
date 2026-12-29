import os
import logging
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from normalize import normalize_persian
from tts_engine import synthesize, AUDIO_DIR, TTSServiceError, AudioFileError
from errors import ERRORS

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("parsgoo")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_INDEX = os.path.join(BASE_DIR, "static", "index.html")

MAX_CHARS = int(os.getenv("MAX_CHARS", "3000"))
RATE_LIMIT = os.getenv("RATE_LIMIT", "20/minute")
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")

limiter = Limiter(key_func=get_remote_address, default_limits=[RATE_LIMIT])

app = FastAPI(title="ParsGoo API")
app.state.limiter = limiter

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Duration", "X-Audio-Id"],
)


def error_http(code: str) -> HTTPException:
    info = ERRORS.get(code, ERRORS["E9001"])
    return HTTPException(status_code=info["status"], detail=code)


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
            if err_type == "string_too_long":
                code = "E1002"
            else:
                code = "E1001"
            break
    return JSONResponse(status_code=400, content={"detail": code})


@app.exception_handler(Exception)
async def generic_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception")
    return JSONResponse(status_code=500, content={"detail": "E9001"})


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_CHARS)
    voice: str = Field(default="male", pattern="^(male|female)$")
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    pitch: int = Field(default=0, ge=-50, le=50)


@app.post("/api/tts")
@limiter.limit(RATE_LIMIT)
def tts(request: Request, body: TTSRequest):
    logger.info(f"TTS request voice={body.voice} speed={body.speed} pitch={body.pitch} len={len(body.text)}")

    text = normalize_persian(body.text)
    if not text:
        raise error_http("E1001")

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

    logger.info(f"TTS done id={audio_id} duration={duration:.2f} size={len(audio_bytes)}")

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


@app.get("/", response_class=HTMLResponse)
def home():
    return FileResponse(STATIC_INDEX, media_type="text/html")


@app.get("/errors", response_class=HTMLResponse)
def errors_page():
    groups = {
        "E1": ("خطاهای ورودی", "مشکل در داده‌های ورودی شما"),
        "E2": ("خطاهای پردازش", "مشکل در تولید صدا"),
        "E3": ("خطاهای فایل", "مشکل در دسترسی به فایل صوتی"),
        "E4": ("محدودیت‌ها", "محدودیت‌های استفاده"),
        "E9": ("خطاهای ناشناخته", "خطاهای غیرمنتظره"),
    }

    grouped = {}
    for code, info in sorted(ERRORS.items()):
        prefix = code[:2]
        grouped.setdefault(prefix, []).append((code, info))

    sections_html = ""
    for prefix, (group_title, group_desc) in groups.items():
        if prefix not in grouped:
            continue
        cards_html = ""
        for code, info in grouped[prefix]:
            cards_html += f"""
            <div class="error-card">
              <div class="error-code">{code}</div>
              <div class="error-title">{info['title']}</div>
              <div class="error-desc">{info['desc']}</div>
            </div>
            """
        sections_html += f"""
        <section class="group">
          <h2>{group_title}</h2>
          <p class="group-desc">{group_desc}</p>
          <div class="error-grid">{cards_html}</div>
        </section>
        """

    return f"""
<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>راهنمای خطاها | پارس‌گو</title>
<link href="https://fonts.googleapis.com/css2?family=Vazirmatn:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  :root {{
    --primary:#818cf8; --primary-dark:#6366f1; --purple:#a78bfa;
    --bg:#0a0f1e; --surface:#131a2e; --surface2:#1a2338;
    --border:rgba(148,163,184,0.12); --text:#f8fafc; --muted:#94a3b8;
    --error:#f87171;
  }}
  html, body {{ min-height:100%; }}
  body {{
    font-family:'Vazirmatn',Tahoma,sans-serif;
    background:var(--bg); color:var(--text);
    min-height:100vh; padding:24px 16px 40px;
    overflow-x:hidden;
  }}
  body::before {{
    content:''; position:fixed; top:-30%; right:-25%;
    width:550px; height:550px;
    background:radial-gradient(circle, rgba(99,102,241,.28), transparent 70%);
    pointer-events:none; z-index:0;
  }}
  .container {{ max-width:720px; margin:0 auto; position:relative; z-index:1; }}
  .back-link {{
    display:inline-flex; align-items:center; gap:6px;
    color:var(--primary); text-decoration:none; font-size:14px;
    font-weight:600; margin-bottom:24px; padding:8px 14px;
    background:var(--surface); border:1px solid var(--border);
    border-radius:10px; transition:all .2s;
  }}
  .back-link:hover {{ background:var(--surface2); }}
  header {{ margin-bottom:32px; }}
  h1 {{
    font-size:26px; font-weight:800; margin-bottom:8px;
    background:linear-gradient(135deg,#fff 30%,var(--purple));
    -webkit-background-clip:text; -webkit-text-fill-color:transparent; background-clip:text;
  }}
  .lead {{ color:var(--muted); font-size:14px; line-height:1.8; }}
  .group {{ margin-bottom:32px; }}
  .group h2 {{
    font-size:18px; font-weight:700; margin-bottom:6px; color:var(--text);
  }}
  .group-desc {{ color:var(--muted); font-size:13px; margin-bottom:14px; }}
  .error-grid {{ display:grid; gap:10px; }}
  .error-card {{
    background:var(--surface); border:1px solid var(--border);
    border-radius:14px; padding:16px;
    border-right:4px solid var(--primary);
  }}
  .error-code {{
    display:inline-block; font-family:'Courier New',monospace;
    font-size:14px; font-weight:700; color:var(--error);
    background:rgba(248,113,113,.12); padding:4px 12px;
    border-radius:8px; margin-bottom:8px;
  }}
  .error-title {{
    font-size:15px; font-weight:700; margin-bottom:6px; color:var(--text);
  }}
  .error-desc {{ font-size:13px; color:var(--muted); line-height:1.8; }}
  .footer {{
    text-align:center; font-size:12px; color:var(--muted);
    margin-top:40px; line-height:1.8;
  }}
</style>
</head>
<body>
<div class="container">
  <a href="/" class="back-link">→ بازگشت به صفحه اصلی</a>
  <header>
    <h1>راهنمای خطاها</h1>
    <p class="lead">
      اگر با کد خطایی روبرو شدید، کد آن را در این صفحه پیدا کنید تا توضیح آن را بخوانید.
      کد خطاها به صورت <code style="background:var(--surface2);padding:2px 6px;border-radius:6px;">EXXXX</code> نمایش داده می‌شوند.
    </p>
  </header>
  {sections_html}
  <p class="footer">
    پارس‌گو — ساخته‌شده با ❤️ برای فارسی‌زبانان
  </p>
</div>
</body>
</html>
"""
