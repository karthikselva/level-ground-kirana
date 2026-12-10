"""Zepto MCP (https://mcp.zepto.co.in/mcp), READ-ONLY: product search for "is it cheaper on Zepto?" / similar products.

OAuth 2.1 (phone + OTP in the browser) via the MCP SDK's OAuthClientProvider. Tokens are stored OUTSIDE the repo
(~/.kirana/zepto_oauth.json). Run once:  uv run python scripts/zepto_login.py

Safety: Zepto orders are real and cannot be cancelled through MCP. This client only ever calls tools whose names look
like search / product lookup, and refuses anything about cart, order, checkout, payment or address changes."""
import asyncio, json, os, re, socket, sys, threading, webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider, TokenStorage
from mcp.client.streamable_http import streamablehttp_client
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken

URL = os.environ.get("ZEPTO_MCP_URL", "https://mcp.zepto.co.in/mcp")
STORE = Path(os.environ.get("ZEPTO_TOKEN_FILE", Path.home() / ".kirana" / "zepto_oauth.json"))
PORT = int(os.environ.get("ZEPTO_CALLBACK_PORT", "8765"))
REDIRECT = os.environ.get("ZEPTO_REDIRECT_URI", f"http://localhost:{PORT}/callback")
# Exact allowlist: store context for the SHOP's location + product search. Nothing that touches the user's profile,
# saved addresses, cart, orders or payments (get_user_details / list_saved_addresses / update_cart / create_order ... are never called).
READ_ONLY = {"get_location_serviceability", "select_store", "search_products", "search_multiple_products", "get_product_details"}
SHOP_LAT = float(os.environ.get("SHOP_LAT", "12.9121"))   # Lakshmi Akka Store, HSR Layout 1st Sector, Bengaluru
SHOP_LNG = float(os.environ.get("SHOP_LNG", "77.6446"))
LAST_WIRE: list[dict] = []


class FileStorage(TokenStorage):
    """Client registration + tokens in one local JSON file (not in the repo)."""
    def _load(self):
        return json.loads(STORE.read_text(encoding="utf-8")) if STORE.exists() else {}

    def _save(self, d):
        STORE.parent.mkdir(parents=True, exist_ok=True)
        STORE.write_text(json.dumps(d), encoding="utf-8")

    async def get_tokens(self):
        t = self._load().get("tokens")
        return OAuthToken(**t) if t else None

    async def set_tokens(self, tokens):
        d = self._load(); d["tokens"] = tokens.model_dump(mode="json", exclude_none=True); self._save(d)

    async def get_client_info(self):
        c = self._load().get("client")
        return OAuthClientInformationFull(**c) if c else None

    async def set_client_info(self, info):
        d = self._load(); d["client"] = info.model_dump(mode="json", exclude_none=True); self._save(d)


CALLBACK: dict = {}          # filled by the localhost callback, or by a URL pasted in Settings
LOGIN_STATE = {"status": "idle", "message": ""}


def submit_redirect_url(url: str) -> bool:
    q = parse_qs(urlparse(url.strip()).query)
    if q.get("code"):
        CALLBACK["code"], CALLBACK["state"] = q["code"][0], (q.get("state") or [None])[0]
        return True
    return False


def _callback_server() -> tuple[HTTPServer, dict]:
    got = CALLBACK
    got.clear()

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            got["code"] = (q.get("code") or [None])[0]
            got["state"] = (q.get("state") or [None])[0]
            got["error"] = (q.get("error") or [None])[0]
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write("<h2>Zepto connected to Lakshmi Akka Store. You can close this tab.</h2>".encode())

        def log_message(self, *a):
            pass
    class DualStack(HTTPServer):   # Chrome on Windows sends "localhost" to ::1 (IPv6); listen on IPv6 and IPv4 together
        address_family = socket.AF_INET6

        def server_bind(self):
            try:
                self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            except OSError:
                pass
            super().server_bind()
    try:
        srv = DualStack(("::", PORT), H)
    except OSError:
        srv = HTTPServer(("127.0.0.1", PORT), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def manual():   # fallback: paste the URL the browser ended on
        try:
            line = sys.stdin.readline().strip()
        except Exception:
            return
        if line and "code=" in line and not got.get("code"):
            q = parse_qs(urlparse(line).query)
            got["code"] = (q.get("code") or [None])[0]
            got["state"] = (q.get("state") or [None])[0]
    threading.Thread(target=manual, daemon=True).start()
    return srv, got


def provider(interactive: bool) -> OAuthClientProvider:
    srv_holder: dict = {}

    async def redirect_handler(url: str):
        if not interactive:
            raise RuntimeError("Zepto login needed: run  uv run python scripts/zepto_login.py")
        srv_holder["srv"], srv_holder["got"] = _callback_server()
        print("Opening Zepto login in your browser (if it does not open, paste this URL into Chrome):\n" + url, flush=True)
        print("\nAfter the OTP the browser should say 'Zepto connected'. If it shows an error page instead, copy the FULL"
              " address-bar URL (it contains code=...) and paste it HERE in this terminal, then press Enter.", flush=True)
        webbrowser.open(url)

    async def callback_handler():
        got = srv_holder.get("got", {})
        for _ in range(1200):                # up to 10 minutes for phone + OTP
            if got.get("code") or got.get("error"):
                break
            await asyncio.sleep(0.5)
        if srv_holder.get("srv"):
            srv_holder["srv"].shutdown()
        if got.get("error") or not got.get("code"):
            raise RuntimeError(f"Zepto login failed: {got.get('error') or 'timed out'}")
        return got["code"], got.get("state")

    meta = OAuthClientMetadata(client_name="Lakshmi Akka Store (read-only price check)", redirect_uris=[REDIRECT],
                               grant_types=["authorization_code", "refresh_token"], response_types=["code"],
                               token_endpoint_auth_method="none")
    return OAuthClientProvider(server_url=URL, client_metadata=meta, storage=FileStorage(),
                               redirect_handler=redirect_handler, callback_handler=callback_handler)


async def _session(interactive: bool, fn):
    async with streamablehttp_client(URL, auth=provider(interactive), timeout=30) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            return await fn(s)


async def list_tools(interactive: bool = False) -> list[dict]:
    async def f(s):
        return [{"name": t.name, "description": (t.description or "")[:160], "schema": t.inputSchema} for t in (await s.list_tools()).tools]
    return await _session(interactive, f)


def safe_tools(tools: list[dict]) -> list[dict]:
    return [t for t in tools if t["name"] in READ_ONLY]


def _text(res) -> str:
    return "\n".join(getattr(c, "text", "") for c in res.content or [])


def _find_store_id(obj):
    """First store id in a serviceability result (shape not documented: search the JSON)."""
    if isinstance(obj, dict):
        for k in ("storeId", "store_id", "primaryStoreId", "id"):
            if k in obj and isinstance(obj[k], (str, int)) and str(obj[k]):
                if k != "id" or "store" in json.dumps(obj).lower()[:200]:
                    return str(obj[k])
        for v in obj.values():
            r = _find_store_id(v)
            if r:
                return r
    if isinstance(obj, list):
        for v in obj:
            r = _find_store_id(v)
            if r:
                return r
    return None


async def _call(s, name, args):
    assert name in READ_ONLY, f"blocked Zepto tool {name}"
    res = await s.call_tool(name, args)
    text = _text(res)
    LAST_WIRE.append({"tool": name, "arguments": args, "is_error": bool(res.isError), "chars": len(text)})
    return res, text


async def select_shop_store(s) -> str | None:
    """Pick the Zepto dark store that serves the SHOP's location (not the customer's or owner's address)."""
    res, text = await _call(s, "get_location_serviceability", {"latitude": SHOP_LAT, "longitude": SHOP_LNG})
    data = getattr(res, "structuredContent", None)
    if not data:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            m = re.search(r"store[_ ]?id[\"':= ]+([A-Za-z0-9-]{6,})", text, re.I)
            data = {"storeId": m.group(1)} if m else {}
    sid = _find_store_id(data)
    if sid:
        await _call(s, "select_store", {"storeId": sid, "latitude": SHOP_LAT, "longitude": SHOP_LNG})
    return sid


async def search(query: str) -> dict:
    """Read-only product search at the dark store serving the shop's location."""
    async def f(s):
        sid = await select_shop_store(s)
        res, text = await _call(s, "search_products", {"query": query})
        return {"ok": not res.isError, "store": sid, "text": text, "structured": getattr(res, "structuredContent", None)}
    return await _session(False, f)


def logged_in() -> bool:
    try:
        return bool(json.loads(STORE.read_text(encoding="utf-8")).get("tokens"))
    except Exception:
        return False


# ---------------- prices for our products (host-side parsing; raw Zepto text never reaches the LLM) ----------------
LINE = re.compile(r"^\s*\d+\.\s+(.+?)\s+-\s+₹\s*([\d,.]+)\s*\((.+?)\)\s*$")


def parse_results(text: str) -> list[dict]:
    """'1. MAGGI 2-Minute ... - ₹15 (1 pack (70 g))' -> [{name, price, pack}]; stops before Zepto's ID / system-note block."""
    out = []
    for line in text.split("---")[0].splitlines():
        m = LINE.match(line)
        if m:
            pack = re.sub(r"^\d+\s*(pack|pc|pcs)\s*\(|\)$", "", m.group(3).strip()).strip(" ()")
            out.append({"name": m.group(1).strip(), "price": float(m.group(2).replace(",", "")), "pack": pack})
    return out


def _norm_pack(p: str) -> str:
    p = p.lower().replace("ltr", "l").replace("litre", "l")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g|ml|l|pcs|pc)\b", p)
    return f"{float(m.group(1)):g} {m.group(2).replace('pc', 'pcs').replace('pcss', 'pcs')}" if m else p.strip()


VARIANT = {"crystal", "lite", "superlite", "iron", "double", "special", "cuppa", "chilly", "spicy", "cheesy", "atta", "gold", "royale",
           "combo", "jeera", "veg", "chicken", "pazzta", "pasta", "kaju", "broken", "uht", "goodlife", "unsalted", "cooking", "frozen", "thick",
           "organic", "multigrain", "pista", "badam", "wow", "mood", "promilk", "protein", "standardized", "slim", "cow", "a2", "brown", "premium", "peanut", "dual", "blended", "bran", "xpert"}
GENERIC = {"instant", "noodles", "fresh", "pouch", "pack", "biscuits", "biscuit", "cookies", "minute", "toned", "made", "with", "quality"}


def must_have(product: dict) -> set:
    """Distinctive words of OUR product that the Zepto product must also contain (cashew, milk, magic, shubham...)."""
    words = set(__import__("re").findall(r"[a-z]+", product["name"].lower()))
    brand = set(__import__("re").findall(r"[a-z]+", product["brand"].lower()))
    return {w for w in words - brand - GENERIC if len(w) >= 4}


def best_match(product: dict, results: list[dict]) -> dict | None:
    """Same pack, our brand in the name, most shared name words, fewest variant words; ties -> Zepto's own ranking.
    Returns None when unsure: a wrong comparison would make the savings line misleading."""
    brands = {product["brand"].lower().split()[0].strip("'s"), product["name"].lower().split()[0]}   # company or product line (Nestle / Maggi)
    ours = set(re.findall(r"[a-z]+", (product["brand"] + " " + product["name"]).lower())) - {"g", "ml", "kg", "l", "pack"}
    want = _norm_pack(product["pack"])
    best, best_key = None, None
    for rank, r in enumerate(results):
        words = set(re.findall(r"[a-z]+", r["name"].lower()))
        if " x " in r["pack"].lower() or _norm_pack(r["pack"]) != want or not (brands & words) or not must_have(product) <= words:
            continue
        if (words & VARIANT) - ours:   # a different variant (Special, Organic, Multigrain...) is a different product: never compare
            continue
        key = (len(ours & words), -rank)
        if best_key is None or key > best_key:
            best, best_key = r, key
    return best if best_key and best_key[0] >= 2 else None


async def live_prices(products: list[dict]) -> dict[str, dict]:
    """One Zepto session, one batched search for all products -> {sku: {name, price, pack}} for same-pack matches."""
    async def f(s):
        await select_shop_store(s)
        queries = [f"{p['brand']} {re.sub(r'[0-9].*$', '', p['name']).strip()}"[:60] for p in products]
        res, text = await _call(s, "search_multiple_products", {"queries": queries})
        blocks = re.split(r"\n(?=#+ |Results for|Found \d+ products for)", text)
        allres = parse_results(text) if len(blocks) <= 1 else [r for b in blocks for r in parse_results(b)]
        out = {}
        for p in products:
            m = best_match(p, allres)
            if m:
                out[p["sku"]] = m
        return out
    return await _session(False, f)


def live_prices_sync(products: list[dict]) -> dict[str, dict]:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(live_prices(products))
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(1) as ex:
        return ex.submit(lambda: asyncio.run(live_prices(products))).result(timeout=60)



# ---------------- Settings-page helpers ----------------
def status() -> str:
    if not STORE.exists() or not logged_in():
        return "not connected"
    import time
    return f"connected (token saved {time.strftime('%d %b %H:%M', time.localtime(STORE.stat().st_mtime))}, auto-refreshes)"


def connect_in_background():
    """Starts the browser login on the machine running the app; the Settings page polls LOGIN_STATE."""
    if LOGIN_STATE["status"] == "waiting":
        return
    LOGIN_STATE.update(status="waiting", message="Browser opened: log in with phone + OTP on Zepto…")

    def run():
        try:
            tools = asyncio.run(list_tools(interactive=True))
            LOGIN_STATE.update(status="connected", message=f"Connected. Zepto exposes {len(tools)} tools; the app uses only {len(safe_tools(tools))} read-only ones.")
        except BaseException as e:
            while getattr(e, "exceptions", None):
                e = e.exceptions[0]
            LOGIN_STATE.update(status="failed", message=f"Login failed: {str(e)[:160]}")
    threading.Thread(target=run, daemon=True).start()


def disconnect():
    if STORE.exists():
        STORE.unlink()
    LOGIN_STATE.update(status="idle", message="Disconnected: token file deleted.")
