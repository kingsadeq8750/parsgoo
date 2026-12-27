import os
import re
import gc
import uuid
import wave
import tempfile
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR = os.getenv("AUDIO_DIR") or os.path.join(tempfile.gettempdir(), "parsgoo_audio")

MODELS = {
    "male": os.getenv("MALE_MODEL_PATH", os.path.join(BASE_DIR, "models", "fa_IR-amir-medium.onnx")),
    "female": os.getenv("FEMALE_MODEL_PATH", os.path.join(BASE_DIR, "models", "fa_IR-mana-medium.onnx")),
}

_voice = None
_voice_name = None
_lock = threading.Lock()


def _get_voice(voice_name: str):
    global _voice, _voice_name
    with _lock:
        if _voice is not None and _voice_name == voice_name:
            return _voice
        _voice = None
        _voice_name = None
        gc.collect()

        from piper_tts import PiperVoice
        path = MODELS.get(voice_name)
        if not path or not os.path.exists(path):
            raise RuntimeError(f"مدل {voice_name} پیدا نشد: {path}")
        try:
            _voice = PiperVoice.load(path)
        except Exception as e:
            raise RuntimeError(f"خطا در بارگذاری مدل {voice_name}: {type(e).__name__}: {e}")
        _voice_name = voice_name
        return _voice


_SENTENCE_END = re.compile(r'(?<=[.!?؟۔])\s+')


def _split_text(text: str, max_len: int = 200) -> list:
    if len(text) <= max_len:
        return [text]

    sentences = [s.strip() for s in _SENTENCE_END.split(text) if s.strip()]
    if not sentences:
        sentences = [text]

    parts = []
    current = ''
    for s in sentences:
        if not current:
            current = s
        elif len(current) + 1 + len(s) <= max_len:
            current = current + ' ' + s
        else:
            parts.append(current)
            current = s
    if current:
        parts.append(current)

    result = []
    for p in parts:
        if len(p) <= max_len:
            result.append(p)
            continue
        while len(p) > max_len:
            cut = -1
            for sep in ['، ', ', ', '؛ ', ' ', '\n']:
                pos = p.rfind(sep, 0, max_len)
                if pos > cut:
                    cut = pos + len(sep)
            if cut <= 0:
                cut = max_len
            result.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            result.append(p)
    return result


def synthesize(text: str, voice: str = "male", speed: float = 1.0):
    speed = max(0.5, min(2.0, float(speed)))
    length_scale = max(0.55, min(2.5, 1.15 / speed))

    os.makedirs(AUDIO_DIR, exist_ok=True)
    audio_id = uuid.uuid4().hex
    wav_path = os.path.join(AUDIO_DIR, f"{audio_id}.wav")
    voice_obj = _get_voice(voice)
    chunks = _split_text(text)

    syn_config = None
    try:
        from piper_tts import SynthesisConfig
        syn_config = SynthesisConfig(length_scale=length_scale)
    except Exception:
        syn_config = None

    part_paths = []
    for i, chunk in enumerate(chunks):
        part_path = os.path.join(AUDIO_DIR, f"{audio_id}.part{i}.wav")
        with wave.open(part_path, "wb") as wf:
            try:
                if syn_config is not None:
                    voice_obj.synthesize_wav(chunk, wf, syn_config=syn_config)
                else:
                    voice_obj.synthesize_wav(chunk, wf)
            except Exception:
                voice_obj.synthesize_wav(chunk, wf)
        part_paths.append(part_path)

    params = None
    frames = []
    for part_path in part_paths:
        with wave.open(part_path, "rb") as wf:
            if params is None:
                params = (wf.getnchannels(), wf.getsampwidth(), wf.getframerate())
            frames.append(wf.readframes(wf.getnframes()))
        os.remove(part_path)

    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(params[0])
        wf.setsampwidth(params[1])
        wf.setframerate(params[2])
        for frame in frames:
            wf.writeframes(frame)

    with wave.open(wav_path, "rb") as wf:
        duration = wf.getnframes() / wf.getframerate()
    return audio_id, duration
