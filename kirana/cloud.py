"""Free cloud hosts of OPEN-WEIGHTS models, as an optional alternative to the laptop for each stage.
Keys come from .env (git-ignored) or the environment; nothing here is needed for the local demo.
Rule note: an open model on a hosted free tier is a grey area for the hackathon."""
import json, os, re, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "kirana-agent/0.1"   # Cloudflare in front of some providers blocks the default Python user agent (error 1010)


def load_env():
    """Reads KEY=VALUE lines from .env without printing anything."""
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*)\s*$", line)
            if m and m.group(1) not in os.environ:
                os.environ[m.group(1)] = m.group(2).strip().strip('"').strip("'")


PROVIDERS = {
    "groq": {"base_url": "https://api.groq.com/openai/v1", "key": "GROQ_API_KEY", "stt": True, "free": "free tier, rate-limited"},
    "cerebras": {"base_url": "https://api.cerebras.ai/v1", "key": "CEREBRAS_API_KEY", "stt": False, "free": "free tier, ~8K context"},
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "key": "OPENROUTER_API_KEY", "stt": False, "free": ":free models, ~50 requests/day"},
}
# Open-weights families we accept (closed models are out under the hackathon rule even on a free tier).
OPEN = re.compile(r"qwen|llama|gpt-oss|gemma|deepseek|mistral|mixtral|nemotron|phi|granite|olmo|kimi|glm|whisper", re.I)
NOT_CHAT = re.compile(r"whisper|tts|guard|embed|vision-only|playai|orpheus|distil", re.I)


def configured() -> dict:
    load_env()
    return {n: p for n, p in PROVIDERS.items() if os.environ.get(p["key"])}


def list_models(name: str) -> list[str]:
    load_env()
    p = PROVIDERS[name]
    req = urllib.request.Request(p["base_url"] + "/models", headers={"Authorization": f"Bearer {os.environ[p['key']]}", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r).get("data", [])
    ids = [m["id"] for m in data]
    if name == "openrouter":
        ids = [i for i in ids if i.endswith(":free")]
    return [i for i in ids if OPEN.search(i)]


def chat_models(name: str) -> list[str]:
    return [m for m in list_models(name) if not NOT_CHAT.search(m)]


def stt_models(name: str) -> list[str]:
    return [m for m in list_models(name) if "whisper" in m.lower()] if PROVIDERS[name]["stt"] else []


def transcribe(name: str, model: str, wav_path: str, language: str, prompt: str = "") -> str:
    """OpenAI-compatible /audio/transcriptions (Groq hosts open-weights Whisper)."""
    load_env()
    import mimetypes, uuid
    p = PROVIDERS[name]
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in (("model", model), ("language", language), ("prompt", prompt), ("response_format", "json")):
        if v:
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    audio = Path(wav_path).read_bytes()
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode() + audio + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(p["base_url"] + "/audio/transcriptions", data=b"".join(parts),
                                 headers={"Authorization": f"Bearer {os.environ[p['key']]}", "Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r).get("text", "")


def keys(name: str) -> list[str]:
    """All keys for a provider: GROQ_API_KEY, GROQ_API_KEY_2, GROQ_API_KEY_3 ... (e.g. each teammate's own key)."""
    load_env()
    base = PROVIDERS[name]["key"]
    out = [os.environ[base]] if os.environ.get(base) else []
    i = 2
    while os.environ.get(f"{base}_{i}"):
        out.append(os.environ[f"{base}_{i}"]); i += 1
    return out


def chain(spec: str) -> list[dict]:
    """'groq:openai/gpt-oss-120b,cerebras:gpt-oss-120b,local:qwen3:1.7b' -> ordered endpoints, one per key.
    Each entry: {label, backend, model, base_url, api_key}. Unknown or keyless providers are skipped."""
    out = []
    for part in [p.strip() for p in (spec or "").split(",") if p.strip()]:
        prov, _, model = part.partition(":")
        if prov == "local":
            out.append({"label": f"local:{model}", "backend": "ollama", "model": model, "base_url": "", "api_key": ""})
        elif prov in PROVIDERS:
            for i, k in enumerate(keys(prov), 1):
                out.append({"label": f"{prov}:{model}" + (f" (key {i})" if i > 1 else ""), "backend": "openai", "model": model,
                            "base_url": PROVIDERS[prov]["base_url"], "api_key": k})
    return out
