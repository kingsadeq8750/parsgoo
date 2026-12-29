import os
import uuid
import asyncio
import edge_tts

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


async def _synthesize_async(text: str, voice: str, speed: float, pitch: int, audio_path: str):
    voice_name = VOICE_MAP.get(voice, VOICE_MAP["male"])
    rate_str = f"{int((speed - 1) * 100):+d}%"
    pitch_str = f"{pitch:+d}%"
    try:
        communicate = edge_tts.Communicate(text, voice_name, rate=rate_str, pitch=pitch_str)
        await communicate.save(audio_path)
    except Exception as e:
        raise TTSServiceError() from e


def synthesize(text: str, voice: str = "male", speed: float = 1.0, pitch: int = 0) -> tuple:
    os.makedirs(AUDIO_DIR, exist_ok=True)
    audio_id = uuid.uuid4().hex
    audio_path = os.path.join(AUDIO_DIR, f"{audio_id}.mp3")

    try:
        asyncio.run(_synthesize_async(text, voice, speed, pitch, audio_path))
    except TTSServiceError:
        raise
    except Exception as e:
        raise AudioFileError() from e

    if not os.path.exists(audio_path) or os.path.getsize(audio_path) == 0:
        raise AudioFileError()

    duration = 0.0
    try:
        from mutagen.mp3 import MP3
        duration = MP3(audio_path).info.length
    except Exception:
        pass

    return audio_id, duration
