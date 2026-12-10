"""SQLite connection, schema and seed. Shared by the four MCP server processes."""
import csv, json, os, re, sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("KIRANA_DATA", ROOT / "data"))
DB_PATH = Path(os.environ.get("KIRANA_DB", ROOT / "kirana.db"))
IST = timezone(timedelta(hours=5, minutes=30))

SCHEMA = """
CREATE TABLE IF NOT EXISTS suppliers(supplier_id TEXT PRIMARY KEY, name TEXT, contact_person TEXT, phone TEXT,
  language TEXT, delivery_days TEXT, min_order_value INT);
CREATE TABLE IF NOT EXISTS products(sku TEXT PRIMARY KEY, name TEXT, brand TEXT, category TEXT, pack TEXT,
  unit_price INT, stock INT, reorder_level INT, supplier_id TEXT REFERENCES suppliers(supplier_id), aliases TEXT);
CREATE TABLE IF NOT EXISTS customers(customer_id TEXT PRIMARY KEY, name TEXT, aliases TEXT, phone TEXT,
  language TEXT, notes TEXT, credit_limit INT NULL, udhaar_balance INT DEFAULT 0, subscribed INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS orders(order_id TEXT PRIMARY KEY, customer_id TEXT NULL, created_at TEXT,
  payment_mode TEXT, total INT, status TEXT);
CREATE TABLE IF NOT EXISTS order_items(order_id TEXT REFERENCES orders(order_id), sku TEXT, qty REAL, unit_price INT);
CREATE TABLE IF NOT EXISTS carts(session_id TEXT, sku TEXT, qty REAL, PRIMARY KEY(session_id, sku));
CREATE TABLE IF NOT EXISTS sessions(session_id TEXT PRIMARY KEY, customer_id TEXT NULL);
CREATE TABLE IF NOT EXISTS missed_demand(id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, query TEXT, customer_id TEXT NULL);
CREATE TABLE IF NOT EXISTS stockout_demand(id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, sku TEXT, qty REAL, customer_id TEXT NULL);
CREATE TABLE IF NOT EXISTS reorders(id INTEGER PRIMARY KEY AUTOINCREMENT, supplier_id TEXT, created_at TEXT,
  items_json TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT, amount INT, created_at TEXT);
"""


def now() -> datetime:
    return datetime.now(IST)


def connect(path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


SHEET_ID = os.environ.get("KIRANA_SHEET_ID", "")   # a Google Sheet shared as "anyone with the link can view"
PRODUCT_COLS = ["sku", "slug", "name", "brand", "category", "pack", "unit_price", "stock", "reorder_level", "supplier_id", "aliases"]
CUSTOMER_COLS = ["customer_id", "slug", "name", "real_name", "aliases", "phone", "language", "notes", "credit_limit", "udhaar_balance", "subscribed"]
ORDER_COLS = ["order_id", "date", "customer_id", "customer_name", "payment", "sku", "product_name", "qty"]
HONORIFIC = {"ji", "sir", "madam", "aunty", "uncle", "akka", "anna", "didi", "bhai", "bhaiya"}


def order_rows(conn) -> list[list]:
    """Every order in the shop database as Orders-tab rows (ORDER_COLS): the history loaded at start plus today's orders."""
    q = ("SELECT o.order_id, substr(o.created_at, 1, 10) d, COALESCE(o.customer_id, '') cid, COALESCE(c.name, 'walk-in (UPI)') cname, "
         "o.payment_mode, oi.sku, COALESCE(p.name, oi.sku) pname, oi.qty FROM orders o JOIN order_items oi ON oi.order_id = o.order_id "
         "LEFT JOIN customers c ON c.customer_id = o.customer_id LEFT JOIN products p ON p.sku = oi.sku ORDER BY o.created_at, o.order_id")
    return [[r["order_id"], r["d"], r["cid"], r["cname"], r["payment_mode"], r["sku"], r["pname"],
             int(r["qty"]) if float(r["qty"]).is_integer() else r["qty"]] for r in conn.execute(q)]


def slug(*parts) -> str:
    return re.sub(r"[^a-z0-9]+", "-", " ".join(str(p) for p in parts).lower()).strip("-")


def real_name(c: dict) -> str:
    """A full name from the aliases when one exists ('rajesh sharma', 'manjunath gowda'), else the name without honorifics."""
    for a in c.get("aliases", []):
        w = a.split()
        if len(w) == 2 and not set(w) & HONORIFIC and w[0].isalpha():
            return a.title()
    return " ".join(w for w in c["name"].split() if w.lower() not in HONORIFIC).title()


def _sheet_rows(tab: str) -> list[dict]:
    """Reads one tab of the Google Sheet as CSV (no login: the sheet is link-shared, read-only)."""
    import io, urllib.parse, urllib.request
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote(tab)}"
    with urllib.request.urlopen(url, timeout=15) as r:
        return list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))


def local_seed() -> tuple[list[dict], list[dict], list[dict]]:
    """The three 'sheets' from the local files: Products (with Hindi/Tamil aliases merged), Customers, Orders."""
    with open(DATA / "products.csv", encoding="utf-8") as f:
        prods = list(csv.DictReader(f))
    extra = ROOT / "catalog" / "aliases_extra.csv"
    if extra.exists():
        with open(extra, encoding="utf-8") as f:
            ex = {r["sku"]: r for r in csv.DictReader(f)}
        for p in prods:
            r = ex.get(p["sku"])
            if r:
                p["aliases"] = "|".join(a for a in [p["aliases"], r["hindi_name"], r["tamil_name"], r["extra_aliases"]] if a)
    for p in prods:
        p["slug"] = slug(p["sku"], p["name"])
    pname = {p["sku"]: p["name"] for p in prods}
    custs, orders, n = [], [], 0
    for c in json.load(open(DATA / "customers.json", encoding="utf-8"))["customers"]:
        custs.append({"customer_id": c["customer_id"], "slug": slug(c["customer_id"], c["name"]), "name": c["name"], "real_name": real_name(c),
                      "aliases": "|".join(c.get("aliases", [])),
                      "phone": c.get("phone", ""), "language": c.get("language", ""), "notes": c.get("notes", ""),
                      "credit_limit": "" if c.get("credit_limit") is None else c["credit_limit"],
                      "udhaar_balance": c.get("udhaar_balance", 0), "subscribed": "yes" if c.get("subscribed") else "no"})
        for o in c.get("orders", []):
            n += 1
            for i in o["items"]:
                orders.append({"order_id": f"H-{n:04d}", "date": o["date"], "customer_id": c["customer_id"], "customer_name": c["name"],
                               "payment": o.get("payment", "cash"), "sku": i["sku"], "product_name": pname.get(i["sku"], ""), "qty": i["qty"]})
    return prods, custs, orders


def load_seed() -> tuple[list[dict], list[dict], list[dict], str]:
    """Seed sources, in order: Google Sheets MCP server (KIRANA_SHEETS_MCP=1) -> link-shared sheet CSV -> local files."""
    if SHEET_ID and os.environ.get("KIRANA_SHEETS_MCP") == "1":
        try:
            from .sheets import read_tabs_sync
            t = read_tabs_sync(SHEET_ID)
            return t["Products"], t["Customers"], t["Orders"], "Google Sheets MCP server (mcp-google-sheets, get_sheet_data x3)"
        except Exception as e:
            print(f"Google Sheets MCP failed ({e}); trying the public sheet export", flush=True)
    if SHEET_ID:
        try:
            return _sheet_rows("Products"), _sheet_rows("Customers"), _sheet_rows("Orders"), f"Google Sheet {SHEET_ID[:8]}…"
        except Exception as e:
            print(f"Google Sheet unreachable ({e}); using local seed files", flush=True)
    return (*local_seed(), "local files in data/")


def _yes(v) -> int:
    return 1 if str(v).strip().lower() in ("yes", "y", "true", "1") else 0


def reset(path: Path | None = None) -> Path:
    path = Path(path or DB_PATH)
    conn = connect(path)   # re-seed in place: on Windows the file can't be deleted while servers hold it open
    prods, custs, orders, source = load_seed()
    with conn:
        for t in ("order_items", "orders", "carts", "sessions", "missed_demand", "stockout_demand", "reorders", "payments", "products", "customers", "suppliers"):
            conn.execute(f"DROP TABLE IF EXISTS {t}")
        conn.executescript(SCHEMA)
        with open(DATA / "suppliers.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                conn.execute("INSERT INTO suppliers VALUES(?,?,?,?,?,?,?)",
                             (r["supplier_id"], r["name"], r["contact_person"], r["phone"], r["language"],
                              r["delivery_days"], int(r["min_order_value"])))
        for r in prods:
            conn.execute("INSERT INTO products VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (r["sku"], r["name"], r["brand"], r["category"], r["pack"], int(float(r["unit_price"])),
                          int(float(r["stock"])), int(float(r["reorder_level"])), r["supplier_id"], r["aliases"]))
        for c in custs:
            lim = str(c.get("credit_limit", "")).strip()
            conn.execute("INSERT INTO customers VALUES(?,?,?,?,?,?,?,?,?)",
                         (c["customer_id"], c["name"], c.get("aliases", ""), str(c.get("phone", "")), c.get("language", ""),
                          c.get("notes", ""), int(float(lim)) if lim else None, int(float(c.get("udhaar_balance") or 0)), _yes(c.get("subscribed"))))
        prices = {r["sku"]: r["unit_price"] for r in conn.execute("SELECT sku, unit_price FROM products")}
        by_order: dict = {}
        for o in orders:
            by_order.setdefault(o["order_id"], []).append(o)
        for oid, items in by_order.items():
            total = sum(prices.get(i["sku"], 0) * float(i["qty"]) for i in items)
            conn.execute("INSERT INTO orders VALUES(?,?,?,?,?,?)", (oid, items[0]["customer_id"] or None,
                         str(items[0]["date"])[:10] + "T10:00:00+05:30", items[0]["payment"], round(total), "placed"))
            for i in items:
                conn.execute("INSERT INTO order_items VALUES(?,?,?,?)", (oid, i["sku"], float(i["qty"]), prices.get(i["sku"], 0)))
        md = json.load(open(DATA / "missed_demand.json", encoding="utf-8"))["misses"]
        for m in md:
            conn.execute("INSERT INTO missed_demand(date, query, customer_id) VALUES(?,?,?)",
                         (m["date"], m["query"], m.get("customer_id")))
    conn.close()
    print(f"seeded from {source}", flush=True)
    return path


def products(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM products")]


def ensure_session(conn, session_id: str):
    conn.execute("INSERT OR IGNORE INTO sessions(session_id, customer_id) VALUES(?, NULL)", (session_id,))


def session_customer(conn, session_id: str):
    r = conn.execute("SELECT c.* FROM sessions s JOIN customers c ON c.customer_id = s.customer_id "
                     "WHERE s.session_id = ?", (session_id,)).fetchone()
    return dict(r) if r else None
