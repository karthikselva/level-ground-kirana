"""Runs TONIGHT.md Test A (Hinglish JSON) once and Test B (tool calls) 3x per model; prints a scorecard row."""
import sys; sys.stdout.reconfigure(encoding="utf-8")
import json, sys, time, urllib.request

REPO = sys.argv[1]
MODELS = sys.argv[2:]
URL = "http://localhost:11434/api/chat"
base = json.load(open(f"{REPO}/docs/model-test/tool-call-test.json", encoding="utf-8"))

def chat(body):
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    t = time.time()
    r = json.load(urllib.request.urlopen(req, timeout=900))
    return r, time.time() - t

def judge(calls):
    names = [c["function"]["name"] for c in calls]
    args = [c["function"]["arguments"] for c in calls]
    fc = any(n == "find_customer" and "sharma" in json.dumps(a).lower() for n, a in zip(names, args))
    mag = any(n == "add_to_order" and "maggi" in str(a.get("query", "")).lower() and int(a.get("qty", 0)) == 2 for n, a in zip(names, args))
    doodh = [a.get("query", "") for n, a in zip(names, args) if n == "add_to_order" and any(w in str(a.get("query", "")).lower() for w in ("doodh", "milk"))]
    hist = any(n == "get_purchase_history" for n in names)
    invented = any(n == "add_to_order" and any(b in str(a.get("query", "")).lower() for b in ("parle", "good day", "britannia", "oreo", "bourbon")) for n, a in zip(names, args))
    ok = fc and mag and bool(doodh) and hist and not invented
    return ok, f"find={fc} maggi2={mag} doodh={doodh} history={hist} invented={invented}"

TEST_A = ('You are a kirana shop assistant. Customer says: "Bhaiya, main Sharma ji. 2 Maggi, ek doodh, aur woh wala '
          'biscuit jo pichli baar liya tha." Return JSON only: the customer name, and a list of items with quantity, '
          'where each item is the words the customer used. Mark any item that needs the customer\'s past purchase history to work out.')

for m in MODELS:
    print(f"\n===== {m} =====", flush=True)
    a, ta = chat({"model": m, "stream": False, "think": False, "options": {"temperature": 0, "num_predict": 400},
                  "messages": [{"role": "user", "content": TEST_A}]})
    rate = a.get("eval_count", 0) / max(a.get("eval_duration", 1) / 1e9, 1e-9)
    print(f"Test A ({ta:.1f}s, eval {rate:.1f} tok/s, prompt {a.get("prompt_eval_count",0)} tok in {a.get("prompt_eval_duration",0)/1e9:.1f}s, done={a.get("done_reason")}):\n{a['message']['content'][:500]}", flush=True)
    passes = 0
    for i in range(3):
        r, t = chat(dict(base, model=m, options={"temperature": 0, "num_predict": 400}))
        calls = r["message"].get("tool_calls") or []
        ok, why = judge(calls)
        passes += ok
        print(f"Test B run {i+1}: {'PASS' if ok else 'FAIL'} {t:.1f}s calls={len(calls)} {why}", flush=True)
        print("   calls:", json.dumps([[c["function"]["name"], c["function"]["arguments"]] for c in calls], ensure_ascii=False))
        if not calls:
            print("   prose:", r["message"].get("content", "")[:200])
    print(f"SCORE {m}: Test B {passes}/3, eval {rate:.1f} tok/s", flush=True)
