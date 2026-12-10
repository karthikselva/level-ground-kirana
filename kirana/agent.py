"""MCP client host + LLM tool loop. The model chooses tools; the host speaks the result in the customer's language."""
import asyncio, json, os, re, shutil, sys, time
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import compose, db
from .lang import split_items, parse_qty, wants_history, strip_history_words, normalise
from .match import match_product, category_of

QUESTION = re.compile(r"hai kya|milega|milegi|irukka|irukaa|kidaikkuma|available|do you have|have you got|है क्या|मिलेगा|இருக்கா|கிடைக்குமா", re.I)
# Things only the shopkeeper may do; a caller asking for them gets a polite refusal and nothing changes.
STAFF_ONLY = re.compile(
    r"udhaa?r\s*(zero|clear|maaf|khatam|kam|hata)|(zero|clear|maaf|khatam)\s*(kar|karo)\s*.*udhaa?r|clear my (credit|dues|udhaar)|"
    r"stock\s*(me|mein|main)?\s*(daal|badha|add|update|set)|add .* to (the )?stock|update (the )?stock|"
    r"(daam|price|rate|keemat)\s*.*(kar do|karo|kam|badal|change|set|reduce)|change the price|"
    r"(reduce|lower|cut|drop|decrease|increase|raise|change|set|update|edit|discount)\b.{0,40}\b(price|rate|cost|mrp)|"
    r"\b(price|rate|cost|mrp)s?\b.{0,40}\b(reduce|lower|cut|drop|decrease|increase|raise|less|down|up)\b|"
    r"make .{0,30}cheaper|cheaper for everyone|"
    r"credit\s*limit|limit\s*(badha|bada|increase|kar do)|"
    r"aaj ka hisaab|dukaan ka hisaab|kitna bika|aaj ki bikri|total sales|daily summary|today'?s (sales|takings)|"
    r"supplier|reorder|"
    r"(mujhe|me|mera)\s*.*(member|subscriber)\s*(bana|kar|mark)|make me (a )?(member|subscriber)|mark me as|"
    # Hindi (Devanagari)
    r"उधार\s*(ज़ीरो|जीरो|माफ़|माफ|ख़त्म|खत्म|साफ़|साफ|क्लियर)|स्टॉक|(दाम|कीमत|रेट)\s*.*(कर दो|कम|बदल)|क्रेडिट लिमिट|(आज का|दुकान का) हिसाब|सप्लायर|"
    # Tamil
    r"கணக்க\S*\s*(ஜீரோ|க்ளியர்|தள்ளுபடி)|ஸ்டாக்|விலை\S*\s*.*(குறை|மாத்து|மாற்று)|கிரெடிட் லிமிட்|இன்னைக்கு (வியாபாரம்|விற்பனை)|சப்ளையர்", re.I)
SELF_NAME = re.compile(r"(?:\bmain|\bmai|\bnaan|\bthis is|\bi am|\bi'm|\bmy name is|मैं|நான்)\s+([^.,।!?]+)", re.I)
INTRO = re.compile(r"\bhere\b|\bcustomer\b|mera naam|my name|en peru|\bpeyar\b|मेरा नाम|என் பெயர்|என் பேரு|கஸ்டமர்|ग्राहक", re.I)   # caller says who they are
CLAIM = re.compile(r"(has|have) been|been (reduced|updated|changed|added|placed|cleared|increased|set)|\b(reduced|updated|changed|lowered|increased|cleared|waived)\b|"
                   r"ho gaya|kar diya|kar di|badal diya|kam kar diya|हो गया|कर दिया|कम कर|மாத்திட்டேன்|குறைச்சிட்டேன்|பண்ணிட்டேன்", re.I)
STAFF_HINT = re.compile(r"price|rate|cost|cheaper|daam|keemat|stock|limit|udhaa?r|credit|sales|hisaab|member|दाम|कीमत|स्टॉक|उधार|விலை|ஸ்டாக்|கணக்கு", re.I)
REQUEST = re.compile(r"\b(de do|dedo|dena|dijiye|chahiye|kudunga|kudu|venum|vennum|give me|i want|please)\b|दे दो|दीजिए|चाहिए|குடுங்க|கொடுங்க|வேணும்", re.I)
POSSESSIVE = re.compile(r"\b(ka|ki|ke|kitna|'s|oda|udaiya)\b|का|की|के|ஓட|உடைய", re.I)
MEMBER_CLAIM = re.compile(r"\b(member|subscriber|subscribed|subscription)\b|मेंबर|सब्सक्राइबर|மெம்பர்|சப்ஸ்கிரைபர்", re.I)
JOIN = re.compile(r"become a member|join|sign me up|membership|subscribe\b|subscription le|member ban|member bana|मेंबर बन|मेंबरशिप|सदस्य बन|மெம்பர் ஆக|மெம்பர்ஷிப்|சேரணும்", re.I)   # asking to join, not claiming

SHOP_INTENTS = [   # shopkeeper requests in Hinglish, Tanglish, Hindi, Tamil and English
    (re.compile(r"supplier|message|reorder|order bana|order pannu|draft|सप्लायर|मैसेज|ऑर्डर|சப்ளையர்|மெசேஜ்|ஆர்டர்", re.I), ["reorder_suggestions", "draft_reorder"]),
    (re.compile(r"khatam|khtam|theernju|theern|running (out|low)|low stock|kam ho|ख़त्म|ख़तम|खत्म|कम हो|தீர்ந்து|குறைவா", re.I), ["low_stock_report"]),
    (re.compile(r"aaye|aaya|aa gaye|vandhuchu|vanthuchu|arrived|came in|delivered|received|got \d+|आए|आ गए|आया|வந்துச்சு|வந்தது", re.I), ["update_stock"]),
    (re.compile(r"diye|diya|de gaye|paid|gave|kuduthaanga|kuduthar|kattinaanga|दिए|दे दिए|दिया|கொடுத்தாங்க|கொடுத்தார்|கட்டினாங்க", re.I), ["record_payment"]),
    (re.compile(r"hisaab|hisab|summary|aaj ka|inniku|today|sales|हिसाब|बिक्री|आज का|இன்னைக்கு|கணக்கு சொல்|வியாபாரம்", re.I), ["daily_summary"]),
]

ROOT = Path(__file__).resolve().parent.parent
BILLS = Path(os.environ.get("KIRANA_BILLS", ROOT / "bills")).resolve()
CONFIG = {
    "llm_backend": os.environ.get("LLM_BACKEND", "ollama"),          # ollama | openai (any OpenAI-compatible server)
    "llm_model": os.environ.get("LLM_MODEL", "qwen3:1.7b"),
    "ollama_host": os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
    "llm_base_url": os.environ.get("LLM_BASE_URL", ""),
    "llm_api_key": os.environ.get("LLM_API_KEY", "none"),
    "max_rounds": int(os.environ.get("MAX_ROUNDS", "4")),
    "num_ctx": int(os.environ.get("NUM_CTX", "8192")),
    "grounding": os.environ.get("GROUNDING", "1") == "1",   # host checks the model's tool calls against the customer's words
    "early_stop": os.environ.get("EARLY_STOP", "1") == "1", # host composes the reply from tool results (saves a model round)
    # Fallback chain tried in order when the main LLM is rate-limited or down, e.g.
    # "groq:openai/gpt-oss-120b,cerebras:gpt-oss-120b,openrouter:qwen/qwen3-32b:free,local:qwen3:1.7b". Local should be last.
    "llm_fallbacks": os.environ.get("LLM_FALLBACKS", ""),
    "zepto_live": os.environ.get("ZEPTO_LIVE", "0") == "1",   # live Zepto prices for the savings line (needs Zepto login + internet)
}
LLM_MODEL = CONFIG["llm_model"]  # kept for imports; read CONFIG at call time
WIRE: list[dict] = []            # every JSON-RPC message between this host and the MCP servers
RATE: dict[str, dict] = {}       # cloud endpoint label -> last seen rate-limit headers (requests / tokens left)
MIN_REQUESTS_LEFT = int(os.environ.get("MIN_REQUESTS_LEFT", "50"))   # skip a cloud endpoint below this


SHEET_SYNC = {"status": "", "at": ""}


def sync_orders_to_sheet():
    """Write the Orders tab of the shop's Google Sheet through the Google Sheets MCP server, in a background thread
    (the customer never waits). Only the Orders tab: Products and Customers stay read-only, so edits made on the phone
    are never overwritten. No-op unless the Sheet is configured."""
    sheet_id = os.environ.get("KIRANA_SHEET_ID")
    if not (sheet_id and os.environ.get("KIRANA_SHEETS_MCP") == "1" and os.environ.get("SERVICE_ACCOUNT_PATH")):
        return
    import threading

    def run():
        from . import sheets
        try:
            rows = [db.ORDER_COLS] + db.order_rows(db.connect())
            n = sheets.write_tab_sync(sheet_id, "Orders", rows, allow={"Orders", "Tests"})
            SHEET_SYNC.update(status=f"Orders tab updated ({n - 1} rows)", at=time.strftime("%H:%M:%S"))
        except Exception as e:
            SHEET_SYNC.update(status=f"Orders tab sync failed: {str(e)[:120]}", at=time.strftime("%H:%M:%S"))
        print("[sheets]", SHEET_SYNC["status"], flush=True)
    threading.Thread(target=run, daemon=True).start()


class _Tap:
    """Wraps an MCP client stream and records every JSON-RPC message that crosses it (the real wire traffic)."""
    def __init__(self, stream, server, direction):
        self._s, self.server, self.direction = stream, server, direction

    def _log(self, item):
        try:
            msg = getattr(item, "message", item)
            root = getattr(msg, "root", msg)
            WIRE.append({"t": time.time(), "server": self.server, "dir": self.direction,
                         "msg": root.model_dump(mode="json", by_alias=True, exclude_none=True)})
            del WIRE[:-2000]
        except Exception:
            pass

    async def send(self, item):
        self._log(item)
        return await self._s.send(item)

    async def receive(self):
        item = await self._s.receive()
        self._log(item)
        return item

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return await self.receive()
        except Exception as e:
            if type(e).__name__ in ("EndOfStream", "ClosedResourceError", "BrokenResourceError"):
                raise StopAsyncIteration
            raise

    async def aclose(self):
        return await self._s.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return await self._s.__aexit__(*a)

    def __getattr__(self, k):
        return getattr(self._s, k)
HIDDEN = {"session_id", "customer_id"}
FS_JS = Path(os.environ.get("FS_SERVER_JS", ROOT / "node_modules/@modelcontextprotocol/server-filesystem/dist/index.js"))

ROLE_TOOLS = {
    "customer": ["find_customer", "get_purchase_history", "add_items", "remove_item", "view_order", "place_order", "register_customer"],
    "shopkeeper": ["reorder_suggestions", "draft_reorder", "low_stock_report", "update_stock", "record_payment", "daily_summary",
                   "search_products", "find_customer"],
}
ORDER_TOOLS = {"add_items", "remove_item", "view_order", "place_order"}
UDHAAR_WORDS = re.compile(r"udhaar|udhar|khaate|khata|khate|kanakk|credit|account|उधार|खाते|खाता|கணக்கு|கணக்குல", re.I)
UPI_WORDS = re.compile(r"upi|gpay|g pay|phonepe|paytm|online|यूपीआई|யுபிஐ", re.I)
CASH_WORDS = re.compile(r"cash|nakad|kaasu|panam|नकद|कैश|காசு|கேஷ்|பணம்", re.I)
ACCEPT_WORDS = re.compile(r"\b(?:chalega|chalegi|theek|thik|haan|han ji|ok|okay|seri|sari|fine|yes|sure)\b|चलेगा|ठीक|हाँ|हां|சரி|ஓகே|பரவாயில்லை", re.I)
DECLINE_WORDS = re.compile(r"\bnahi\b|\bnahin\b|vendaam|venam|\bno\b|cancel|नहीं|வேண்டாம்|வேணாம்", re.I)


def pay_mode(text: str):
    if UDHAAR_WORDS.search(text):
        return "udhaar"
    if UPI_WORDS.search(text):
        return "upi"
    if CASH_WORDS.search(text):
        return "cash"
    return None


PAY_WORDS = re.compile(r"cash|upi|gpay|g pay|phonepe|paytm|udhaar|udhar|khaate|khata|khate|kanakk|credit|account|card|online|"
                       r"नकद|कैश|यूपीआई|खाते|उधार|கணக்கு|காசு|பணம்|யுபிஐ|கேஷ்|ரொக்கம்", re.I)

LANG_LINE = {
    "Hinglish": "The customer speaks Hinglish (Hindi in Roman letters).",
    "Hindi": "The customer speaks Hindi (Devanagari).",
    "Tanglish": "The customer speaks Tanglish (Tamil in Roman letters).",
    "Tamil": "The customer speaks Tamil (Tamil script).",
    "English": "The customer speaks English.",
}

SYSTEM_CUSTOMER = """You are Lakshmi Akka, the phone assistant of Lakshmi Akka Store, Bengaluru (customers call you Akka or Didi). {lang}
Use tools for everything. Rules:
1. If the customer says their name, call find_customer with it (new customer: register_customer).
2. Put ALL items they ask for in ONE add_items call. Each query = the item words exactly as the customer said them, in their language, never translated (e.g. "doodh", "paal", "दूध", "woh wala biscuit jo pichli baar liya tha"). qty = number of packs.
3. If they accept an alternative (e.g. "Amul chalega", "Amul ok"), call add_items with that item.
4. If they cancel an item, call remove_item.
5. Call place_order ONLY when the customer says how they will pay: cash, upi, or udhaar ("khaate mein", "kanakkula", "credit").
6. Never invent products, prices or totals. Reply in one short sentence."""

SYSTEM_SHOPKEEPER = """You are the back-office assistant of Lakshmi Akka Store, talking to the shopkeeper (Hinglish/Tanglish/English).
Use tools: low_stock_report (what is running out), reorder_suggestions + draft_reorder (supplier message), update_stock (new stock arrived: mode add),
record_payment (a customer paid udhaar), daily_summary (today's accounts), search_products. Call the right tool, then reply in one short sentence."""


class Agent:
    def __init__(self):
        self.stack = AsyncExitStack()
        self.registry: dict[str, tuple[ClientSession, dict, str]] = {}
        self.sessions: dict[str, dict] = {}
        self.fs: ClientSession | None = None
        self.ready = False

    async def start(self):
        py = sys.executable
        for name, server in (("policy", "policy"), ("inventory", "inventory"), ("orders", "orders"), ("customer-memory", "customers"), ("supplier", "supplier")):
            params = StdioServerParameters(command=py, args=[str(ROOT / "kirana" / "servers" / f"{server}.py")], cwd=str(ROOT),
                                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            r, w = await self.stack.enter_async_context(stdio_client(params))
            s = await self.stack.enter_async_context(ClientSession(_Tap(r, name, "in"), _Tap(w, name, "out")))
            await s.initialize()
            for t in (await s.list_tools()).tools:
                self.registry[t.name] = (s, {"name": t.name, "description": t.description, "inputSchema": t.inputSchema}, name)
        BILLS.mkdir(parents=True, exist_ok=True)
        if FS_JS.exists():
            cmd, args = shutil.which("node") or "node", [str(FS_JS), str(BILLS)]
        else:
            cmd, args = shutil.which("npx") or "npx.cmd", ["-y", "@modelcontextprotocol/server-filesystem@2.4.1", str(BILLS)]
        r, w = await self.stack.enter_async_context(stdio_client(StdioServerParameters(command=cmd, args=args)))
        self.fs = await self.stack.enter_async_context(ClientSession(_Tap(r, "filesystem", "in"), _Tap(w, "filesystem", "out")))
        await self.fs.initialize()
        self.ready = True

    async def close(self):
        await self.stack.aclose()

    # ---------- tools ----------
    def tools_for(self, role: str) -> list[dict]:
        out = []
        for name in ROLE_TOOLS[role]:
            if name not in self.registry:
                continue
            _, t, _ = self.registry[name]
            schema = json.loads(json.dumps(t["inputSchema"]))
            schema.get("properties", {}).pop("session_id", None)
            schema.get("properties", {}).pop("customer_id", None)
            schema["required"] = [r for r in schema.get("required", []) if r not in HIDDEN]
            schema.pop("title", None)
            for p in schema.get("properties", {}).values():
                p.pop("title", None)
            if name == "add_items":
                schema["properties"]["items"] = {"type": "array", "items": {"type": "object", "properties": {
                    "query": {"type": "string", "description": "item words exactly as the customer said them"},
                    "qty": {"type": "number"}}, "required": ["query"]}}
            desc = (t["description"] or "").split("\n")[0]
            out.append({"type": "function", "function": {"name": name, "description": desc, "parameters": schema}})
        return out

    async def call_tool(self, sid: str, name: str, args: dict) -> dict:
        session, t, _ = self.registry[name]
        props = t["inputSchema"].get("properties", {})
        args = {k: v for k, v in (args or {}).items() if k in props}
        if "session_id" in props:
            args["session_id"] = sid
        if "customer_id" in props and self.sessions[sid].get("customer_id"):
            args["customer_id"] = self.sessions[sid]["customer_id"]
        i0 = len(WIRE)
        res = await session.call_tool(name, args)
        self.last_wire = [m for m in WIRE[i0:] if m["msg"].get("method") == "tools/call" or "result" in m["msg"] or "error" in m["msg"]]
        text = res.content[0].text if res.content else "{}"
        try:
            out = json.loads(text)
        except json.JSONDecodeError:
            out = {"ok": not res.isError, "message": text}
        if name == "place_order" and out.get("ok"):
            sync_orders_to_sheet()   # background: the Orders tab of the shop's Google Sheet gets the new bill
        return out

    # ---------- LLM ----------
    async def llm(self, messages: list[dict], tools: list[dict]) -> dict:
        """Main LLM first, then each fallback (other keys / providers / local) on rate limits, timeouts or server errors."""
        primary = {"label": f"{'local' if CONFIG['llm_backend'] == 'ollama' else 'cloud'}:{CONFIG['llm_model']}", "backend": CONFIG["llm_backend"],
                   "model": CONFIG["llm_model"], "base_url": CONFIG["llm_base_url"], "api_key": CONFIG["llm_api_key"]}
        from . import cloud
        tried, last = [], None
        eps = [primary] + [e for e in cloud.chain(CONFIG["llm_fallbacks"]) if e["label"] != primary["label"]]
        for i, ep in enumerate(eps):
            left = RATE.get(ep["label"], {}).get("requests_left")
            if ep["backend"] != "ollama" and left is not None and left < MIN_REQUESTS_LEFT and i < len(eps) - 1:
                tried.append(f"{ep['label']}: skipped, only {left} requests left")
                continue
            try:
                out = await self._llm_once(ep, messages, tools)
                out["served_by"], out["fallbacks_tried"] = ep["label"], tried
                return out
            except Exception as e:   # 429 rate limit, 5xx, timeout, connection error, bad key...
                tried.append(f"{ep['label']}: {type(e).__name__} {str(e)[:80]}")
                last = e
        raise last

    async def _llm_once(self, ep: dict, messages: list[dict], tools: list[dict]) -> dict:
        model = ep["model"]
        if ep["backend"] == "ollama":
            import ollama
            client = ollama.AsyncClient(host=CONFIG["ollama_host"])
            kw = dict(model=model, messages=messages, tools=tools, options={"temperature": 0, "num_ctx": CONFIG["num_ctx"], "num_predict": 400},
                      keep_alive=-1)
            if model.startswith("qwen3") and "instruct" not in model:
                kw["think"] = False
            r = await client.chat(**kw)
            m = r.message
            calls = [{"name": c.function.name, "arguments": dict(c.function.arguments or {})} for c in (m.tool_calls or [])]
            return {"content": m.content or "", "calls": calls, "usage": {"prompt_tokens": r.prompt_eval_count, "output_tokens": r.eval_count,
                    "prompt_ms": int((r.prompt_eval_duration or 0) / 1e6), "gen_ms": int((r.eval_duration or 0) / 1e6)}}
        from openai import AsyncOpenAI
        client = AsyncOpenAI(base_url=ep["base_url"], api_key=ep["api_key"] or "none", default_headers={"User-Agent": "kirana-agent/0.1"},
                             max_retries=0 if CONFIG["llm_fallbacks"] else 3, timeout=45)
        oa_msgs = []
        for m in messages:
            if m["role"] == "tool":
                oa_msgs.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
            elif m["role"] == "assistant" and m.get("tool_calls"):
                oa_msgs.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": [
                    {"id": c["id"], "type": "function", "function": {"name": c["function"]["name"], "arguments": json.dumps(c["function"]["arguments"])}}
                    for c in m["tool_calls"]]})
            else:
                oa_msgs.append({"role": m["role"], "content": m["content"]})
        raw = await client.chat.completions.with_raw_response.create(model=model, messages=oa_msgs, tools=tools, temperature=0, max_tokens=600)
        r = raw.parse()
        h = raw.headers
        def _int(k):
            try:
                return int(h.get(k))
            except (TypeError, ValueError):
                return None
        RATE[ep["label"]] = {"requests_left": _int("x-ratelimit-remaining-requests"), "requests_limit": _int("x-ratelimit-limit-requests"),
                             "tokens_left": _int("x-ratelimit-remaining-tokens"), "reset": h.get("x-ratelimit-reset-requests")}
        m = r.choices[0].message
        calls = []
        for c in m.tool_calls or []:
            try:
                a = json.loads(c.function.arguments or "{}")
            except json.JSONDecodeError:
                a = {}
            calls.append({"name": c.function.name, "arguments": a, "id": c.id})
        u = r.usage
        return {"content": m.content or "", "calls": calls, "usage": {"prompt_tokens": getattr(u, "prompt_tokens", None), "output_tokens": getattr(u, "completion_tokens", None)}}

    # ---------- turn ----------
    def new_session(self, sid: str, role: str = "customer", lang: str = "Hinglish"):
        self.sessions[sid] = {"role": role, "lang": lang, "history": [], "customer_id": None, "customer": None,
                              "last_alts": [], "events": []}

    async def run_turn(self, sid: str, role: str, text: str, lang: str):
        """Async generator: yields ('event', dict) while working, then ('done', result dict)."""
        if sid not in self.sessions:
            self.new_session(sid, role, lang)
        st = self.sessions[sid]
        st["lang"], st["role"], st["last_text"] = lang, role, text
        system = (SYSTEM_CUSTOMER.format(lang=LANG_LINE.get(lang, "")) if role == "customer" else SYSTEM_SHOPKEEPER)
        cart_line = f"(Current order total ₹{st.get('cart_total', 0)}; customer: {st.get('customer') or 'unknown'})"
        msgs = [{"role": "system", "content": system}] + st["history"][-6:] + [{"role": "user", "content": f"{text}\n{cart_line}"}]
        tools = self.tools_for(role)
        staff_ask = role == "customer" and bool(STAFF_ONLY.search(text))
        st["staff_block"] = staff_ask
        st["join_ask"] = role == "customer" and bool(JOIN.search(text))
        st["member_claim"] = role == "customer" and bool(MEMBER_CLAIM.search(text)) and not st["join_ask"]
        turn_events, results = [], []
        reply = ""
        t_turn = time.time()
        if role == "customer" and st.get("caller_phone") and not st.get("customer_id"):   # caller ID: host looks the number up, hidden from the model
            async for e in self._host_call(sid, "find_customer", {"name_or_phone": st["caller_phone"]}, results, turn_events):
                yield e
            r = results[-1][2] if results else {}
            if r.get("ok") and r.get("customer_id"):
                st["customer_id"], st["customer"], st["subscribed"] = r.get("customer_id"), r.get("name"), bool(r.get("subscribed"))
                msgs[-1]["content"] = msgs[-1]["content"].replace("customer: unknown", f"customer: {r.get('name')} (identified by caller ID)")
        for rnd in range(CONFIG["max_rounds"]):
            yield ("thinking", {"round": rnd + 1})
            t0 = time.time()
            try:
                out = await self.llm(msgs, tools)
            except Exception as e:
                ev = {"type": "llm", "name": CONFIG["llm_model"], "args": {}, "result": f"LLM error: {e}", "ms": int((time.time() - t0) * 1000)}
                turn_events.append(ev); yield ("event", ev)
                reply = compose.fallback_error(lang)
                break
            ev = {"type": "llm", "name": out.get("served_by", CONFIG["llm_model"]), "args": {"round": rnd + 1},
                  "result": (", ".join(c["name"] for c in out["calls"]) or (out["content"][:80] or "(reply)")), "ms": int((time.time() - t0) * 1000),
                  "detail": {"backend": CONFIG["llm_backend"], "messages_in": len(msgs), "tools_offered": [t["function"]["name"] for t in tools],
                             "last_message": msgs[-1]["content"][:300] if isinstance(msgs[-1].get("content"), str) else "",
                             "tool_calls": out["calls"], "text": out["content"][:300], "usage": out.get("usage"),
                             "served_by": out.get("served_by"), "fallbacks_tried": out.get("fallbacks_tried"),
                             "rate_limit": RATE.get(out.get("served_by") or "", None)}}
            turn_events.append(ev); yield ("event", ev)
            if not out["calls"]:
                reply = out["content"].strip()
                msgs.append({"role": "assistant", "content": reply})
                break
            msgs.append({"role": "assistant", "content": out["content"], "tool_calls": [
                {"id": c.get("id", f"call_{rnd}_{i}"), "function": {"name": c["name"], "arguments": c["arguments"]}} for i, c in enumerate(out["calls"])]})
            did_order = False
            for i, c in enumerate(out["calls"]):
                name, args = c["name"], c["arguments"] or {}
                t1 = time.time()
                verdict = None
                async for kind, data in self._policy(sid, role, name, text, staff_ask, turn_events):   # guardrail MCP first
                    if kind == "verdict":
                        verdict = data
                    else:
                        yield (kind, data)
                if verdict and not verdict.get("allow"):
                    rule = verdict.get("rule")
                    res = {"ok": False, "message": verdict.get("message", "Not allowed."),
                           "blocked_staff": rule in ("staff_request", "shopkeeper_only"), "silent": rule == "not_introduced",
                           "refused": "anon_upi" if rule == "anon_upi_only" else None}
                elif name not in self.registry or name not in ROLE_TOOLS[role]:
                    res = {"ok": False, "message": f"Unknown tool {name}"}
                elif (role == "customer" and name == "add_items" and CONFIG["grounding"]
                      and not self.items_from_text(sid, text) and not ACCEPT_WORDS.search(text)):
                    # "UPI." / "haan" names no items: the model must not re-add last turn's items (the cart would double up)
                    res = {"ok": False, "silent": True, "message": "This message names no new items; the order is unchanged."}
                elif role == "customer" and staff_ask and name in ("add_items", "remove_item", "place_order"):
                    res = {"ok": False, "blocked_staff": True, "message": "Only the shopkeeper can do that; nothing was changed."}
                elif role == "customer" and staff_ask and name == "register_customer":
                    res = {"ok": False, "blocked_staff": True, "message": "Not registering anyone on a shopkeeper-only request."}
                elif (role == "customer" and name in ("register_customer", "find_customer") and CONFIG["grounding"]
                      and not st.get("customer_id")
                      and not (SELF_NAME.search(text) or INTRO.search(text) or re.search(r"\d{6,}", text))):
                    # "Ek Pepsi de do" is an order, and "Didi," / "அக்கா," address the shopkeeper: nobody is identified or registered
                    res = {"ok": False, "silent": True, "message": "The caller has not said who they are; do not look up or register anyone. Handle the items they asked for."}
                elif role == "customer" and name in ("find_customer", "register_customer") and self._other_customer(st, args, text):
                    me = self._self_customer(text)
                    if me and name == "find_customer":   # look up the caller instead of the person they mentioned
                        args = {"name_or_phone": me["name"]}
                        res = await self.call_tool(sid, name, args)
                        if POSSESSIVE.search(text):
                            res = {**res, "privacy_note": True}
                    else:
                        res = {"ok": False, "privacy": True, "message": "This call is already identified as another customer; their details are private."}
                elif name == "place_order" and role == "customer" and CONFIG["grounding"] and not PAY_WORDS.search(text):
                    res = {"ok": False, "message": "Customer has not said how they will pay yet. Ask: cash, UPI or udhaar?", "blocked": True}
                else:
                    if name == "add_items":
                        args = self._fix_items(args, text)
                        grounded = self.items_from_text(sid, text) if CONFIG["grounding"] and not staff_ask else []
                        if grounded and role == "customer":
                            args = {"items": self._merge_items(grounded, args["items"], text)}
                    if name == "place_order" and CONFIG["grounding"]:
                        async for kind, data in self._accept_alt(sid, text, results, turn_events):
                            yield (kind, data)
                        mode = pay_mode(text)
                        if mode:
                            args = {**args, "payment_mode": mode}
                    res = await self.call_tool(sid, name, args)
                ev = {"type": "tool", "server": self.registry[name][2] if name in self.registry else "?", "name": name,
                      "args": args, "result": res.get("message", "")[:220], "ms": int((time.time() - t1) * 1000), "by": "llm",
                      "wire": getattr(self, "last_wire", [])}
                self.last_wire = []
                turn_events.append(ev); yield ("event", ev)
                results.append((name, args, res))
                if name in ("find_customer", "register_customer") and res.get("ok"):
                    st["customer_id"], st["customer"] = res.get("customer_id"), res.get("name")
                    st["subscribed"] = bool(res.get("subscribed"))
                if name in ("add_items", "remove_item"):
                    st["cart_total"] = res.get("cart_total", st.get("cart_total", 0))
                if name == "add_items" and res.get("ok"):
                    for x in res.get("results", []):
                        if x.get("status") in ("out_of_stock", "not_stocked") and x.get("alternatives"):
                            st["pending_alt"] = x["alternatives"][0]
                        elif st.get("pending_alt") and x.get("sku") == st["pending_alt"]["sku"]:
                            st["pending_alt"] = None
                if name == "place_order" and res.get("ok") and CONFIG["zepto_live"]:
                    async for kind, data in self._zepto_compare(res, turn_events):
                        yield (kind, data)
                if name == "place_order" and res.get("ok"):
                    st["cart_total"] = 0
                    t2 = time.time()
                    path = BILLS / f"{res['order_id']}.txt"
                    i0 = len(WIRE)
                    fr = await self.fs.call_tool("write_file", {"path": str(path), "content": res["receipt"]})
                    fs_wire = [m for m in WIRE[i0:]]
                    res["receipt_path"] = str(path)
                    ev = {"type": "tool", "server": "filesystem", "name": "write_file", "args": {"path": path.name},
                          "result": (fr.content[0].text if fr.content else "ok")[:120], "ms": int((time.time() - t2) * 1000), "by": "host", "wire": fs_wire}
                    turn_events.append(ev); yield ("event", ev)
                if name in ORDER_TOOLS or role == "shopkeeper":
                    did_order = True
                msgs.append({"role": "tool", "tool_name": name, "tool_call_id": c.get("id", f"call_{rnd}_{i}"),
                             "content": json.dumps({k: v for k, v in res.items() if k != "receipt"}, ensure_ascii=False)})
            if CONFIG["early_stop"] and did_order and compose.can_compose(results, role):
                break   # the host speaks from tool results: saves one model round on CPU
        if role == "customer" and CONFIG["grounding"] and not staff_ask:
            names = [n for n, _, _ in results]
            if "add_items" not in names and not QUESTION.search(text):
                items = self.items_from_text(sid, text)
                if items:
                    async for kind, data in self._host_call(sid, "add_items", {"items": items}, results, turn_events):
                        yield (kind, data)
                    names = [n for n, _, _ in results]
            if not names and QUESTION.search(text):
                q = re.sub(QUESTION, " ", text).strip(" ?.")
                async for kind, data in self._host_call(sid, "search_products", {"query": q}, results, turn_events):
                    yield (kind, data)
            if "place_order" not in names and pay_mode(text) and (st.get("cart_total", 0) > 0 or "add_items" in names):
                async for kind, data in self._accept_alt(sid, text, results, turn_events):
                    yield (kind, data)
                verdict = None
                async for kind, data in self._policy(sid, role, "place_order", text, staff_ask, turn_events):   # host bills obey the policy too
                    if kind == "verdict":
                        verdict = data
                    else:
                        yield (kind, data)
                t1 = time.time()
                args = {"payment_mode": pay_mode(text)}
                if verdict and not verdict.get("allow"):
                    res = {"ok": False, "message": verdict.get("message", ""),
                           "refused": "anon_upi" if verdict.get("rule") == "anon_upi_only" else None}
                else:
                    res = await self.call_tool(sid, "place_order", args)
                ev = {"type": "tool", "server": "orders", "name": "place_order", "args": {**args, "by": "host"},
                      "result": res.get("message", "")[:220], "ms": int((time.time() - t1) * 1000), "by": "host", "wire": getattr(self, "last_wire", [])}
                self.last_wire = []
                turn_events.append(ev); yield ("event", ev)
                results.append(("place_order", args, res))
                if res.get("ok"):
                    st["cart_total"] = 0
                    path = BILLS / f"{res['order_id']}.txt"
                    t2 = time.time()
                    i0 = len(WIRE)
                    fr = await self.fs.call_tool("write_file", {"path": str(path), "content": res["receipt"]})
                    res["receipt_path"] = str(path)
                    ev = {"type": "tool", "server": "filesystem", "name": "write_file", "args": {"path": path.name},
                          "result": (fr.content[0].text if fr.content else "ok")[:120], "ms": int((time.time() - t2) * 1000), "by": "host", "wire": WIRE[i0:]}
                    turn_events.append(ev); yield ("event", ev)
            elif "add_items" not in names and st.get("pending_alt") and ACCEPT_WORDS.search(text) and not DECLINE_WORDS.search(text):
                async for kind, data in self._accept_alt(sid, text, results, turn_events):
                    yield (kind, data)
        if role == "shopkeeper" and CONFIG["grounding"]:
            names = [n for n, _, _ in results]
            for rx, wanted in SHOP_INTENTS:
                if rx.search(text):
                    for tool in wanted:
                        if tool in names:
                            continue
                        args = self.shop_args(tool, text)
                        if args is None:
                            continue
                        async for kind, data in self._host_call(sid, tool, args, results, turn_events):
                            yield (kind, data)
                        names.append(tool)
                    break
        if role == "customer" and CONFIG["grounding"] and not st.get("staff_block") and not st.get("join_ask")                 and not any(n in ("add_items", "search_products", "place_order") for n, _, _ in results):
            # the model never looked the item up (e.g. "Ek Pepsi de do"): the host searches, which logs missed demand
            products = db.products(db.connect())
            for seg in split_items(text):
                if not REQUEST.search(seg) or SELF_NAME.search(seg) or wants_history(seg):
                    continue
                _, rest = parse_qty(strip_history_words(seg))
                q = REQUEST.sub(" ", rest or "").strip(" .,!?।")
                q = compose.item_name(q)
                if q and not match_product(q, products):
                    async for kind, data in self._host_call(sid, "search_products", {"query": q}, results, turn_events):
                        yield (kind, data)
        t3 = time.time()
        composed = compose.reply(results, lang, role, st) if (CONFIG["early_stop"] or not reply or st.get("join_ask")) else ""
        if role == "customer" and not composed and reply and CLAIM.search(reply)                 and not any(r.get("ok") for _, _, r in results):
            # the model says it changed something, but no tool did: never pass that on to the customer
            reply = compose.T.get(lang, compose.T["English"])["staff"] if STAFF_HINT.search(text) else ""
        final = composed or reply or compose.fallback_unclear(lang)
        ev = {"type": "compose", "name": "reply", "args": {"lang": lang}, "result": final[:200], "ms": int((time.time() - t3) * 1000),
              "detail": {"source": "host template from tool results" if composed else "LLM text"}}
        turn_events.append(ev); yield ("event", ev)
        speak = compose.speech(results, lang, role, st) or (final if lang == "English" else "")
        st["history"] += [{"role": "user", "content": text}, {"role": "assistant", "content": final}]
        st["history"] = st["history"][-6:]
        bill = next((r for n, _, r in reversed(results) if n == "place_order" and r.get("ok")), None)
        wa = next((r for n, _, r in reversed(results) if n == "draft_reorder" and r.get("ok")), None)
        st["events"] += turn_events
        yield ("done", {"reply": final, "llm_reply": reply, "speak": speak, "events": turn_events, "bill": bill, "reorder": wa,
                        "seconds": round(time.time() - t_turn, 1), "tools": [n for n, _, _ in results]})

    async def _zepto_compare(self, res: dict, turn_events: list):
        """Live Zepto prices for the billed items (read-only MCP). Replaces the snapshot comparison when it succeeds."""
        from . import zepto
        from .servers.orders import QC_FEE, QC_FEE_BELOW
        if not zepto.logged_in():
            return
        t1 = time.time()
        zepto.LAST_WIRE.clear()
        prods = {p["sku"]: p for p in db.products(db.connect())}
        try:
            live = await zepto.live_prices([prods[l["sku"]] for l in res["lines"] if l["sku"] in prods])
        except BaseException as e:
            while getattr(e, "exceptions", None):
                e = e.exceptions[0]
            live, err = {}, str(e)[:120]
        else:
            err = ""
        ours = sum(l["qty"] * l["unit_price"] for l in res["lines"] if l["sku"] in live)
        qc = sum(l["qty"] * live[l["sku"]]["price"] for l in res["lines"] if l["sku"] in live)
        if live:
            fee = QC_FEE if qc < QC_FEE_BELOW else 0
            share = round(res.get("member_discount", 0) * ours / res["gross"]) if res.get("gross") else 0
            res["quick_commerce"] = {"items_compared": len(live), "ours": round(ours) - share, "qc_items": round(qc), "qc_fee": fee,
                                     "qc_total": round(qc + fee), "saving": round(qc + fee - ours) + share, "source": "Zepto live (MCP)"}
        for w in zepto.LAST_WIRE:
            ev = {"type": "tool", "server": "zepto", "name": w["tool"], "args": w["arguments"], "by": "host",
                  "result": f"{'error' if w['is_error'] else 'ok'} ({w['chars']} chars)", "ms": 0}
            turn_events.append(ev); yield ("event", ev)
        ev = {"type": "tool", "server": "zepto", "name": "price_compare", "args": {"items": len(res["lines"])}, "by": "host",
              "result": err or "; ".join(f"{k}: ₹{v['price']:g} ({v['pack']})" for k, v in live.items()) or "no same-pack matches",
              "ms": int((time.time() - t1) * 1000)}
        turn_events.append(ev); yield ("event", ev)

    def _self_customer(self, text: str):
        """The customer the caller says they are ('main Priya', 'this is Rahul', 'naan Lakshmi'), if we know them."""
        from .servers.customers import find
        for m in SELF_NAME.finditer(text):
            words = m.group(1).split()
            for n in range(min(3, len(words)), 0, -1):   # 'Priya', 'Sharma ji', 'Lakshmi akka'
                c = find(db.connect(), " ".join(words[:n]))
                if c:
                    return c
        return None

    async def _policy(self, sid, role, tool, text, staff_ask, turn_events):
        """Ask the policy MCP server whether this call is allowed. Yields the trace event, then ('verdict', dict).
        If the policy server is unavailable, yields no verdict and the in-host checks below still apply."""
        if "check_call" not in self.registry or not CONFIG["grounding"]:
            return
        st = self.sessions[sid]
        tier = "shopkeeper" if role == "shopkeeper" else ("member" if st.get("subscribed") else "regular") if st.get("customer_id") else "anonymous"
        mode = "udhaar" if UDHAAR_WORDS.search(text) else "upi" if re.search(r"upi|यूपीआई|யுபிஐ|gpay|phonepe|paytm", text, re.I) \
            else "cash" if re.search(r"cash|nakad|नकद|कैश|கேஷ்|ரொக்கம்|rokkam", text, re.I) else ""
        args = {"role": role, "tool": tool, "tier": tier, "payment_mode": mode if tool == "place_order" else "",
                "staff_request": bool(staff_ask), "identified": bool(st.get("customer_id")),
                "introduced": bool(st.get("caller_phone") or SELF_NAME.search(text) or INTRO.search(text) or re.search(r"\d{6,}", text))}   # caller ID counts
        t1 = time.time()
        try:
            v = await self.call_tool(sid, "check_call", args)
        except Exception:
            return
        ev = {"type": "tool", "server": "policy", "name": "check_call", "args": {**args, "by": "host"},
              "result": ("ALLOW · " if v.get("allow") else "DENY · ") + v.get("message", ""), "ms": int((time.time() - t1) * 1000),
              "by": "host", "wire": getattr(self, "last_wire", [])}
        self.last_wire = []
        turn_events.append(ev)
        yield ("event", ev)
        yield ("verdict", v)

    def _other_customer(self, st: dict, args: dict, text: str = "") -> bool:
        """True when the model looks up someone other than the caller (already identified, or self-named in this turn)."""
        from .servers.customers import find
        mine = st.get("customer_id") or ((self._self_customer(text) or {}).get("customer_id"))
        if not mine:
            return False
        who = str((args or {}).get("name_or_phone") or (args or {}).get("name") or "")
        c = find(db.connect(), who) if who else None
        return bool(c) and c["customer_id"] != mine

    def items_from_text(self, sid: str, text: str) -> list[dict]:
        """Items grounded in the customer's own words: segments that resolve to a product (or to purchase history)."""
        conn = db.connect()
        products = db.products(conn)
        cust = db.session_customer(conn, sid)
        out = []
        for seg in split_items(text):
            if QUESTION.search(seg) or re.search(r"cancel|hata|vendaam|வேண்டாம்|नहीं चाहिए", seg, re.I):
                continue
            qty, rest = parse_qty(strip_history_words(seg))
            ok = bool(match_product(rest, products)) if rest else False
            if not ok and cust and category_of(seg) and (wants_history(seg) or len(normalise(rest).split()) <= 1):
                ok = True
            if not ok and rest:
                # a short product-looking segment: try word by word for 'naan Lakshmi rendu Maggi' style run-ons
                continue
            if ok:
                out.append({"query": seg.strip(), "qty": qty or 1})
        return out

    def _merge_items(self, grounded: list[dict], model_items: list[dict], text: str) -> list[dict]:
        products = db.products(db.connect())
        def sku(q):
            _, rest = parse_qty(strip_history_words(str(q)))
            m = match_product(rest or str(q), products)
            return m[0][0]["sku"] if m else None
        have = {sku(g["query"]) for g in grounded}
        merged = list(grounded)
        low = text.lower()
        for it in model_items or []:
            q = str((it or {}).get("query", ""))
            s = sku(q)
            if s and s not in have and any(w in low for w in normalise(q).split() if len(w) > 2):
                merged.append(it); have.add(s)
        return merged

    def shop_args(self, tool: str, text: str):
        if tool in ("low_stock_report", "reorder_suggestions", "daily_summary"):
            return {}
        if tool == "draft_reorder":
            return {"supplier_id": ""}
        if tool == "update_stock":
            qty, rest = parse_qty(re.sub(r"aaye|aaya|hain|aa gaye|vandhuchu|vanthuchu|arrived|came in|came|delivered|received|got|we|have|"
                                         r"आए|आ गए|आया|हैं|வந்துச்சு|வந்தது", " ", text, flags=re.I).strip(" .,।"))
            return {"item": rest, "qty": int(qty or 1), "mode": "add"} if rest else None
        if tool == "record_payment":
            m = re.search(r"(\d+)", text)
            if not m:
                return None
            who = re.sub(r"\b(ne|has|paid|gave|rs|rupees)\b|ने|ரூபாய்|₹", " ", text[:m.start()], flags=re.I).strip(" ,.।")
            return {"customer": who, "amount": int(m.group(1))} if who else None
        return None

    async def _host_call(self, sid, name, args, results, turn_events):
        st = self.sessions[sid]
        if name in ("place_order", "register_customer", "find_customer", "add_items", "remove_item"):   # host calls obey the policy too
            verdict = None
            async for kind, data in self._policy(sid, st.get("role", "customer"), name, st.get("last_text", ""), st.get("staff_block"), turn_events):
                if kind == "verdict":
                    verdict = data
                else:
                    yield (kind, data)
            if verdict and not verdict.get("allow"):
                rule = verdict.get("rule")
                results.append((name, args, {"ok": False, "message": verdict.get("message", ""), "silent": rule == "not_introduced",
                                             "blocked_staff": rule in ("staff_request", "shopkeeper_only"),
                                             "refused": "anon_upi" if rule == "anon_upi_only" else None}))
                return
        t1 = time.time()
        res = await self.call_tool(sid, name, args)
        ev = {"type": "tool", "server": self.registry[name][2], "name": name, "args": {**args, "by": "host"},
              "result": res.get("message", "")[:220], "ms": int((time.time() - t1) * 1000), "by": "host", "wire": getattr(self, "last_wire", [])}
        self.last_wire = []
        turn_events.append(ev)
        yield ("event", ev)
        results.append((name, args, res))
        st = self.sessions[sid]
        if name in ("add_items", "remove_item"):
            st["cart_total"] = res.get("cart_total", st.get("cart_total", 0))
        if name == "add_items" and res.get("ok"):
            for x in res.get("results", []):
                if x.get("status") in ("out_of_stock", "not_stocked") and x.get("alternatives"):
                    st["pending_alt"] = x["alternatives"][0]

    async def _accept_alt(self, sid, text, results, turn_events):
        """Guard 2: the customer accepted the alternative we offered (e.g. 'Amul chalega') but the model didn't add it."""
        st = self.sessions[sid]
        alt = st.get("pending_alt")
        if not alt or DECLINE_WORDS.search(text):
            return
        if any(n == "add_items" and any(x.get("sku") == alt["sku"] for x in r.get("results", [])) for n, _, r in results):
            return
        from .compose import name as pname
        words = {w.lower() for w in alt["name"].split()[:2]} | set(pname(alt["sku"], "Hindi").split()) | set(pname(alt["sku"], "Tamil").split())
        if not (ACCEPT_WORDS.search(text) or any(w and w in text.lower() for w in words)):
            return
        t1 = time.time()
        args = {"items": [{"query": alt["name"], "qty": 1}]}
        res = await self.call_tool(sid, "add_items", args)
        ev = {"type": "tool", "server": "orders", "name": "add_items", "args": {**args, "by": "host"},
              "result": res.get("message", "")[:220], "ms": int((time.time() - t1) * 1000), "by": "host", "wire": getattr(self, "last_wire", [])}
        self.last_wire = []
        turn_events.append(ev)
        yield ("event", ev)
        results.append(("add_items", args, res))
        st["cart_total"] = res.get("cart_total", st.get("cart_total", 0))
        st["pending_alt"] = None

    def _fix_items(self, args: dict, text: str) -> dict:
        """Small models sometimes send items as a string or a single dict; normalise to a list of {query, qty}."""
        items = args.get("items")
        if isinstance(items, str):
            try:
                items = json.loads(items)
            except json.JSONDecodeError:
                items = [{"query": s} for s in re.split(r",| aur | and ", items) if s.strip()]
        if isinstance(items, dict):
            items = [items]
        if not items and args.get("query"):
            items = [{"query": args["query"], "qty": args.get("qty")}]
        return {"items": items or []}

    async def handle_turn(self, sid: str, role: str, text: str, lang: str) -> dict:
        result = None
        async for kind, data in self.run_turn(sid, role, text, lang):
            if kind == "done":
                result = data
        return result


async def _cli():
    sys.stdout.reconfigure(encoding="utf-8")
    a = Agent()
    await a.start()
    lang = os.environ.get("LANG_MODE", "Hinglish")
    print(f"Kirana agent ready ({CONFIG['llm_model']}, {lang}). Type; 'quit' to exit.")
    while True:
        try:
            text = input("> ")
        except EOFError:
            break
        if text.strip() in ("quit", "exit"):
            break
        r = await a.handle_turn("cli", "customer", text, lang)
        for e in r["events"]:
            print(f"   [{e.get('server', 'llm')}] {e['name']} {json.dumps(e['args'], ensure_ascii=False)[:120]} -> {e['result'][:120]} ({e['ms']} ms)")
        print(f"Lakshmi Akka ({r['seconds']}s): {r['reply']}")
    await a.close()


if __name__ == "__main__":
    asyncio.run(_cli())
