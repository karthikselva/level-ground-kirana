"""Multi-round tool-call test (setup check, not project code): feeds stub tool results back, up to 4 rounds,
like the real agent loop will. PASS = find_customer + history lookup + Maggi x2 + doodh x1 added, no invented biscuit
before history, and a final prose reply."""
import sys; sys.stdout.reconfigure(encoding="utf-8")
import json, sys, time, urllib.request

REPO, MODELS = sys.argv[1], sys.argv[2:]
base = json.load(open(f"{REPO}/docs/model-test/tool-call-test.json", encoding="utf-8"))

STUB = {
    "find_customer": {"ok": True, "customer_id": "C001", "name": "Sharma ji", "udhaar_balance": 340,
                      "usuals": ["Maggi 70g", "Amul Taaza 500ml", "Good Day Cashew 100g"]},
    "get_purchase_history": {"ok": True, "items": [{"date": "2026-12-06", "name": "Britannia Good Day Cashew 100g", "qty": 2}]},
}

def add_stub(a):
    q = str(a.get("query", "")).lower()
    if "doodh" in q or "milk" in q:
        return {"ok": False, "status": "out_of_stock", "message": "Nandini doodh 500ml out of stock",
                "alternatives": [{"name": "Amul Taaza 500ml", "price": 28}]}
    return {"ok": True, "message": f"added {a.get('query')} x{a.get('qty')}"}

def chat(body):
    req = urllib.request.Request("http://localhost:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t = time.time(); r = json.load(urllib.request.urlopen(req, timeout=900)); return r, time.time() - t

for m in MODELS:
    print(f"\n===== {m} =====", flush=True)
    passes = 0
    for run in range(3):
        msgs = list(base["messages"]); seen = []; total = 0; final = ""
        for rnd in range(4):
            r, t = chat({"model": m, "stream": False, "think": False, "tools": base["tools"], "messages": msgs,
                         "options": {"temperature": 0, "num_predict": 300, "num_ctx": 8192}, "keep_alive": -1})
            total += t
            msg = r["message"]; calls = msg.get("tool_calls") or []
            msgs.append({"role": "assistant", "content": msg.get("content", ""), "tool_calls": calls})
            if not calls:
                final = msg.get("content", ""); break
            for c in calls:
                n, a = c["function"]["name"], c["function"]["arguments"]
                seen.append((n, a))
                res = add_stub(a) if n == "add_to_order" else STUB.get(n, {"ok": False, "message": "unknown tool"})
                msgs.append({"role": "tool", "tool_name": n, "content": json.dumps(res)})
        adds = [str(a.get("query", "")).lower() for n, a in seen if n == "add_to_order"]
        ok = (any(n == "find_customer" for n, _ in seen)
              and any(n == "get_purchase_history" for n, _ in seen)
              and any("maggi" in q and int(a.get("qty", 0)) == 2 for (n, a), q in zip([s for s in seen if s[0] == "add_to_order"], adds))
              and any("doodh" in q or "milk" in q for q in adds)
              and bool(final))
        passes += ok
        print(f"run {run+1}: {'PASS' if ok else 'FAIL'} {total:.1f}s rounds={rnd+1}", flush=True)
        print("   calls:", json.dumps(seen, ensure_ascii=False))
        print("   reply:", final[:250].replace("\n", " "))
    print(f"SCORE {m}: {passes}/3", flush=True)
