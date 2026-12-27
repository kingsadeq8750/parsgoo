import os
import uuid
import wave
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR = os.getenv("AUDIO_DIR") or os.path.join(tempfile.gettempdir(), "parsgoo_audio")

MODELS = {
    "male": os.getenv("MALE_MODEL_PATH", os.path.join(BASE_DIR, "models", "fa_IR-amir-medium.onnx")),
    "female": os.getenv("FEMALE_MODEL_PATH", os.path.join(BASE_DIR, "models", "fa_IR-mana-medium.onnx")),
}

_voices = {}

def _get_voice(voice_name: str):
    if voice_name not in _voices:
        from piper_tts import PiperVoice
        path = MODELS.get(voice_name)
        if not path or not os.path.exists(path):
            raise RuntimeError(f"مدل {voice_name} پیدا نشد: {path}")
        _voices[voice_name] = PiperVoice.load(path)
    return _voices[voice_name]

def _split_text(text: str, max_len: int = 250) -> list:
    if len(text) <= max_len:
        return [text]
    parts = []
    while len(text) > max_len:
        cut = -1
        for sep in [". ", "! ", "? ", "؟ ", "، "]:
            pos = text.rfind(sep, 0, max_len)
            if pos > cut:
                cut = pos + len(sep)
        if cut <= 0:
            pos = text.rfind(" ", 0, max_len)
            cut = pos if pos > 0 else max_len
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        parts.append(text)
    return parts

def synthesize(text: str, voice: str = "male"):
    os.makedirs(AUDIO_DIR, exist_ok=True)
    audio_id = uuid.uuid4().hex
    wav_path = os.path.join(AUDIO_DIR, f"{audio_id}.wav")
    voice_obj = _get_voice(voice)
    chunks = _split_text(text)

    syn_config = None
    try:
        from piper_tts import SynthesisConfig
        syn_config = SynthesisConfig(length_scale=1.15)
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
