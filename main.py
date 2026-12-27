import os
import logging
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from normalize import normalize_persian
from tts_engine import synthesize, AUDIO_DIR, MODELS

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

@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"detail": "محدودیت مصرف"})

class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_CHARS)
    voice: str = Field(default="male", pattern="^(male|female)$")
    speed: float = Field(default=1.0, ge=0.5, le=2.0)

@app.post("/api/tts")
@limiter.limit(RATE_LIMIT)
def tts(request: Request, body: TTSRequest):
    logger.info(f"TTS request voice={body.voice} speed={body.speed} len={len(body.text)}")
    text = normalize_persian(body.text)
    if not text:
        raise HTTPException(400, "متن خالی است")
    try:
        audio_id, duration = synthesize(text, voice=body.voice, speed=body.speed)
    except Exception as e:
        logger.exception("TTS failed")
        raise HTTPException(500, f"خطا در تولید صوت: {e}")

    wav_path = os.path.join(AUDIO_DIR, f"{audio_id}.wav")
    if not os.path.exists(wav_path):
        raise HTTPException(500, "فایل صوتی تولید نشد")

    try:
        with open(wav_path, "rb") as f:
            audio_bytes = f.read()
    except Exception as e:
        raise HTTPException(500, f"خطا در خواندن فایل صوتی: {e}")

    logger.info(f"TTS done id={audio_id} duration={duration:.2f} size={len(audio_bytes)}")

    return Response(
        content=audio_bytes,
        media_type="audio/wav",
        headers={
            "X-Duration": str(round(duration, 2)),
            "X-Audio-Id": audio_id,
        },
    )

@app.get("/api/audio/{audio_id}.wav")
def get_audio(audio_id: str):
    if "/" in audio_id or ".." in audio_id:
        raise HTTPException(400, "شناسه نامعتبر")
    path = os.path.join(AUDIO_DIR, f"{audio_id}.wav")
    if not os.path.exists(path):
        raise HTTPException(404, "فایل پیدا نشد")
    return FileResponse(path, media_type="audio/wav")

@app.get("/api/health")
def health():
    return {"status": "ok"}

@app.get("/api/debug")
def debug():
    info = {
        "base_dir": BASE_DIR,
        "audio_dir": AUDIO_DIR,
        "audio_dir_exists": os.path.exists(AUDIO_DIR),
        "models": {},
    }
    for name, path in MODELS.items():
        exists = os.path.exists(path)
        size = os.path.getsize(path) if exists else 0
        info["models"][name] = {"path": path, "exists": exists, "size": size}
    return info

@app.get("/")
def home():
    return FileResponse(STATIC_INDEX, media_type="text/html")
