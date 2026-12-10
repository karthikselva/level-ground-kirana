"""The whole stack in one place: every layer, its options, licences, sizes, and the benchmark numbers behind the defaults.
Used by the Settings page (Stack + Benchmarks tabs) to show and switch components live."""
import glob, json, os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "benchmarks"

LAYERS = [
    {"layer": "UI", "component": "Gradio 6 (Blocks)", "license": "Apache-2.0", "runs": "local, port 7860", "ram_mb": 180,
     "notes": "Customer call, shopkeeper, developer mode, settings, architecture"},
    {"layer": "Speech-to-text", "component": "faster-whisper (CTranslate2, int8, CPU)", "license": "MIT (code + Whisper weights)", "runs": "in-process",
     "ram_mb": None, "notes": "Per language: Hindi = small (+script prompt), Tamil/English = base (+prompt)"},
    {"layer": "Agent host", "component": "kirana/agent.py: MCP client + tool loop + guardrails", "license": "ours", "runs": "in-process",
     "ram_mb": None, "notes": "Hides session_id/customer_id from the model, grounds calls in the customer's words, composes replies"},
    {"layer": "LLM", "component": "Ollama + Qwen3 (open weights)", "license": "Ollama MIT · Qwen3 Apache-2.0", "runs": "Ollama server :11434",
     "ram_mb": None, "notes": "qwen3:1.7b default on the i3; switch below"},
    {"layer": "MCP servers (ours)", "component": "inventory · orders · customer-memory · supplier (FastMCP, stdio)", "license": "ours, mcp SDK MIT",
     "runs": "4 Python subprocesses", "ram_mb": 4 * 45, "notes": "Real MCP over stdio JSON-RPC; one SQLite DB (WAL)"},
    {"layer": "MCP server (existing)", "component": "@modelcontextprotocol/server-filesystem 2.4.1", "license": "MIT", "runs": "Node subprocess",
     "ram_mb": 45, "notes": "Receipts in bills/; 2.4.2 is broken on Windows, pinned"},
    {"layer": "Data", "component": "SQLite (kirana.db)", "license": "public domain", "runs": "file", "ram_mb": 5, "notes": "36 products, 6 customers, suppliers, missed demand"},
    {"layer": "Text-to-speech", "component": "Kokoro-82M ONNX (Hindi, female hf_alpha) · Piper (Tamil rasa female, English alba female)", "license": "Kokoro Apache-2.0 · Piper MIT · voices CC-BY-4.0 / CC0",
     "runs": "in-process (onnxruntime)", "ram_mb": None, "notes": "Spoken line is short and in the right script"},
]

LLM_OPTIONS = {
    "qwen3:1.7b": {"disk_gb": 1.4, "license": "Apache-2.0", "verdict": "default: only model fast enough on the i3 (≈11 s/turn), 16/16 with grounding"},
    "qwen3:4b-instruct-2507-q4_K_M": {"disk_gb": 2.5, "license": "Apache-2.0", "verdict": "better wording, ≈3-4x slower"},
    "qwen3:8b": {"disk_gb": 5.2, "license": "Apache-2.0", "verdict": "most accurate arguments, too slow on CPU (60-100 s/turn); use on a GPU box"},
    "qwen3:4b": {"disk_gb": 2.5, "license": "Apache-2.0", "verdict": "thinking-only build: ignores think=false; do not use"},
}
STT_SIZES = {"tiny": 75, "base": 142, "small": 464, "medium": 1500}
TTS_OPTIONS = {
    "hi": {"kokoro": "Kokoro-82M (Apache-2.0) · male hm_omega / hm_psi, female hf_alpha / hf_beta · ≈6 s per sentence", "piper": "Piper hi_IN pratham (male) / priyamvada (female): CC-BY-NC-SA-4.0 ⚠ non-commercial · ≈0.7 s"},
    "ta": {"piper": "Piper ta_IN rasa male / female (CC-BY-4.0, AI4Bharat Rasa) · ≈1 s", "kokoro": "Kokoro (no Tamil voice; poor, 62% round-trip)"},
    "en": {"piper": "Piper en_US joe male (CC0) / en_GB alba female (CC-BY-4.0) · ≈0.9 s", "kokoro": "Kokoro am_michael male / af_heart female (Apache-2.0) · ≈9 s, most natural"},
}
KOKORO_VOICES = {"hi": ["hf_alpha", "hf_beta", "hm_omega", "hm_psi"], "en": ["af_heart", "bf_emma", "am_michael"]}


def ollama_models() -> list[str]:
    try:
        import ollama
        return sorted(m.model for m in ollama.Client().list().models)
    except Exception:
        return list(LLM_OPTIONS)


def ollama_ps() -> list[dict]:
    try:
        import ollama
        return [{"model": m.model, "ram_gb": round((m.size or 0) / 1e9, 2), "vram_gb": round((m.size_vram or 0) / 1e9, 2)} for m in ollama.Client().ps().models]
    except Exception:
        return []


def _load(p):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def agent_bench_rows() -> list[list]:
    rows = []
    for f in sorted(glob.glob(str(BENCH / "agent" / "*.json"))):
        if os.path.basename(f).startswith("ps_"):
            continue
        d = _load(f)
        if not d or "results" not in d:
            continue
        res = d["results"]
        secs = [s for r in res for s in r["secs"]]
        langs = {}
        for r in res:
            langs.setdefault(r["lang"], [0, 0])
            langs[r["lang"]][0] += r["ok"]; langs[r["lang"]][1] += 1
        ps = _load(Path(f).parent / ("ps_" + Path(f).name)) or {}
        ram = next((round(m.get("size", 0) / 1e9, 2) for m in ps.get("models", []) if m.get("name", m.get("model")) == d["model"]), None)
        rows.append([d["model"], "on" if d.get("grounding", True) else "off", Path(f).stem.split("_")[-1],
                     f"{sum(r['ok'] for r in res)}/{len(res)}", round(sum(secs) / max(1, len(secs)), 1), max(secs) if secs else None, ram,
                     " · ".join(f"{k} {v[0]}/{v[1]}" for k, v in langs.items()),
                     ", ".join(r["scenario"] for r in res if not r["ok"]) or "-"])
    return rows


def voice_rows():
    d = _load(BENCH / "bench_voice_all.json") or []
    tts = [[r["lang"], r["engine"], r.get("synth_s"), r.get("audio_s"), r.get("rtf"), r.get("roundtrip_similarity"), (r.get("heard") or r.get("error", ""))[:90]]
           for r in d if r["kind"] == "tts"]
    stt = [[r["lang"], r["whisper"], "yes" if r["script_prompt"] else "no", r["stt_s"], r["audio_s"], r["script"], r["products_found"], r["heard"][:90]]
           for r in d if r["kind"] == "stt"]
    return tts, stt


def ram_rows():
    d = _load(BENCH / "ram.json") or {}
    return [[k, v.get("ram_mb"), v.get("load_s"), v.get("note", "")] for k, v in d.items()]


def llm_quick_rows():
    d = _load(BENCH / "llm_quick.json") or {"rows": [], "hosted": {"rows": []}}
    q = [[r["model"], r["disk_gb"], r["test_a"], r["test_a_s"], r["eval_tok_s"], r["test_b"], r["loop"], r["loop_s"], r["notes"]] for r in d["rows"]]
    h = [[r["id"], r["canonical"], "yes" if r["open_weights"] else "no", "yes" if r["tools"] else "no",
          "grey (open model, hosted)" if r["open_weights"] else "out (closed)"] for r in d["hosted"]["rows"]]
    return q, h, d.get("_about", ""), d["hosted"].get("_about", "")


def cloud_rows():
    d = _load(BENCH / "cloud" / "summary.json") or {}
    rows = [[r["provider"], r["model"], r["summary"].split(":", 1)[-1].strip(), ", ".join(f.split()[1] for f in r.get("fails", [])) or "-"]
            for r in d.get("llm", [])]
    rows += [[r["provider"], r["model"] + " (STT)", f"{r['audio']}: {r['seconds']} s", r["heard"][:60]] for r in d.get("stt", [])]
    return rows or [["-", "not run yet", "add keys to .env, then: uv run python benchmarks/cloud_bench.py", "-"]]
