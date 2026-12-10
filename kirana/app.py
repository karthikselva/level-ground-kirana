"""Gradio UI: customer call (text or push-to-talk, spoken replies), shopkeeper, developer mode (flow diagram + raw MCP log),
settings (live stack switching + benchmarks), architecture."""
import asyncio, json, os, queue, sys, threading, time, uuid
from pathlib import Path

import gradio as gr
import numpy as np
import psutil
import qrcode

from . import cloud, db, devview, speech, stack, testsui as TESTS
from .agent import Agent, CONFIG

ROOT_DIR = Path(__file__).resolve().parent.parent

LANGS = ["Hinglish", "Tanglish", "Hindi", "Tamil", "English"]
GREET = {"Hinglish": "Haan ji, boliye!", "Tanglish": "Vanakkam, sollunga!", "Hindi": "हाँ जी, बोलिए!",
         "Tamil": "வணக்கம், சொல்லுங்க!", "English": "Hello, Lakshmi Akka Store!"}
VOICE = os.environ.get("KIRANA_VOICE", "1") == "1"


class Runner:
    """Owns the agent and its event loop on one background thread (MCP stdio sessions must stay on one loop)."""
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.agent = Agent()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        asyncio.run_coroutine_threadsafe(self.agent.start(), self.loop).result(timeout=180)

    def stream(self, sid, role, text, lang):
        q: queue.Queue = queue.Queue()

        async def go():
            try:
                async for kind, data in self.agent.run_turn(sid, role, text, lang):
                    q.put((kind, data))
            except Exception as e:  # never kill the UI
                q.put(("done", {"reply": f"(error: {e})", "speak": "", "events": [], "bill": None, "reorder": None, "seconds": 0, "tools": []}))
            q.put(None)
        asyncio.run_coroutine_threadsafe(go(), self.loop)
        while (item := q.get()) is not None:
            yield item


RUN: Runner | None = None


# ---------------- rendering helpers ----------------
def trace_md(events, thinking=None):
    rows = []
    for e in events:
        if e["type"] == "llm":
            rows.append(f"🧠 `{e['name']}` round {e['args'].get('round', '')} → {e['result']} · {e['ms']} ms")
        elif e["type"] == "compose":
            rows.append(f"✍️ composer → {e['result'][:90]}")
        else:
            by = " *(host)*" if e.get("by") == "host" else ""
            args = {k: v for k, v in (e.get("args") or {}).items() if k != "by"}
            a = json.dumps(args, ensure_ascii=False)
            rows.append(f"🔧 **{e['server']}.{e['name']}**{by} `{a[:90] + ('…' if len(a) > 90 else '')}`  \n&nbsp;&nbsp;&nbsp;→ {e['result'][:160]} · {e['ms']} ms")
    if thinking is not None:
        rows.append(f"🧠 thinking… {thinking:.0f} s")
    return "\n\n".join(rows) or "_No tool calls yet._"


def bill_md(bill):
    if not bill:
        return "_No bill yet._"
    lines = "\n".join(f"| {l['name']} | {l['qty']:g} | ₹{l['line_total']} |" for l in bill["lines"])
    ud = f"\n\n**Udhaar:** ₹{bill['udhaar_before']} → ₹{bill['udhaar_after']}" if bill["payment_mode"] == "udhaar" else ""
    return (f"### 🧾 {bill['order_id']} · {bill.get('customer') or 'walk-in'}\n| Item | Qty | ₹ |\n|---|---|---|\n{lines}\n"
            f"| **Total** | | **₹{bill['total']}** |\n\n**Payment:** {bill['payment_mode'].upper()}{ud}\n\n"
            f"Receipt (filesystem MCP): `{Path(bill.get('receipt_path', '')).name}`")


def seed_turn():
    """The startup / Reset seeding as a pseudo-turn for the developer views (real MCP calls to the Sheets server)."""
    from . import sheets
    if not sheets.LAST_WIRE:
        return None
    evs = [{"type": "tool", "server": "google-sheets", "name": w["tool"], "args": w["arguments"], "by": "host",
            "result": f"{w['rows']} rows", "ms": w.get("ms", 0), "wire": w.get("wire", []),
            "detail": {"tools_exposed_by_server": sheets.LAST_TOOLS}} for w in sheets.LAST_WIRE]
    evs.append({"type": "seed", "name": "seed", "args": {}, "result": " · ".join(f"{w['arguments']['sheet']} {w['rows']}" for w in sheets.LAST_WIRE),
                "ms": 0})
    return {"user": "(start / Reset) load the shop from the Google Sheet", "events": evs, "typed": False}


def dev_views(turns):
    st = seed_turn()
    if not turns and st:
        turns = [st]
    elif st:
        turns = [st] + list(turns)
    last = turns[-1] if turns else {"user": "", "events": [], "typed": True}
    return (devview.flow_svg(last["events"], last["user"], last.get("typed", True), CONFIG["llm_model"]),
            devview.event_log_html(turns))


# ---------------- customer ----------------
def shelf_md():
    """Side panel: items Zepto also sells (same pack) with our price vs Zepto's, and what's out of stock."""
    import csv
    from . import db
    from .servers.orders import QC_FILE
    qc = {r["sku"]: float(r["qc_price"]) for r in csv.DictReader(open(QC_FILE, encoding="utf-8"))} if QC_FILE.exists() else {}
    from .servers.inventory import alternatives
    conn = db.connect()
    sold = {r["sku"]: r["n"] for r in conn.execute("SELECT sku, COUNT(*) n FROM order_items GROUP BY sku")}
    asked = {r["sku"]: r["n"] for r in conn.execute("SELECT sku, COUNT(*) n FROM stockout_demand GROUP BY sku")}
    rows = list(conn.execute("SELECT sku, name, unit_price, stock FROM products ORDER BY name"))
    instock = sorted((r for r in rows if r["stock"] > 0 and r["sku"] in qc), key=lambda r: (-sold.get(r["sku"], 0), r["name"]))[:20]
    nl = chr(10)
    a = ["| Item | Ours | Zepto | Stock |", "|---|---:|---:|---|"]
    for r in sorted(instock, key=lambda r: r["name"]):
        st = f"⚠️ {r['stock']}" if r["stock"] <= 3 else f"✅ {r['stock']}"
        a.append(f"| {r['name']} | ₹{r['unit_price']:g} | ₹{qc[r['sku']]:g} | {st} |")
    b = ["| Unavailable | Try instead | Asked |", "|---|---|---:|"]
    for r in sorted((r for r in rows if r["stock"] <= 0), key=lambda r: (-asked.get(r["sku"], 0), r["name"])):
        alt = alternatives(conn, r["sku"])
        b.append(f"| {r['name']} | {alt[0]['name'] if alt else '-'} | {asked.get(r['sku'], 0)}× |")
    md_in = f"**✅ In stock: our price vs Zepto ({len(instock)})**" + nl * 2 + nl.join(a)
    md_in += nl * 2 + "_Same brand, same pack. Zepto adds ₹30 below ₹99; we charge no fees._"
    md_out = f"**❌ Out of stock ({len(b) - 2}) · restock priority = times asked**" + nl * 2 + nl.join(b)
    return md_in, md_out


ANON = "📵 Unknown caller · not in database · number withheld"


def caller_choices():
    """Caller-ID list: every customer with membership and phone, plus an unknown caller."""
    from . import db
    c = db.connect()
    out = [(ANON, "")]
    for r in c.execute("SELECT customer_id, name, phone, subscribed FROM customers ORDER BY subscribed DESC, name"):
        tag = "⭐ Subscribed" if r["subscribed"] else "Not subscribed"
        ph = str(r["phone"] or "")
        ph = f"+{ph[:2]} {ph[2:7]} {ph[7:]}" if len(ph) == 12 else ph
        out.append((f"{r['name']} · {tag} · {ph}", r["customer_id"]))
    return out


def new_call(lang, caller=""):
    sid = "call-" + uuid.uuid4().hex[:8]
    RUN.agent.new_session(sid, "customer", lang)
    greet = GREET[lang]
    if caller:
        from . import db
        r = db.connect().execute("SELECT name, phone, subscribed FROM customers WHERE customer_id=?", (caller,)).fetchone()
        if r:
            RUN.agent.sessions[sid]["caller_phone"] = str(r["phone"])
            greet = f"📞 Caller ID: {r['name']}{' ⭐ member' if r['subscribed'] else ''}. " + greet
    f, l = dev_views([])
    return sid, [{"role": "assistant", "content": greet}], [], [], "_No tool calls yet._", "_No bill yet._", "", f, l


def voice_html(sr, audio) -> str:
    """The spoken reply as a plain <audio autoplay> element (Gradio's Audio autoplay doesn't fire reliably on streamed updates)."""
    import base64, io
    import soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, np.clip(np.asarray(audio, dtype="float32"), -1, 1), int(sr), format="WAV", subtype="PCM_16")
    b64 = base64.b64encode(buf.getvalue()).decode()
    return (f'<audio autoplay controls style="width:100%" src="data:audio/wav;base64,{b64}"></audio>'
            f'<script>document.currentScript && document.currentScript.previousElementSibling.play().catch(()=>{{}})</script>')


def customer_turn(text, audio, lang, mute, sid, chat, events, turns):
    chat, events, turns = list(chat or []), list(events or []), list(turns or [])
    turn_events, heard = [], ""
    if audio and not (text or "").strip():
        try:
            heard, secs = speech.transcribe(audio, lang)
            ev = {"type": "tool", "server": "speech", "name": f"whisper-{speech.SIZE_BY_LANG[speech.STT_LANG[lang]]}",
                  "args": {"lang": lang, "script_prompt": True}, "result": heard, "ms": int(secs * 1000)}
        except Exception as e:
            ev = {"type": "tool", "server": "speech", "name": "whisper", "args": {}, "result": f"error {e}", "ms": 0}
        events.append(ev); turn_events.append(ev)
    text = (text or "").strip() or heard
    K = gr.update()
    if not text:
        yield (chat, events, turns, trace_md(events), K, "", "", None, K, K)
        return
    chat.append({"role": "user", "content": text + (" 🎤" if heard else "")})
    turns.append({"user": text, "events": turn_events, "typed": not heard})
    t0 = time.time()
    f, l = dev_views(turns)
    yield (chat, events, turns, trace_md(events, 0), K, "", "", None, f, l)   # clears the textbox once
    for kind, data in RUN.stream(sid, "customer", text, lang):
        if kind in ("event", "thinking"):
            if kind == "event":
                events.append(data); turn_events.append(data)
            f, l = dev_views(turns) if kind == "event" else (K, K)
            yield (chat, events, turns, trace_md(events, time.time() - t0), K, K, K, K, f, l)
        elif kind == "done":
            chat.append({"role": "assistant", "content": f"{data['reply']}  \n<sub>⏱ {data['seconds']} s · {CONFIG['llm_model']}</sub>"})
            bill = data.get("bill")
            f, l = dev_views(turns)
            yield (chat, events, turns, trace_md(events), bill_md(bill) if bill else K, "", K, K, f, l)
            if VOICE and not mute and data.get("speak"):
                try:
                    sr, audio_out, secs = speech.tts(data["speak"], lang)
                    code = speech.STT_LANG[lang]
                    ev = {"type": "tool", "server": "speech", "name": "tts", "args": {"lang": lang, "engine": speech.TTS_ENGINE[code]},
                          "result": data["speak"], "ms": int(secs * 1000)}
                    events.append(ev); turn_events.append(ev)
                    f, l = dev_views(turns)
                    yield (chat, events, turns, trace_md(events), K, voice_html(sr, audio_out), K, K, f, l)
                except Exception as e:
                    ev = {"type": "tool", "server": "speech", "name": "tts", "args": {}, "result": f"error {e}", "ms": 0}
                    events.append(ev); turn_events.append(ev)
                    yield (chat, events, turns, trace_md(events), K, "", K, K, *dev_views(turns))


# ---------------- shopkeeper ----------------
def shop_turn(text, sid, chat, events, turns, lang="Hinglish"):
    chat, events, turns = list(chat or []), list(events or []), list(turns or [])
    K = gr.update()
    if not (text or "").strip():
        yield chat, events, turns, trace_md(events), None, "", K, K
        return
    chat.append({"role": "user", "content": text})
    turns.append({"user": text, "events": [], "typed": True})
    t0 = time.time()
    for kind, data in RUN.stream(sid, "shopkeeper", text, lang or "Hinglish"):
        if kind == "event":
            events.append(data); turns[-1]["events"].append(data)
            yield (chat, events, turns, trace_md(events, time.time() - t0), None, "", *dev_views(turns))
        elif kind == "done":
            chat.append({"role": "assistant", "content": data["reply"]})
            qr, link = None, ""
            # the reorder draft is in the reply text; no WhatsApp link or QR
            yield (chat, events, turns, trace_md(events), qr, link, *dev_views(turns))


def data_tables():
    c = db.connect()
    inv = [[r["sku"], r["name"], r["category"], r["pack"], r["unit_price"], r["stock"], r["reorder_level"],
            "OUT" if r["stock"] <= 0 else ("LOW" if r["stock"] <= r["reorder_level"] else "ok"), r["supplier_id"], r["aliases"]]
           for r in c.execute("SELECT * FROM products ORDER BY category, name")]
    cus = [[r["customer_id"], r["name"], "yes" if r["subscribed"] else "no", r["language"], r["phone"],
            r["credit_limit"] if r["credit_limit"] is not None else "no udhaar", r["udhaar_balance"], r["aliases"], r["notes"]]
           for r in c.execute("SELECT * FROM customers ORDER BY customer_id")]
    ords = [[r["order_id"], r["created_at"][:16].replace("T", " "), r["name"] or "walk-in", r["payment_mode"], r["total"], r["items"]]
            for r in c.execute("SELECT o.order_id, o.created_at, c.name, o.payment_mode, o.total, "
                               "GROUP_CONCAT(oi.qty || ' x ' || p.name, '; ') AS items FROM orders o "
                               "LEFT JOIN customers c ON c.customer_id=o.customer_id JOIN order_items oi ON oi.order_id=o.order_id "
                               "JOIN products p ON p.sku=oi.sku GROUP BY o.order_id ORDER BY o.created_at DESC")]
    sup = [[r["supplier_id"], r["name"], r["contact_person"], r["phone"], r["language"], r["delivery_days"], r["min_order_value"]]
           for r in c.execute("SELECT * FROM suppliers")]
    miss = [[r["date"], r["query"], r["customer_id"] or "-"] for r in c.execute("SELECT * FROM missed_demand ORDER BY date DESC, id DESC")]
    from . import sheets
    if sheets.LAST_WIRE:
        src = ("**Seeded through the Google Sheets MCP server** (`mcp-google-sheets`, read-only tools): " +
               " · ".join(f"`get_sheet_data(sheet=\"{w['arguments']['sheet']}\")` → {w['rows']} rows" for w in sheets.LAST_WIRE) +
               (f"  \n[Open the sheet](https://docs.google.com/spreadsheets/d/{db.SHEET_ID})" if db.SHEET_ID else ""))
    else:
        src = "Seeded from **local files** in `data/` (set KIRANA_SHEETS_MCP=1 + KIRANA_SHEET_ID to use the Google Sheet)."
    return inv, cus, ords, sup, miss, src


def seed_source():
    from . import sheets
    if sheets.LAST_WIRE:
        return ("🗄 **Shop data:** loaded through the **Google Sheets MCP server** (`mcp-google-sheets`, read-only): " +
                " · ".join(f"{w['arguments']['sheet']} {w['rows']} rows" for w in sheets.LAST_WIRE) +
                (f" · [open the sheet](https://docs.google.com/spreadsheets/d/{db.SHEET_ID})" if db.SHEET_ID else "") + ". Edit it, then Reset demo data.")
    return "🗄 **Shop data:** local files in `data/` (Google Sheet not configured)."


# ---------------- connections (Settings > Connections) ----------------
def zepto_status():
    from . import zepto
    st = zepto.status()
    msg = zepto.LOGIN_STATE.get("message", "")
    return (f"**Zepto MCP:** {st}" + (f"  \n{msg}" if msg else "") +
            f"  \nToken file: `{zepto.STORE}` (outside the repo). Uses only: {', '.join(sorted(zepto.READ_ONLY))}. "
            "Cart, orders, payments, addresses and profile tools are never called.")


def zepto_connect():
    from . import zepto
    zepto.connect_in_background()
    return zepto_status()


def zepto_paste(url):
    from . import zepto
    ok = zepto.submit_redirect_url(url or "")
    return ("Code received, finishing login… press Refresh in a few seconds." if ok else "That URL has no code=… in it.") + "  \n" + zepto_status()


def zepto_disconnect():
    from . import zepto
    zepto.disconnect()
    return zepto_status()


def zepto_test(q):
    from . import zepto
    if not zepto.logged_in():
        return "Connect Zepto first."
    try:
        r = asyncio.run(zepto.search(q or "maggi masala 70g"))
    except BaseException as e:
        while getattr(e, "exceptions", None):
            e = e.exceptions[0]
        return f"⚠ {e}"
    items = zepto.parse_results(r.get("text", ""))
    return f"Store `{r.get('store')}` near the shop · {len(items)} results:\n" + "\n".join(f"- {i['name'][:70]} · **₹{i['price']:g}** · {i['pack']}" for i in items[:8])


def zepto_live(on):
    CONFIG["zepto_live"] = bool(on)
    return "Live Zepto prices on bills: **on** (adds ≈3-5 s after a bill)." if on else "Live Zepto prices on bills: off (uses the 10 Dec price snapshot)."


def sheets_status():
    from . import sheets
    key = os.environ.get("SERVICE_ACCOUNT_PATH", "")
    return (f"**Google Sheets MCP:** {'on' if os.environ.get('KIRANA_SHEETS_MCP') == '1' else 'off'} · sheet `{db.SHEET_ID or 'not set'}` · "
            f"service-account key {'found' if key and Path(key).exists() else 'not found'} (path only, never shown)  \n" + seed_source())


def keys_table():
    cloud.load_env()
    return [[n, "yes" if cloud.keys(n) else "no", len(cloud.keys(n)), p["free"]] for n, p in cloud.PROVIDERS.items()]


def save_key(provider, key):
    """Appends the key to the git-ignored .env (as KEY, KEY_2, ...) and loads it. The key is never displayed again."""
    key = (key or "").strip()
    if provider not in cloud.PROVIDERS or len(key) < 10:
        return "Pick a provider and paste a key.", keys_table(), ""
    env = ROOT_DIR / ".env"
    base = cloud.PROVIDERS[provider]["key"]
    n = len(cloud.keys(provider))
    name = base if n == 0 else f"{base}_{n + 1}"
    with open(env, "a", encoding="utf-8") as f:
        f.write(f"\n{name}={key}\n")
    os.environ[name] = key
    return f"Saved as `{name}` in `.env` (git-ignored).", keys_table(), ""


def reset_demo():
    db.reset()
    return "✅ Demo data reset."


# ---------------- settings ----------------
def proc_ram():
    me = psutil.Process()
    rows = [["app (UI + agent + whisper/TTS models)", round(me.memory_info().rss / 1e6)]]
    for c in me.children(recursive=True):
        try:
            cmd = " ".join(c.cmdline())[-60:]
            rows.append([f"child: {cmd}", round(c.memory_info().rss / 1e6)])
        except Exception:
            pass
    for m in stack.ollama_ps():
        rows.append([f"ollama: {m['model']}", round(m["ram_gb"] * 1000)])
    vm = psutil.virtual_memory()
    rows.append(["system: used / total", f"{round(vm.used / 1e9, 1)} / {round(vm.total / 1e9, 1)} GB"])
    rows.append(["CPU load now", f"{psutil.cpu_percent(interval=0.3)} % of {psutil.cpu_count()} threads"])
    return rows


def config_json():
    return json.dumps({"agent": CONFIG | {"llm_api_key": "***" if CONFIG["llm_api_key"] not in ("", "none") else CONFIG["llm_api_key"]},
                       "whisper_by_lang": speech.SIZE_BY_LANG, "tts_engine": speech.TTS_ENGINE, "kokoro_voice": speech.KOKORO_VOICE,
                       "piper_voice": speech.PIPER_SELECTED, "stt_cloud": speech.STT_CLOUD or "off"},
                      ensure_ascii=False, indent=1)


def cloud_models(provider):
    if provider not in cloud.PROVIDERS:
        return gr.update(choices=stack.ollama_models()), "Local models from Ollama."
    if provider not in cloud.configured():
        return gr.update(), f"⚠ No {cloud.PROVIDERS[provider]['key']} in .env: add it (see .env.example) and restart."
    try:
        ms = cloud.chat_models(provider)
        return gr.update(choices=ms, value=ms[0] if ms else None), f"{len(ms)} open-weights chat models on {provider} ({cloud.PROVIDERS[provider]['free']})."
    except Exception as e:
        return gr.update(), f"⚠ Could not list {provider} models: {e}"


def apply_settings(provider, backend, model, base_url, api_key, rounds, num_ctx, grounding, early, w_hi, w_ta, w_en, t_hi, t_ta, t_en, k_hi, k_en,
                   p_hi, p_ta, p_en):
    if provider in cloud.PROVIDERS:      # cloud preset: OpenAI-compatible endpoint + key from .env (never typed in the UI)
        cloud.load_env()
        backend, base_url = "openai", cloud.PROVIDERS[provider]["base_url"]
        api_key = os.environ.get(cloud.PROVIDERS[provider]["key"], "")
    CONFIG.update({"llm_backend": backend, "llm_model": model, "llm_base_url": base_url or "", "max_rounds": int(rounds),
                   "num_ctx": int(num_ctx), "grounding": bool(grounding), "early_stop": bool(early)})
    if api_key:
        CONFIG["llm_api_key"] = api_key
    speech.SIZE_BY_LANG.update({"hi": w_hi, "ta": w_ta, "en": w_en})
    speech.TTS_ENGINE.update({"hi": t_hi, "ta": t_ta, "en": t_en})
    speech.KOKORO_VOICE.update({"hi": k_hi, "en": k_en})
    speech.PIPER_SELECTED.update({"hi": p_hi, "ta": p_ta, "en": p_en})
    note = ""
    if backend == "ollama":
        try:
            import ollama
            t = time.time()
            ollama.Client(host=CONFIG["ollama_host"]).chat(model=model, messages=[{"role": "user", "content": "hi"}], keep_alive=-1,
                                                           options={"num_predict": 1})
            note = f"✅ Applied. {model} loaded/warmed in {time.time() - t:.1f} s."
        except Exception as e:
            note = f"⚠ Applied, but warming {model} failed: {e}"
    else:
        note = "✅ Applied (OpenAI-compatible backend; not warmed)."
    return note, config_json(), proc_ram()


MODES = ["🏠 Pure local (offline)", "☁️ Free cloud (open models, local fallback)"]


def live_settings():
    """Current settings for the Settings widgets (called on every page load, so a refresh never shows stale defaults)."""
    cloud_on = CONFIG["llm_backend"] != "ollama"
    prov = next((n for n, p in cloud.PROVIDERS.items() if CONFIG["llm_base_url"].startswith(p["base_url"])), "local (Ollama)") if cloud_on else "local (Ollama)"
    return (MODES[1] if cloud_on else MODES[0], prov, CONFIG["llm_backend"], CONFIG["llm_model"], CONFIG["llm_base_url"],
            CONFIG["max_rounds"], CONFIG["num_ctx"], CONFIG["grounding"], CONFIG["early_stop"],
            speech.SIZE_BY_LANG["hi"], speech.SIZE_BY_LANG["ta"], speech.SIZE_BY_LANG["en"],
            speech.TTS_ENGINE["hi"], speech.TTS_ENGINE["ta"], speech.TTS_ENGINE["en"],
            speech.KOKORO_VOICE["hi"], speech.KOKORO_VOICE["en"],
            speech.PIPER_SELECTED["hi"], speech.PIPER_SELECTED["ta"], speech.PIPER_SELECTED["en"])


def set_mode(mode):
    """One switch for the whole stack. Cloud = best available free open-weights model, then other providers, then local."""
    if mode == MODES[0]:
        CONFIG.update({"llm_backend": "ollama", "llm_model": os.environ.get("LOCAL_MODEL", "qwen3:1.7b"), "llm_base_url": "",
                       "llm_api_key": "none", "llm_fallbacks": ""})
        speech.STT_CLOUD = ""
        note = "🏠 **Pure local**: Qwen3 1.7B on this laptop, local Whisper. Nothing leaves the machine."
    else:
        prefs = {"groq": ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"], "cerebras": ["gpt-oss-120b", "qwen-3-32b"],
                 "openrouter": []}
        chain = []
        for prov in cloud.configured():
            try:
                avail = cloud.chat_models(prov)
            except Exception:
                continue
            chain += [f"{prov}:{m}" for m in prefs.get(prov, []) if m in avail] or [f"{prov}:{m}" for m in avail[:1]]
        if not chain:
            return set_mode(MODES[0])[0].replace("🏠 **Pure local**", "⚠ No cloud keys in .env, staying **pure local**"), config_json()
        first = cloud.chain(chain[0])[0]
        CONFIG.update({"llm_backend": "openai", "llm_model": first["model"], "llm_base_url": first["base_url"], "llm_api_key": first["api_key"],
                       "llm_fallbacks": ",".join(chain[1:] + ["local:qwen3:1.7b"])})
        speech.STT_CLOUD = "groq:whisper-large-v3-turbo" if "groq" in cloud.configured() else ""
        note = (f"☁️ **Free cloud**: LLM `{chain[0]}`; if it is rate-limited or down → " + " → ".join(f"`{c}`" for c in chain[1:] + ["local:qwen3:1.7b"]) +
                (f". Speech: `{speech.STT_CLOUD}` → local Whisper." if speech.STT_CLOUD else ". Speech: local Whisper.") +
                " ⚠ Hosted services are a grey area under the hackathon rules; keep the judged demo local.")
    return note, config_json()


def arch_html():
    """Architecture diagram with the CURRENT settings written into the boxes (redrawn on tab open / settings change)."""
    from . import sheets, zepto
    cloud_on = CONFIG["llm_backend"] != "ollama"
    devview.SUBS.update({
        "llm": (f"☁ {CONFIG['llm_model']}" if cloud_on else f"local {CONFIG['llm_model']}") + (" + fallbacks" if CONFIG["llm_fallbacks"] else ""),
        "stt": ("☁ " + speech.STT_CLOUD.split(":", 1)[1] if speech.STT_CLOUD else
                f"whisper hi:{speech.SIZE_BY_LANG['hi']} ta:{speech.SIZE_BY_LANG['ta']} en:{speech.SIZE_BY_LANG['en']}"),
        "tts": f"hi:{speech.TTS_ENGINE['hi']} ta:{speech.TTS_ENGINE['ta']} en:{speech.TTS_ENGINE['en']}",
        "host": "guardrails ON" if CONFIG["grounding"] else "guardrails OFF",
        "google-sheets": "ON · read-only" if sheets.LAST_WIRE else "off (local files)",
        "zepto": ("ON · live prices" if CONFIG.get("zepto_live") else "off (price snapshot)") + ("" if zepto.logged_in() else " · not connected"),
    })
    mode = "☁️ Free cloud (open models)" if cloud_on else "🏠 Pure local"
    return f"<p style='margin:4px 0'><b>Current mode:</b> {mode} · LLM <code>{CONFIG['llm_model']}</code></p>" + devview.architecture_svg(CONFIG["llm_model"])


def layer_rows():
    return [[l["layer"], l["component"], l["license"], l["runs"], l["notes"]] for l in stack.LAYERS]


def bench_md_header():
    q, h, about, hosted_about = stack.llm_quick_rows()
    return about, hosted_about


ARCH_MD = """
**How a turn flows** (numbers match the diagram):

1. **Voice (optional):** push-to-talk audio → **faster-whisper** with the language pinned from the toggle and a script prompt
   (Hindi → `small`, Tamil/English → `base`). Typed text skips this.
2. **Agent host** (`kirana/agent.py`) builds the prompt: a short system prompt, the last few turns, and the **role's tool schemas**
   (customer or shopkeeper) fetched from the MCP servers with `tools/list`. `session_id` / `customer_id` are **hidden from the model**.
3. **LLM** (Ollama, open weights, CPU) returns **tool calls**.
4. The host executes each call over **MCP stdio JSON-RPC** (`tools/call`) on our 4 servers, **injecting** the hidden ids.
   **Guardrails:** item quantities and payment mode are checked against the customer's own words; an accepted alternative is added;
   billing needs an explicit payment word. Every host-made call is labelled *host* in the trace.
5. **Servers** read/write one SQLite DB (WAL, one transaction per `place_order`).
6. After a bill, the host calls the existing **filesystem MCP server** (`write_file`) to save `bills/ORD-xxxx.txt`.
7. The **reply composer** turns tool results into the customer's language (Hinglish / Tanglish romanised, Hindi in Devanagari,
   Tamil in Tamil script, English). The LLM never invents prices or totals.
8. **TTS** speaks a short line in a script the voice can pronounce: Kokoro (Hindi), Piper (Tamil, English).

Toggle **Developer mode** (top) to see the same diagram drawn for your last turn, and the raw MCP JSON-RPC for every call.
"""


def build():
    css = ".gradio-container{max-width:1400px!important}"
    with gr.Blocks(title="Lakshmi Akka Store", css=css) as demo:
        with gr.Row():
            gr.Markdown("## 🛒 Lakshmi Akka Store · your neighbourhood kirana, on call  \n"
                        "<sub>Local open model (Ollama) · 5 MCP servers (policy guardrail first) + filesystem, Google Sheets, Zepto MCP · Whisper STT · Kokoro/Piper TTS · Hinglish · Tanglish · Hindi · Tamil · English</sub>")
            dev = gr.Checkbox(label="🛠 Developer mode", value=False, scale=0, min_width=180)
        with gr.Tab("📞 Customer call"):
            sid = gr.State(); ev = gr.State([]); turns = gr.State([])
            with gr.Row():
                with gr.Column(scale=3):
                    lang = gr.Radio(LANGS, value="Hinglish", label="Language")
                    caller = gr.Dropdown(caller_choices(), value="", label="📞 Calling as (caller ID)")
                    chat = gr.Chatbot(height=460, label="📞 Calling Lakshmi Akka Store…")
                    txt = gr.Textbox(placeholder="Type like a customer… e.g. Didi, main Sharma ji. 2 Maggi, ek doodh…  (Enter to send, Shift+Enter for a new line)",
                                     lines=3, max_lines=6, show_label=False)
                    with gr.Row():
                        send = gr.Button("Send", variant="primary")
                        reset_chat = gr.Button("🔄 Reset chat")
                    mic = gr.Audio(sources=["microphone"], type="filepath", label="🎤 Push to talk (stop recording to send)")
                    with gr.Row():
                        mute = gr.Checkbox(label="🔇 Mute voice", value=False)
                        newc = gr.Button("New call")
                        rst = gr.Button("Reset demo data")
                    rst_out = gr.Markdown()
                    gr.Markdown("🔊 **Lakshmi Akka says** (plays automatically; press ▶ to replay)")
                    voice_out = gr.HTML("")
                    gr.Examples([["Didi, main Sharma ji. 2 Maggi, ek doodh, aur woh wala biscuit jo pichli baar liya tha."],
                                 ["Haan Amul chalega. Khaate mein likh do."],
                                 ["Akka, naan Lakshmi. Rendu Maggi, oru paal, apram pona thadava vaangina biscuit kudunga."],
                                 ["Seri, Amul paal ok. Kanakkula ezhudhunga."],
                                 ["दीदी, मैं शर्मा जी। दो मैगी, एक दूध, और वो वाला बिस्कुट जो पिछली बार लिया था।"],
                                 ["அக்கா, நான் லட்சுமி. ரெண்டு மேகி, ஒரு பால், அப்புறம் போன தடவை வாங்கின பிஸ்கட் குடுங்க."],
                                 ["Hi, this is Priya. Two Maggi and one milk please."], ["Amul Kool hai kya?"]], [txt], label="Demo lines")
                with gr.Column(scale=3):
                    _si, _so = shelf_md()
                    with gr.Tabs():
                        with gr.Tab("✅ In stock"):
                            shelf_in = gr.Markdown(_si, height=560)
                        with gr.Tab("❌ Out of stock"):
                            shelf_out = gr.Markdown(_so, height=560)
                        with gr.Tab("🔧 MCP calls"):
                            trace = gr.Markdown("_No tool calls yet._", height=420)
                            bill = gr.Markdown("_No bill yet._")
            with gr.Group(visible=False) as devbox:
                gr.Markdown("### 🛠 Developer mode: last turn")
                with gr.Tabs():
                    with gr.Tab("Flow (who handled what)"):
                        flow = gr.HTML(devview.flow_svg([], llm_name=CONFIG["llm_model"]))
                    with gr.Tab("Event log (raw MCP JSON-RPC)"):
                        log = gr.HTML(devview.event_log_html([]))
            outs = [chat, ev, turns, trace, bill, voice_out, txt, mic, flow, log]
            ins = [txt, mic, lang, mute, sid, chat, ev, turns]
            send.click(customer_turn, ins, outs).then(shelf_md, None, [shelf_in, shelf_out])
            txt.submit(customer_turn, ins, outs).then(shelf_md, None, [shelf_in, shelf_out])
            mic.stop_recording(customer_turn, ins, outs)
            nc_out = [sid, chat, ev, turns, trace, bill, voice_out, flow, log]
            newc.click(new_call, [lang, caller], nc_out)
            reset_chat.click(new_call, [lang, caller], nc_out)   # fresh session: empty cart, history and trace (caller ID kept)
            chat.clear(new_call, [lang, caller], nc_out)         # the chat's own trash icon also starts a fresh call
            caller.change(new_call, [lang, caller], nc_out).then(shelf_md, None, [shelf_in, shelf_out])
            lang.change(new_call, [lang, caller], nc_out)
            rst.click(reset_demo, [], [rst_out]).then(new_call, [lang, caller], nc_out).then(shelf_md, None, [shelf_in, shelf_out])
            demo.load(new_call, [lang], nc_out)

        with gr.Tab("🧑‍💼 Shopkeeper"):
            ssid = gr.State("shopkeeper"); sev = gr.State([]); sturns = gr.State([])
            with gr.Row():
                with gr.Column(scale=3):
                    slang = gr.Radio(LANGS, value="Hinglish", label="Language")
                    schat = gr.Chatbot(height=360, label="Back office")
                    stxt = gr.Textbox(placeholder="Kya kya khatam ho raha hai? Supplier ko message bana do.  (Enter to send)", lines=3, max_lines=6, show_label=False)
                    with gr.Row():
                        ssend = gr.Button("Send", variant="primary")
                        sreset = gr.Button("🔄 Reset chat")
                    gr.Examples([   # the same five jobs in every language: low stock → reorder, delivery, payment, today's sales
                        ["Kya kya khatam ho raha hai? Supplier ko message bana do."], ["24 Maggi aaye hain."], ["Sharma ji ne 300 diye."], ["Aaj ka hisaab batao."],
                        ["Enna enna theernju pochu? Supplier-ku message pannunga."], ["24 Maggi vandhuchu."], ["Lakshmi akka 100 kuduthaanga."], ["Inniku kanakku sollunga."],
                        ["क्या क्या खत्म हो रहा है? सप्लायर को मैसेज बना दो।"], ["24 मैगी आए हैं।"], ["शर्मा जी ने 300 दिए।"], ["आज का हिसाब बताओ।"],
                        ["என்ன என்ன தீர்ந்து போச்சு? சப்ளையருக்கு மெசேஜ் அனுப்புங்க."], ["24 மேகி வந்துச்சு."], ["லட்சுமி அக்கா 100 கொடுத்தாங்க."], ["இன்னைக்கு கணக்கு சொல்லுங்க."],
                        ["What's running low? Draft a message to the supplier."], ["24 Maggi arrived."], ["Sharma ji paid 300."], ["Show today's sales summary."],
                    ], [stxt], label="Demo lines (Hinglish · Tanglish · Hindi · Tamil · English)")
                with gr.Column(scale=2):
                    strace = gr.Markdown("_No tool calls yet._", height=520)
                    sqr = gr.State(None); slink = gr.State("")   # WhatsApp send removed from the UI
            with gr.Group(visible=False) as sdevbox:
                with gr.Tabs():
                    with gr.Tab("Flow"):
                        sflow = gr.HTML()
                    with gr.Tab("Event log (raw MCP)"):
                        slog = gr.HTML()
            souts = [schat, sev, sturns, strace, sqr, slink, sflow, slog]
            ssend.click(shop_turn, [stxt, ssid, schat, sev, sturns, slang], souts).then(lambda: "", None, stxt)
            stxt.submit(shop_turn, [stxt, ssid, schat, sev, sturns, slang], souts).then(lambda: "", None, stxt)
            sreset.click(lambda: ("shop-" + uuid.uuid4().hex[:6], [], [], [], "_No tool calls yet._", None, ""), None,
                         [ssid, schat, sev, sturns, strace, sqr, slink])

        with gr.Tab("🧰 Advanced"):
            with gr.Tabs():
                with gr.Tab("⚙️ Settings"):
                    with gr.Tabs():
                        with gr.Tab("Stack (switch any layer live)"):
                            mode = gr.Radio(MODES, value=MODES[0], label="Where the models run")
                            mode_note = gr.Markdown("🏠 **Pure local**: Qwen3 1.7B on this laptop, local Whisper. Nothing leaves the machine.")
                            gr.Markdown(seed_source())
                            gr.Markdown("Every layer of the running system. Change a setting and press **Apply**: the next turn uses it. "
                                        "Numbers come from the **Benchmarks** tab (measured on this i3 laptop).")
                            gr.Dataframe(layer_rows(), headers=["Layer", "Component", "Licence", "Runs as", "Notes"], wrap=True, interactive=False)
                            with gr.Row():
                                with gr.Column():
                                    gr.Markdown("#### 🧠 LLM")
                                    provider = gr.Radio(["local (Ollama)"] + list(cloud.PROVIDERS), value="local (Ollama)",
                                                        label="Where the LLM runs (cloud = free tier of an open-weights model; key from .env)")
                                    with gr.Row():
                                        list_btn = gr.Button("List models", size="sm")
                                        cloud_note = gr.Markdown()
                                    backend = gr.Radio(["ollama", "openai"], value=CONFIG["llm_backend"], label="Backend (openai = any OpenAI-compatible server)")
                                    models = stack.ollama_models()
                                    model = gr.Dropdown(models, value=CONFIG["llm_model"], allow_custom_value=True, label="Model")
                                    gr.Markdown("\n".join(f"- `{k}`: {v['disk_gb']} GB · {v['verdict']}" for k, v in stack.LLM_OPTIONS.items()))
                                    base_url = gr.Textbox(value=CONFIG["llm_base_url"], label="Base URL (openai backend only)")
                                    api_key = gr.Textbox(value="", type="password", label="API key (openai backend only; leave blank to keep)")
                                    rounds = gr.Slider(1, 6, value=CONFIG["max_rounds"], step=1, label="Max model rounds per turn")
                                    num_ctx = gr.Dropdown([4096, 8192, 16384], value=CONFIG["num_ctx"], label="Context window (num_ctx)")
                                    grounding = gr.Checkbox(value=CONFIG["grounding"], label="Host guardrails (ground calls in the customer's words)")
                                    early = gr.Checkbox(value=CONFIG["early_stop"], label="Host composes reply from tool results (saves a round)")
                                with gr.Column():
                                    gr.Markdown("#### 🎙 Speech-to-text (faster-whisper)")
                                    w_hi = gr.Dropdown(list(stack.STT_SIZES), value=speech.SIZE_BY_LANG["hi"], label="Hindi / Hinglish")
                                    w_ta = gr.Dropdown(list(stack.STT_SIZES), value=speech.SIZE_BY_LANG["ta"], label="Tamil / Tanglish")
                                    w_en = gr.Dropdown(list(stack.STT_SIZES), value=speech.SIZE_BY_LANG["en"], label="English")
                                    gr.Markdown("\n".join(f"- `{k}`: ~{v} MB" for k, v in stack.STT_SIZES.items()))
                                    gr.Markdown("#### 🔊 Text-to-speech")
                                    t_hi = gr.Radio(["kokoro", "piper"], value=speech.TTS_ENGINE["hi"], label="Hindi / Hinglish")
                                    t_ta = gr.Radio(["piper", "kokoro"], value=speech.TTS_ENGINE["ta"], label="Tamil / Tanglish")
                                    t_en = gr.Radio(["piper", "kokoro"], value=speech.TTS_ENGINE["en"], label="English")
                                    k_hi = gr.Dropdown(stack.KOKORO_VOICES["hi"], value=speech.KOKORO_VOICE["hi"], label="Kokoro Hindi voice")
                                    k_en = gr.Dropdown(stack.KOKORO_VOICES["en"], value=speech.KOKORO_VOICE["en"], label="Kokoro English voice")
                                    pv = lambda lg: [k for k, v in speech.PIPER_CHOICES.items() if v[0] == lg]
                                    p_hi = gr.Dropdown(pv("hi"), value=speech.PIPER_SELECTED["hi"], label="Piper Hindi voice")
                                    p_ta = gr.Dropdown(pv("ta"), value=speech.PIPER_SELECTED["ta"], label="Piper Tamil voice")
                                    p_en = gr.Dropdown(pv("en"), value=speech.PIPER_SELECTED["en"], label="Piper English voice")
                                    demo.load(live_settings, None, [mode, provider, backend, model, base_url, rounds, num_ctx, grounding, early,
                                                                    w_hi, w_ta, w_en, t_hi, t_ta, t_en, k_hi, k_en, p_hi, p_ta, p_en])
                                    gr.Markdown("\n".join(f"- **{lg}** {e}: {d}" for lg, opts in stack.TTS_OPTIONS.items() for e, d in opts.items()))
                            apply = gr.Button("Apply", variant="primary")
                            note = gr.Markdown()
                            with gr.Row():
                                cfg = gr.Code(config_json(), language="json", label="Active configuration")
                                with gr.Column():
                                    ram = gr.Dataframe(headers=["Process / model", "RAM (MB)"], label="Live RAM / CPU", interactive=False)
                                    refresh = gr.Button("Refresh RAM / CPU")
                            list_btn.click(cloud_models, [provider], [model, cloud_note])
                            mode.input(set_mode, [mode], [mode_note, cfg])
                            apply.click(apply_settings, [provider, backend, model, base_url, api_key, rounds, num_ctx, grounding, early,
                                                         w_hi, w_ta, w_en, t_hi, t_ta, t_en, k_hi, k_en, p_hi, p_ta, p_en], [note, cfg, ram])
                            refresh.click(proc_ram, [], [ram])
                        with gr.Tab("🔌 Connections"):
                            gr.Markdown("Everything outside this laptop, in one place. All optional: with nothing connected the shop runs fully local.")
                            gr.Markdown("### Zepto (read-only price check)")
                            z_status = gr.Markdown(zepto_status())
                            with gr.Row():
                                z_connect = gr.Button("Connect Zepto (opens browser: phone + OTP)", variant="primary")
                                z_refresh = gr.Button("Refresh status")
                                z_disc = gr.Button("Disconnect")
                            with gr.Row():
                                z_url = gr.Textbox(label="If the browser showed an error page after the OTP: paste its full address-bar URL here", scale=4)
                                z_url_btn = gr.Button("Finish login", scale=1)
                            with gr.Row():
                                z_q = gr.Textbox(value="maggi masala 70g", label="Test search", scale=3)
                                z_test = gr.Button("Search Zepto", scale=1)
                            z_res = gr.Markdown()
                            z_live = gr.Checkbox(value=CONFIG["zepto_live"], label="Use live Zepto prices in the 'you saved ₹X' line on bills")
                            z_live_note = gr.Markdown()
                            z_connect.click(zepto_connect, [], [z_status]); z_refresh.click(zepto_status, [], [z_status])
                            z_disc.click(zepto_disconnect, [], [z_status]); z_url_btn.click(zepto_paste, [z_url], [z_status])
                            z_test.click(zepto_test, [z_q], [z_res]); z_live.change(zepto_live, [z_live], [z_live_note])
                            gr.Markdown("### Google Sheets (shop data)")
                            gs_status = gr.Markdown(sheets_status())
                            gs_reload = gr.Button("Reload shop data from the sheet")
                            gs_reload.click(lambda: (reset_demo(), sheets_status())[1], [], [gs_status])
                            gr.Markdown("### Free cloud model keys (optional; open-weights models only)")
                            k_table = gr.Dataframe(keys_table(), headers=["Provider", "Configured", "Keys", "Free tier"], interactive=False)
                            with gr.Row():
                                k_prov = gr.Dropdown(list(cloud.PROVIDERS), label="Provider", scale=1)
                                k_val = gr.Textbox(type="password", label="API key (saved to .env, never shown again)", scale=3)
                                k_save = gr.Button("Save key", scale=1)
                            k_note = gr.Markdown()
                            k_save.click(save_key, [k_prov, k_val], [k_note, k_table, k_val])
                        with gr.Tab("Benchmarks (results)"):
                            q, h, about, hosted_about = stack.llm_quick_rows()
                            tts_rows, stt_rows = stack.voice_rows()
                            gr.Markdown("Machine: **Intel i3-8145U (2 cores / 4 threads), 32 GB RAM, no GPU, Windows 11**. Ollama 0.40, temperature 0.")
                            gr.Markdown("### 1 · Agent scenario suite (16 scenarios, real MCP servers, checks DB state)\n"
                                        "Hinglish/Tanglish/Hindi/Tamil/English main demos, cancel, over-limit udhaar, no-credit, missed demand, new customers, "
                                        "no-payment-no-order, 4 shopkeeper intents. *Grounding* = host guardrails on/off.")
                            agent_df = gr.Dataframe(stack.agent_bench_rows(), headers=["Model", "Grounding", "Run", "Passed", "Mean s/turn", "Max s/turn",
                                                                                     "Ollama RAM GB", "By language", "Failed scenarios"], wrap=True, interactive=False)
                            gr.Markdown(f"### 2 · LLM quick tests\n{about}")
                            gr.Dataframe(q, headers=["Model", "Disk GB", "Test A (Hinglish→JSON)", "A s", "eval tok/s", "Test B (single turn)", "Loop (4 rounds)", "Loop s", "Notes"],
                                         wrap=True, interactive=False)
                            gr.Markdown(f"### 3 · Free hosted models (Hermes / OpenCode)\n{hosted_about}")
                            gr.Dataframe(h, headers=["Model id", "Canonical", "Open weights", "Tools", "Hackathon rule"], wrap=True, interactive=False)
                            gr.Markdown("### 4 · Text-to-speech (synthesis speed + Whisper-small round-trip similarity to the input text)")
                            gr.Dataframe(tts_rows, headers=["Text", "Engine:voice", "Synth s", "Audio s", "RTF", "Round-trip %", "Heard back"], wrap=True, interactive=False)
                            gr.Markdown("### 5 · Speech-to-text (synthetic customer utterances; products recovered by the matcher)\n"
                                        "*Caveat: synthetic voices, not real callers. The Hinglish row used a Hindi voice reading Roman text, which is itself garbled.*")
                            gr.Dataframe(stt_rows, headers=["Utterance", "Whisper", "Script prompt", "STT s", "Audio s", "Output script", "Products found", "Heard"],
                                         wrap=True, interactive=False)
                            gr.Markdown("### 6 · Cloud: free tiers of open-weights models (same suite; `benchmarks/cloud_bench.py`)")
                            gr.Dataframe(stack.cloud_rows(), headers=["Provider", "Model", "Result", "Failed scenarios"], wrap=True, interactive=False)
                            gr.Markdown("### 7 · RAM per model (process RSS delta after load + one inference)")
                            ram_df = gr.Dataframe(stack.ram_rows(), headers=["Model", "RAM MB", "Load s", "Note"], interactive=False)
                            rb = gr.Button("Reload benchmark files")
                            rb.click(lambda: (stack.agent_bench_rows(), stack.ram_rows()), [], [agent_df, ram_df])

                with gr.Tab("🧪 Tests"):
                    gr.Markdown("Every test talks to the **real MCP servers** and is checked against the **database** (bills, udhaar, stock, prices, "
                                "member status, which tools ran), not just the wording. Runs use a separate test database: the live shop is untouched. "
                                "Hindi and Tamil lines show a romanised version and an English translation.")
                    with gr.Row():
                        t_models = gr.Dropdown(TESTS.model_choices(), value=["local:qwen3:1.7b"], multiselect=True, scale=4,
                                               label="Model(s) for ▶ Run buttons (pick several to compare)")
                        t_refresh = gr.Button("↻ Refresh results", scale=1)
                    with gr.Row():
                        t_all = gr.Button("▶ Run ALL tests on the first model (≈15 min)", scale=2)
                        t_all_status = gr.Markdown()
                    t_tick = gr.State(0)

                    @gr.render(inputs=[t_tick])
                    def _render_tests(_tick):
                        scs = TESTS.all_scenarios()
                        lat = TESTS._latest()
                        done = [s for s in scs if s[0] in lat]
                        gr.Markdown(f"**{len(scs)} tests** · latest local run: **{sum(lat[s[0]]['ok'] for s in done)}/{len(done)} pass**"
                                    + (f" · {len(scs) - len(done)} not run yet" if len(done) < len(scs) else ""))
                        for sc in scs:
                            with gr.Accordion(TESTS.label(sc), open=False):
                                gr.Markdown(TESTS.details_md(sc))
                                b = gr.Button("▶ Run / compare this test on the selected model(s)", size="sm")
                                out = gr.Markdown()
                                b.click(lambda specs, _n=sc[0]: (yield from TESTS.compare_one(_n, specs)), [t_models], [out])

                    def _run_all(specs):
                        spec = (specs or ["local:qwen3:1.7b"])[0]
                        for status, _tbl, _log in TESTS.run_on("all", spec):
                            yield status
                    t_all.click(_run_all, [t_models], [t_all_status]).then(lambda x: x + 1, [t_tick], [t_tick])
                    t_refresh.click(lambda x: x + 1, [t_tick], [t_tick])

                    with gr.Accordion("➕ Add your own test (saved to tests/custom_tests.json and the sheet's Tests tab)", open=False):
                        with gr.Row():
                            c_name = gr.Textbox(label="Test name", placeholder="e.g. tamil-two-curd")
                            c_desc = gr.Textbox(label="One-line description (what it proves)")
                            c_role = gr.Radio(["customer", "shopkeeper"], value="customer", label="Who is talking")
                            c_lang = gr.Dropdown(LANGS, value="Hinglish", label="Language")
                        c_turns = gr.Textbox(lines=3, label="What they say: one line per turn")
                        gr.Markdown("**Checks** (leave blank to skip):")
                        with gr.Row():
                            c_total = gr.Number(label="Bill total ₹", value=None)
                            c_mode = gr.Dropdown(["(any)", "cash", "upi", "udhaar"], value="(any)", label="Paid by")
                            c_no = gr.Checkbox(label="No bill should be made")
                        with gr.Row():
                            c_cid = gr.Dropdown(["", "C001", "C002", "C003", "C004", "C005", "C006"], value="", label="Customer ID to check")
                            c_ud = gr.Number(label="…their udhaar ₹ afterwards", value=None)
                            c_tool = gr.Dropdown(["(none)", "place_order", "record_payment", "update_stock", "draft_reorder", "daily_summary", "register_customer"],
                                                 value="(none)", label="Tool that must NOT run")
                        with gr.Row():
                            c_has = gr.Textbox(label="Reply must contain (use | for several)")
                            c_not = gr.Textbox(label="Reply must NOT contain (use | for several)")
                        c_save = gr.Button("💾 Save test", variant="primary")
                        c_note = gr.Markdown()
                        c_save.click(TESTS.save_custom, [c_name, c_role, c_lang, c_turns, c_total, c_mode, c_cid, c_ud, c_no, c_tool, c_has, c_not, c_desc],
                                     [c_note]).then(lambda x: x + 1, [t_tick], [t_tick])

                with gr.Tab("🗺 Architecture") as arch_tab:
                    arch_view = gr.HTML(arch_html())
                    arch_tab.select(arch_html, None, arch_view)
                    gr.Markdown(ARCH_MD)

        dev.change(lambda d: (gr.update(visible=d), gr.update(visible=d)), [dev], [devbox, sdevbox])
    return demo


def main():
    global RUN
    sys.stdout.reconfigure(encoding="utf-8")
    db.reset()   # fresh demo data on every start (from the Google Sheet via MCP when configured, else local files)
    RUN = Runner()
    if VOICE:
        threading.Thread(target=speech.warm, daemon=True).start()
    try:
        import ollama
        ollama.Client().chat(model=CONFIG["llm_model"], messages=[{"role": "user", "content": "hi"}], keep_alive=-1, options={"num_predict": 1})
    except Exception:
        pass
    # SHARE=1 gives a temporary public https://*.gradio.live link (phone access, mic works over https). Anyone with the link can use the app.
    build().queue().launch(server_name="127.0.0.1", server_port=int(os.environ.get("PORT", 7860)), share=os.environ.get("SHARE") == "1")


if __name__ == "__main__":
    main()
