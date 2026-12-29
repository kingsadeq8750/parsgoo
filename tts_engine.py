import os
import uuid
import asyncio
import logging
import traceback
import concurrent.futures
import edge_tts

logger = logging.getLogger("parsgoo.tts")
AUDIO_DIR = os.getenv("AUDIO_DIR") or "/tmp/parsgoo_audio"

VOICE_MAP = {
    "male": "fa-IR-FaridNeural",
    "female": "fa-IR-DilaraNeural",
}

class TTSServiceError(Exception):
    """خطای ارتباط با سرویس Edge TTS"""
    pass

class AudioFileError(Exception):
    """خطای تولید یا نوشتن فایل صوتی"""
    pass

def _fmt_rate(speed: float) -> str:
    pct = int(round((float(speed) - 1.0) * 100))
    pct = max(-50, min(100, pct))
    return f"{pct:+d}%"

def _fmt_pitch(pitch: int) -> str:
    # Edge TTS فقط Hz قبول می‌کند (مثلا +0Hz)، نه درصد
    hz = int(round(float(pitch)))
    hz = max(-100, min(100, hz))
    return f"{hz:+d}Hz"

async def _synthesize_async(text: str, voice: str, speed: float, pitch: int, audio_path: str):
    voice_name = VOICE_MAP.get(voice, VOICE_MAP["male"])
    rate_str = _fmt_rate(speed)
    pitch_str = _fmt_pitch(pitch)
    try:
        communicate = edge_tts.Communicate(
            text,
            voice_name,
            rate=rate_str,
            pitch=pitch_str,
        )
        await communicate.save(audio_path)
    except Exception as e:
        logger.error("Edge TTS failed: %s\n%s", e, traceback.format_exc())
        raise TTSServiceError(str(e)) from e

def _run_coro(coro):
    try:
        asyncio.get_running_loop()
        in_loop = True
    except RuntimeError:
        in_loop = False
    if in_loop:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(asyncio.run, coro).result()
    else:
        asyncio.run(coro)

def synthesize(text: str, voice: str = "male", speed: float = 1.0, pitch: int = 0) -> tuple:
    os.makedirs(AUDIO_DIR, exist_ok=True)
    audio_id = uuid.uuid4().hex
    audio_path = os.path.join(AUDIO_DIR, f"{audio_id}.mp3")

    try:
        _run_coro(_synthesize_async(text, voice, speed, pitch, audio_path))
    except TTSServiceError:
        raise
    except Exception as e:
        logger.error("Audio synth wrapper failed: %s\n%s", e, traceback.format_exc())
        raise AudioFileError(str(e)) from e

    if not os.path.exists(audio_path) or os.path.getsize(audio_path) == 0:
        raise AudioFileError("Generated audio file is empty")

    duration = 0.0
    try:
        from mutagen.mp3 import MP3
        duration = MP3(audio_path).info.length
    except Exception:
        pass

    return audio_id, duration
