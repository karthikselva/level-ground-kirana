"""Speech-to-text (faster-whisper) and text-to-speech. Defaults chosen by benchmark + licence:
Hindi = Kokoro-82M hm_omega (Apache-2.0; Piper Hindi voices are CC-BY-NC-SA), Tamil = Piper rasa male (CC-BY-4.0),
English = Piper joe (CC0). Female voices by default (the shop is "Lakshmi Akka Store"). All local, CPU."""
import os, time, wave, io
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MODELS = Path(os.environ.get("KIRANA_MODELS", ROOT / "models"))
WHISPER_SIZE = os.environ.get("WHISPER_SIZE", "auto")   # auto = per language (benchmark: Hindi needs small, Tamil/English fine on base)
SIZE_BY_LANG = {"hi": os.environ.get("WHISPER_HI", "small"), "ta": os.environ.get("WHISPER_TA", "base"), "en": os.environ.get("WHISPER_EN", "base")}
STT_LANG = {"Hinglish": "hi", "Hindi": "hi", "Tanglish": "ta", "Tamil": "ta", "English": "en"}
# Biases Whisper to the right script (base otherwise sometimes writes Hindi in Urdu script).
PROMPT = {"hi": "नमस्ते भैया, मैं शर्मा जी। दो मैगी, एक दूध, खाते में लिख दो।",
          "ta": "அண்ணா, நான் லட்சுமி. ரெண்டு மேகி, ஒரு பால், கணக்குல எழுதுங்க.",
          "en": "Hi, this is Priya. Two Maggi and one milk, UPI please."}

_whisper = {}
_kokoro = None
_piper = None


def stt_model(size: str | None = None):
    size = size or (WHISPER_SIZE if WHISPER_SIZE != "auto" else "base")
    if size not in _whisper:
        from faster_whisper import WhisperModel
        _whisper[size] = WhisperModel(size, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    return _whisper[size]


STT_CLOUD = os.environ.get("STT_CLOUD", "")   # e.g. "groq:whisper-large-v3-turbo"; empty = local only
LAST_STT_SOURCE = ""


def transcribe(path: str, lang: str, size: str | None = None, prompt: bool = True) -> tuple[str, float]:
    global LAST_STT_SOURCE
    t = time.time()
    code = STT_LANG.get(lang, "en")
    if STT_CLOUD and size is None:   # cloud Whisper first, local Whisper if it fails or is rate-limited
        try:
            from . import cloud
            prov, model = STT_CLOUD.split(":", 1)
            text = cloud.transcribe(prov, model, path, code, PROMPT[code] if prompt else "")
            LAST_STT_SOURCE = STT_CLOUD
            return text.strip(), round(time.time() - t, 2)
        except Exception:
            pass
    LAST_STT_SOURCE = "local"
    size = size or (SIZE_BY_LANG[code] if WHISPER_SIZE == "auto" else WHISPER_SIZE)
    segs, _ = stt_model(size).transcribe(path, language=code, beam_size=1, vad_filter=True,
                                         initial_prompt=PROMPT[code] if prompt else None)
    return " ".join(s.text.strip() for s in segs).strip(), round(time.time() - t, 2)


def kokoro():
    global _kokoro
    if _kokoro is None:
        from kokoro_onnx import Kokoro
        _kokoro = Kokoro(str(MODELS / "kokoro-v1.0.onnx"), str(MODELS / "voices-v1.0.bin"))
    return _kokoro


# name -> (language, file, licence)
PIPER_CHOICES = {
    "ta_IN-rasa_male (CC-BY-4.0)": ("ta", MODELS / "piper-ta-male" / "ta_IN-rasa_male-medium.onnx"),
    "ta_IN-rasa_female (CC-BY-4.0)": ("ta", MODELS / "piper-ta" / "ta_IN-rasa_female-medium.onnx"),
    "en_US-joe male (CC0)": ("en", MODELS / "piper-voices/en/en_US/joe/medium/en_US-joe-medium.onnx"),
    "en_GB-alba female (CC-BY-4.0)": ("en", MODELS / "piper-voices/en/en_GB/alba/medium/en_GB-alba-medium.onnx"),
    "hi_IN-pratham male (CC-BY-NC-SA ⚠)": ("hi", MODELS / "piper-voices/hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx"),
    "hi_IN-priyamvada female (CC-BY-NC-SA ⚠)": ("hi", MODELS / "piper-voices/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx"),
}
PIPER_SELECTED = {"ta": os.environ.get("PIPER_TA", "ta_IN-rasa_female (CC-BY-4.0)"),
                  "en": os.environ.get("PIPER_EN", "en_GB-alba female (CC-BY-4.0)"),
                  "hi": os.environ.get("PIPER_HI", "hi_IN-pratham male (CC-BY-NC-SA ⚠)")}
PIPER_VOICES = {k: PIPER_CHOICES[v][1] for k, v in PIPER_SELECTED.items()}
KOKORO_VOICE = {"hi": os.environ.get("KOKORO_HI", "hf_alpha"), "en": os.environ.get("KOKORO_EN", "af_heart"), "ta": "hf_alpha"}  # female: the shop is "Lakshmi Akka"
TTS_ENGINE = {"hi": os.environ.get("TTS_HI", "kokoro"), "ta": os.environ.get("TTS_TA", "piper"), "en": os.environ.get("TTS_EN", "piper")}


def piper(target: str = "ta"):
    """Loads (and caches) the currently selected Piper voice for a language."""
    global _piper
    if _piper is None:
        _piper = {}
    name = PIPER_SELECTED[target]
    if name not in _piper:
        from piper_tts import PiperVoice
        _piper[name] = PiperVoice.load(str(PIPER_CHOICES[name][1]))
    return _piper[name]


def tts(text: str, lang: str, engine: str | None = None) -> tuple[int, np.ndarray, float]:
    """Returns (sample_rate, float32 mono samples, seconds taken)."""
    t = time.time()
    target = {"Hinglish": "hi", "Hindi": "hi", "Tanglish": "ta", "Tamil": "ta", "English": "en"}[lang]
    engine = engine or TTS_ENGINE.get(target, "piper")
    if engine == "piper":
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            piper(target).synthesize_wav(text, w)
        buf.seek(0)
        with wave.open(buf, "rb") as r:
            sr = r.getframerate()
            audio = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    else:
        voice = KOKORO_VOICE.get(target, "hf_alpha")
        kl = {"hi": "hi", "en": "en-us", "ta": "hi"}[target]
        audio, sr = kokoro().create(text, voice=voice, lang=kl)
    return sr, np.asarray(audio, dtype=np.float32), round(time.time() - t, 2)


def warm(langs=("Hindi", "Tamil", "English")):
    for s in set(SIZE_BY_LANG.values()) if WHISPER_SIZE == "auto" else {WHISPER_SIZE}:
        stt_model(s)
    for l in langs:
        tts({"Hindi": "नमस्ते", "Tamil": "வணக்கம்", "English": "Hello"}[l], l)
