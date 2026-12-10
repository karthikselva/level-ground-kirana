"""Downloads every local model the app uses into models/ (and the Hugging Face cache for Whisper). Run once before the venue."""
import sys, urllib.request
from pathlib import Path
from huggingface_hub import hf_hub_download, snapshot_download

M = Path(__file__).resolve().parents[1] / "models"
M.mkdir(exist_ok=True)
for size in ("base", "small"):
    print("whisper", size, snapshot_download(f"Systran/faster-whisper-{size}"))
for f in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
    if not (M / f).exists():
        print("kokoro", f)
        urllib.request.urlretrieve(f"https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/{f}", M / f)
snapshot_download("tinisoft/piper-ta_IN-rasa_female-medium", local_dir=M / "piper-ta")
snapshot_download("tinisoft/piper-ta_IN-rasa_male-medium", local_dir=M / "piper-ta-male")
for f in ["en/en_US/joe/medium/en_US-joe-medium.onnx", "en/en_GB/alba/medium/en_GB-alba-medium.onnx", "hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx",
          "hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx", "en/en_US/lessac/medium/en_US-lessac-medium.onnx"]:
    for ext in ("", ".json"):
        print(hf_hub_download("rhasspy/piper-voices", f + ext, local_dir=M / "piper-voices"))
print("done ->", M)
