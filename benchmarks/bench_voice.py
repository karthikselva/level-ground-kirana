"""Voice benchmark: every TTS engine/voice per language (speed + Whisper round-trip intelligibility),
and STT per language (Whisper base/small, with/without script prompt) scored on products recovered."""
import io, json, sys, time, wave
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, soundfile as sf
from rapidfuzz import fuzz

from kirana import db, speech
from kirana.lang import split_items, parse_qty, strip_history_words, normalise
from kirana.match import match_product

OUT = Path("bench_audio"); OUT.mkdir(exist_ok=True)
M = speech.MODELS
PV = M / "piper-voices"
from piper_tts import PiperVoice
PIPER = {
    "piper:ta_IN-rasa": M / "piper-ta" / "ta_IN-rasa_female-medium.onnx",
    "piper:hi_IN-pratham": PV / "hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx",
    "piper:hi_IN-priyamvada": PV / "hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx",
    "piper:en_US-lessac": PV / "en/en_US/lessac/medium/en_US-lessac-medium.onnx",
    "piper:en_GB-alba": PV / "en/en_GB/alba/medium/en_GB-alba-medium.onnx",
}
_pv = {}


def synth(engine, text):
    t = time.time()
    if engine.startswith("piper:"):
        if engine not in _pv:
            _pv[engine] = PiperVoice.load(str(PIPER[engine]))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            _pv[engine].synthesize_wav(text, w)
        buf.seek(0)
        with wave.open(buf, "rb") as r:
            sr = r.getframerate(); a = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    else:
        _, voice, lang = engine.split(":")
        a, sr = speech.kokoro().create(text, voice=voice, lang=lang)
    return sr, np.asarray(a, dtype=np.float32), time.time() - t


# ---------- TTS matrix (agent replies) ----------
REPLIES = {
    "Hindi (Devanagari)": ("hi", "दूध ख़त्म है, अमूल ताज़ा 28 रुपये का चलेगा? अभी तक कुल 60 रुपये।",
                           ["kokoro:hf_alpha:hi", "kokoro:hf_beta:hi", "kokoro:hm_omega:hi", "kokoro:hm_psi:hi", "piper:hi_IN-pratham", "piper:hi_IN-priyamvada"]),
    "Tamil (script)": ("ta", "நந்தினி பால் இல்லை, அமுல் பால் 28 ரூபாய், சரியா? இதுவரை மொத்தம் 55 ரூபாய்.",
                       ["piper:ta_IN-rasa", "kokoro:hf_alpha:hi"]),
    "English": ("en", "Nandini milk is out of stock; Amul Taaza for 28 rupees, okay? Total so far 30 rupees.",
                ["kokoro:af_heart:en-us", "kokoro:am_michael:en-us", "kokoro:bf_emma:en-gb", "piper:en_US-lessac", "piper:en_GB-alba"]),
    "Hinglish (romanised) via English voice": ("en", "Nandini doodh khatam hai, Amul Taaza 28 rupaye chalega? Abhi tak 60 rupaye.",
                                               ["kokoro:af_heart:en-us", "piper:en_US-lessac"]),
    "Hinglish (romanised) via Hindi voice": ("hi", "Nandini doodh khatam hai, Amul Taaza 28 rupaye chalega? Abhi tak 60 rupaye.",
                                             ["kokoro:hf_alpha:hi", "piper:hi_IN-pratham"]),
}


def tts_bench(rows):
    wm = speech.stt_model("small")
    for label, (code, text, engines) in REPLIES.items():
        for e in engines:
            try:
                synth(e, "नमस्ते" if code == "hi" else "வணக்கம்" if code == "ta" else "hello")  # warm
                sr, a, secs = synth(e, text)
                dur = len(a) / sr
                f = OUT / f"tts_{label[:6]}_{e.replace(':', '_')}.wav".replace(" ", "")
                sf.write(f, a, sr)
                segs, _ = wm.transcribe(str(f), language=code, beam_size=1, vad_filter=True)
                heard = " ".join(s.text.strip() for s in segs)
                score = fuzz.ratio(normalise(text), normalise(heard))
                rows.append({"kind": "tts", "lang": label, "engine": e, "synth_s": round(secs, 2), "audio_s": round(dur, 2),
                             "rtf": round(secs / dur, 2), "roundtrip_similarity": round(score), "heard": heard})
            except Exception as ex:
                rows.append({"kind": "tts", "lang": label, "engine": e, "error": str(ex)[:160]})
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)


# ---------- STT matrix (customer utterances) ----------
UTT = {
    "Hinglish": ("hi", "piper:hi_IN-pratham", "Bhaiya, main Sharma ji. Do Maggi, ek doodh, aur woh wala biscuit jo pichli baar liya tha.",
                 {"MAG-70", "NAN-TM500"}),
    "Hindi": ("hi", "kokoro:hf_alpha:hi", "भैया, मैं शर्मा जी। दो मैगी, एक दूध, और वो वाला बिस्कुट जो पिछली बार लिया था।", {"MAG-70", "NAN-TM500"}),
    "Tanglish": ("ta", "piper:ta_IN-rasa", "அண்ணா, நான் லட்சுமி. ரெண்டு மேகி, ஒரு பால், அப்புறம் போன தடவை வாங்கின பிஸ்கட் குடுங்க.", {"MAG-70", "NAN-TM500"}),
    "Tamil": ("ta", "piper:ta_IN-rasa", "சரி, அமுல் பால் ஓகே. கணக்குல எழுதுங்க.", {"AMU-TZ500"}),
    "English": ("en", "kokoro:af_heart:en-us", "Hi, this is Priya. Two Maggi and one milk please.", {"MAG-70", "NAN-TM500"}),
    "Hindi-2": ("hi", "piper:hi_IN-priyamvada", "एक टाटा नमक और छह अंडे दे दो।", {"TAT-SALT1", "EGG-6"}),
    "Tamil-2": ("ta", "piper:ta_IN-rasa", "ஒரு டாடா உப்பு, ரெண்டு மேகி குடுங்க.", {"TAT-SALT1", "MAG-70"}),
}


def skus(text):
    P = db.products(db.connect())
    out = set()
    for seg in split_items(text):
        _, rest = parse_qty(strip_history_words(seg))
        m = match_product(rest, P) if rest else []
        if m:
            out.add(m[0][0]["sku"])
    return out


def script(text):
    if any("؀" <= c <= "ۿ" for c in text): return "Urdu/Arabic"
    if any("ऀ" <= c <= "ॿ" for c in text): return "Devanagari"
    if any("஀" <= c <= "௿" for c in text): return "Tamil"
    return "Latin"


def stt_bench(rows):
    for label, (code, eng, text, want) in UTT.items():
        sr, a, _ = synth(eng, text)
        f = OUT / f"utt_{label}.wav"; sf.write(f, a, sr)
        for size in ("base", "small"):
            for prompt in (False, True):
                lang = {"hi": "Hindi", "ta": "Tamil", "en": "English"}[code]
                heard, secs = speech.transcribe(str(f), lang, size=size, prompt=prompt)
                got = skus(heard)
                rows.append({"kind": "stt", "lang": label, "whisper": size, "script_prompt": prompt, "stt_s": secs,
                             "audio_s": round(len(a) / sr, 2), "script": script(heard), "products_found": f"{len(got & want)}/{len(want)}",
                             "heard": heard})
                print(json.dumps(rows[-1], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    rows = []
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    if which in ("all", "tts"):
        tts_bench(rows)
    if which in ("all", "stt"):
        stt_bench(rows)
    json.dump(rows, open(f"bench_voice_{which}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
