"""MCP server: customer-memory (identify, register, history, payments)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mcp.server.fastmcp import FastMCP
from rapidfuzz import fuzz
from kirana import db
from kirana.lang import normalise
from kirana.match import CATEGORY_WORDS

mcp = FastMCP("customer-memory")

HONORIFICS = {"ji", "sir", "madam", "aunty", "uncle", "akka", "anna", "bhai", "didi", "bhaiya", "main", "naan", "here", "hoon", "i", "am", "this", "is", "hi", "hello", "namaste", "vanakkam", "नमस्ते", "வணக்கம்",
              "दीदी", "भैया", "मैं", "हूँ", "हूं", "அக்கா", "அண்ணா", "நான்"}


SCRIPT_NAMES = {"शर्मा": "sharma", "लक्ष्मी": "lakshmi", "प्रिया": "priya", "राहुल": "rahul", "गौड़ा": "gowda", "गौडा": "gowda",
                "फ़ातिमा": "fatima", "फातिमा": "fatima", "अंजलि": "anjali", "லட்சுமி": "lakshmi", "லக்ஷ்மி": "lakshmi", "லஷ்மி": "lakshmi",
                "சர்மா": "sharma", "ஷர்மா": "sharma", "பிரியா": "priya", "ராகுல்": "rahul", "கவுடா": "gowda", "பாத்திமா": "fatima",
                "அஞ்சலி": "anjali", "ஜி": "ji", "जी": "ji", "அக்கா": "akka"}


def translit(text: str) -> str:
    return " ".join(SCRIPT_NAMES.get(w, w) for w in normalise(text).split())


def find(conn, name_or_phone: str):
    q = translit(name_or_phone)
    qd = "".join(ch for ch in q if ch.isdigit())
    best, score = None, 0
    for c in conn.execute("SELECT * FROM customers"):
        c = dict(c)
        if qd and len(qd) >= 6 and c["phone"] and c["phone"].endswith(qd[-10:]):
            return c
        names = [c["name"]] + [a for a in (c["aliases"] or "").split("|") if a]
        for n in names:
            nn = normalise(n)
            core_q = " ".join(w for w in q.split() if w not in HONORIFICS) or q
            core_n = " ".join(w for w in nn.split() if w not in HONORIFICS) or nn
            s = max(fuzz.ratio(core_q, core_n), fuzz.token_set_ratio(q, nn) if core_q in nn.split() else 0)
            if s > score:
                best, score = c, s
    return best if score >= 80 else None


def usuals(conn, customer_id: str) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT p.sku, p.name, COUNT(*) AS times, SUM(oi.qty) AS total_qty FROM order_items oi "
        "JOIN orders o ON o.order_id=oi.order_id JOIN products p ON p.sku=oi.sku "
        "WHERE o.customer_id=? AND o.status='placed' GROUP BY p.sku ORDER BY times DESC, total_qty DESC LIMIT 3", (customer_id,))]


def history(conn, customer_id: str, category: str = "") -> list[dict]:
    rows = [dict(r) for r in conn.execute(
        "SELECT o.created_at, p.sku, p.name, p.category, p.aliases, oi.qty FROM order_items oi "
        "JOIN orders o ON o.order_id=oi.order_id JOIN products p ON p.sku=oi.sku "
        "WHERE o.customer_id=? AND o.status='placed' ORDER BY o.created_at DESC, oi.rowid DESC", (customer_id,))]
    if category:
        cat = normalise(category)
        cat = CATEGORY_WORDS.get(cat, cat)
        cats = {r["category"] for r in rows}
        if cat in cats or cat in {"biscuit", "milk", "noodles", "snacks", "dairy", "staples", "beverages", "household", "personal care", "eggs", "bakery"}:
            rows = [r for r in rows if r["category"] == cat]
        else:
            rows = [r for r in rows if cat in normalise(r["name"]) or cat in normalise(r["aliases"] or "")]
    return rows


def _summary(conn, c: dict) -> dict:
    room = None if c["credit_limit"] is None else c["credit_limit"] - c["udhaar_balance"]
    us = usuals(conn, c["customer_id"])
    return {"ok": True, "customer_id": c["customer_id"], "name": c["name"], "language": c["language"],
            "udhaar_balance": c["udhaar_balance"], "credit_limit": c["credit_limit"], "credit_room": room,
            "usuals": [u["name"] for u in us], "subscribed": bool(c.get("subscribed")),
            "message": f"{c['name']} found. Udhaar ₹{c['udhaar_balance']}" +
                       (f", credit room ₹{room}" if room is not None else ", no udhaar allowed") +
                       (f". Usually buys: {', '.join(u['name'] for u in us)}" if us else "") +
                       (". Lakshmi Akka member: price match + no fees." if c.get("subscribed") else "")}


@mcp.tool()
def find_customer(name_or_phone: str, session_id: str = "") -> dict:
    """Identify a regular customer by name (e.g. 'Sharma ji', 'Lakshmi') or phone. Returns udhaar balance, credit room and usual items."""
    try:
        conn = db.connect()
        c = find(conn, name_or_phone)
        if not c:
            return {"ok": False, "message": f"No regular customer called '{name_or_phone}'. Ask if they are new (register_customer)."}
        if session_id:
            with conn:
                db.ensure_session(conn, session_id)
                conn.execute("UPDATE sessions SET customer_id=? WHERE session_id=?", (c["customer_id"], session_id))
        return _summary(conn, c)
    except Exception as e:
        return {"ok": False, "message": f"lookup failed: {e}"}


@mcp.tool()
def register_customer(name: str, phone: str = "", session_id: str = "") -> dict:
    """Register a new customer (no udhaar until the shopkeeper sets a limit)."""
    try:
        conn = db.connect()
        existing = find(conn, name)
        if existing:
            if session_id:
                with conn:
                    db.ensure_session(conn, session_id)
                    conn.execute("UPDATE sessions SET customer_id=? WHERE session_id=?", (existing["customer_id"], session_id))
            return _summary(conn, existing)
        n = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] + 1
        cid = f"C{n:03d}"
        with conn:
            name = translit(name).title() if any(ord(ch) > 0x900 for ch in name) else name
            conn.execute("INSERT INTO customers VALUES(?,?,?,?,?,?,?,?,?)", (cid, name.strip().title(), "", phone, "", "new", None, 0, 0))
            if session_id:
                db.ensure_session(conn, session_id)
                conn.execute("UPDATE sessions SET customer_id=? WHERE session_id=?", (cid, session_id))
        return {"ok": True, "customer_id": cid, "name": name.strip().title(), "udhaar_balance": 0, "credit_limit": None,
                "message": f"Welcome {name.strip().title()}! Registered as {cid}."}
    except Exception as e:
        return {"ok": False, "message": f"register failed: {e}"}


@mcp.tool()
def get_purchase_history(category: str = "", customer_id: str = "", session_id: str = "") -> dict:
    """Past purchases of the identified customer, newest first. Use category (e.g. 'biscuit', 'milk') when they say 'the one I bought last time'."""
    try:
        conn = db.connect()
        if not customer_id and session_id:
            c = db.session_customer(conn, session_id)
            customer_id = c["customer_id"] if c else ""
        if not customer_id:
            return {"ok": False, "message": "Customer not identified yet. Ask their name first."}
        rows = history(conn, customer_id, category)[:3]
        if not rows:
            return {"ok": True, "items": [], "message": f"No past {category or 'purchases'} found."}
        return {"ok": True, "items": [{"date": r["created_at"][:10], "sku": r["sku"], "name": r["name"], "qty": r["qty"]} for r in rows],
                "message": "Last bought: " + "; ".join(f"{r['name']} on {r['created_at'][:10]}" for r in rows)}
    except Exception as e:
        return {"ok": False, "message": f"history failed: {e}"}


@mcp.tool()
def record_payment(customer: str, amount: int) -> dict:
    """Shopkeeper: customer paid money against their udhaar."""
    try:
        conn = db.connect()
        c = find(conn, customer)
        if not c:
            return {"ok": False, "message": f"No customer '{customer}'."}
        new = max(0, c["udhaar_balance"] - int(amount))
        with conn:
            conn.execute("UPDATE customers SET udhaar_balance=? WHERE customer_id=?", (new, c["customer_id"]))
            conn.execute("INSERT INTO payments(customer_id, amount, created_at) VALUES(?,?,?)", (c["customer_id"], int(amount), db.now().isoformat()))
        return {"ok": True, "name": c["name"], "old_balance": c["udhaar_balance"], "new_balance": new,
                "message": f"{c['name']} paid ₹{amount}. Udhaar ₹{c['udhaar_balance']} -> ₹{new}"}
    except Exception as e:
        return {"ok": False, "message": f"failed: {e}"}


@mcp.resource("kirana://customers/udhaar")
def udhaar_resource() -> str:
    """Everyone's udhaar (credit) balance."""
    return "\n".join(f"{r['name']}: ₹{r['udhaar_balance']} / limit {r['credit_limit']}" for r in db.connect().execute("SELECT * FROM customers"))


if __name__ == "__main__":
    mcp.run()
