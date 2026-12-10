"""Measures resident RAM added by each local model (process RSS delta after load + one inference) and load time."""
import gc, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.stdout.reconfigure(encoding="utf-8")
import psutil
from kirana import speech

P = psutil.Process()
out = {}


def measure(name, load, run, note=""):
    gc.collect(); r0 = P.memory_info().rss; t = time.time()
    obj = load(); run(obj)
    out[name] = {"ram_mb": round((P.memory_info().rss - r0) / 1e6), "load_s": round(time.time() - t, 1), "note": note}
    print(name, out[name], flush=True)
    return obj


wav = str(Path(__file__).parent / "sample_hi.wav")
sr, a, _ = speech.tts("नमस्ते भैया, दो मैगी और एक दूध।", "Hindi", engine="piper") if (speech.MODELS / "piper-voices").exists() else (None, None, None)
if a is not None:
    import soundfile as sf; sf.write(wav, a, sr)
for size in ("base", "small"):
    measure(f"whisper-{size} (int8)", lambda s=size: speech.stt_model(s), lambda m: list(m.transcribe(wav, language="hi")[0]), "faster-whisper, CPU")
measure("kokoro-82M onnx", lambda: speech.kokoro(), lambda k: k.create("नमस्ते", voice="hf_alpha", lang="hi"), "Hindi/English voices")
for lang in ("ta", "en", "hi"):
    measure(f"piper {speech.PIPER_VOICES[lang].stem}", lambda l=lang: speech.piper(l), lambda v: list(v.synthesize("hello")), "per voice")
try:
    import ollama
    for m in ollama.Client().ps().models:
        out[f"ollama {m.model}"] = {"ram_mb": round(m.size / 1e6), "load_s": None, "note": f"Ollama resident size, context {getattr(m, 'context_length', '')}"}
except Exception as e:
    print("ollama ps failed", e)
json.dump(out, open(Path(__file__).parent / "ram.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
