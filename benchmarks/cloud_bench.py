"""Cloud benchmark: the same agent suite and voice tests, with the LLM (and Whisper) on free cloud hosts of open models.
Usage: uv run python benchmarks/cloud_bench.py [scenario-filter] [--max-models N]
Needs keys in .env: GROQ_API_KEY / CEREBRAS_API_KEY / OPENROUTER_API_KEY (any subset). Network-bound, light on the laptop."""
import json, os, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.stdout.reconfigure(encoding="utf-8")
from kirana import cloud

args = sys.argv[1:]
max_models = 3
if "--max-models" in args:
    i = args.index("--max-models"); max_models = int(args[i + 1]); del args[i:i + 2]
filt = args[0] if args else ""
OUT = ROOT / "benchmarks" / "cloud"; OUT.mkdir(parents=True, exist_ok=True)
provs = cloud.configured()
if not provs:
    sys.exit("No cloud keys found. Put GROQ_API_KEY / CEREBRAS_API_KEY / OPENROUTER_API_KEY in .env (git-ignored).")

summary = {"run_at": time.strftime("%Y-%m-%d %H:%M"), "llm": [], "stt": []}
for name, p in provs.items():
    models = cloud.chat_models(name)
    prefer = [m for m in models if any(k in m.lower() for k in ("qwen3", "gpt-oss", "llama-3.3", "llama-4", "llama3.3"))]
    picks = (prefer + [m for m in models if m not in prefer])[:max_models]
    print(f"== {name}: {len(models)} open chat models; testing {picks}", flush=True)
    for m in picks:
        env = {**os.environ, "LLM_BACKEND": "openai", "LLM_BASE_URL": p["base_url"], "LLM_API_KEY": os.environ[p["key"]],
               "LLM_MODEL": m, "KIRANA_DB": str(ROOT / "bench.db"), "KIRANA_BILLS": str(ROOT / "bench_bills"),
               "BENCH_TAG": f"_cloud_{name}", "PYTHONIOENCODING": "utf-8"}
        env.pop("KIRANA_SHEETS_MCP", None)   # seed locally: measure the model, not Google
        t = time.time()
        r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tests" / "tests_agent.py"), filt], env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT)
        lines = [l for l in r.stdout.splitlines() if l.startswith(("PASS", "FAIL", "SUMMARY"))]
        (OUT / f"log_{name}_{m.replace('/', '_').replace(':', '_')}.txt").write_text(r.stdout + "\n" + r.stderr[-3000:], encoding="utf-8")
        ran = sum(1 for l in lines if l.startswith(("PASS", "FAIL")))
        if ran == 0:
            print("   !! no scenarios ran: check the filter / log", flush=True)
        s = next((l for l in lines if l.startswith("SUMMARY")), f"SUMMARY {m}: error ({r.stderr.strip().splitlines()[-1][:160] if r.stderr.strip() else 'no output'})")
        print("  ", s, f"[{time.time() - t:.0f}s total]", flush=True)
        for l in lines:
            if l.startswith("FAIL"):
                print("     ", l[:160])
        summary["llm"].append({"provider": name, "model": m, "summary": s, "fails": [l for l in lines if l.startswith("FAIL")]})
    for m in cloud.stt_models(name)[:2]:
        for wav, lang, prompt in [("utt_Hindi.wav", "hi", "नमस्ते दीदी, दो मैगी, एक दूध"), ("utt_Tanglish.wav", "ta", "அக்கா, ரெண்டு மேகி, ஒரு பால்"),
                                  ("utt_English.wav", "en", "")]:
            f = ROOT / "benchmarks" / "audio" / wav
            if not f.exists():
                continue
            t = time.time()
            try:
                text = cloud.transcribe(name, m, str(f), lang, prompt)
            except Exception as e:
                text = f"error {e}"
            row = {"provider": name, "model": m, "audio": wav, "seconds": round(time.time() - t, 2), "heard": text[:120]}
            print("   STT", row, flush=True)
            summary["stt"].append(row)
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("wrote", OUT / "summary.json")
