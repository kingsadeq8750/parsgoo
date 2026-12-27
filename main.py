import os
import logging
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from normalize import normalize_persian
from tts_engine import synthesize, AUDIO_DIR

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
)

@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"detail": "محدودیت مصرف"})

class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_CHARS)
    voice: str = Field(default="male", pattern="^(male|female)$")

@app.post("/api/tts")
@limiter.limit(RATE_LIMIT)
def tts(request: Request, body: TTSRequest):
    logger.info(f"TTS request voice={body.voice} len={len(body.text)}")
    text = normalize_persian(body.text)
    if not text:
        raise HTTPException(400, "متن خالی است")
    try:
        audio_id, duration = synthesize(text, voice=body.voice)
        logger.info(f"TTS done id={audio_id} duration={duration}")
    except Exception as e:
        logger.exception("TTS failed")
        raise HTTPException(500, f"خطا در تولید صوت: {e}")
    return {
        "audio_url": f"/api/audio/{audio_id}.wav",
        "duration": round(duration, 2),
    }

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

@app.get("/")
def home():
    return FileResponse(STATIC_INDEX, media_type="text/html")
