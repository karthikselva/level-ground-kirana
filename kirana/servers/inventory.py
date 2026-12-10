"""MCP server: inventory (search, alternatives, low stock, stock updates)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mcp.server.fastmcp import FastMCP
from kirana import db
from kirana.lang import parse_qty
from kirana.match import match_product

mcp = FastMCP("inventory")


def _p(p: dict) -> dict:
    return {"sku": p["sku"], "name": p["name"], "pack": p["pack"], "price": p["unit_price"], "stock": p["stock"]}


def alternatives(conn, sku: str, n: int = 2) -> list[dict]:
    base = conn.execute("SELECT * FROM products WHERE sku=?", (sku,)).fetchone()
    if not base:
        return []
    rows = [dict(r) for r in conn.execute("SELECT * FROM products WHERE category=? AND sku<>? AND stock>0",
                                          (base["category"], sku))]
    rows.sort(key=lambda r: (r["pack"] != base["pack"], abs(r["unit_price"] - base["unit_price"])))
    return [_p(r) for r in rows[:n]]


def low_stock(conn) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT p.sku, p.name, p.stock, p.reorder_level, s.name AS supplier, p.supplier_id FROM products p "
        "JOIN suppliers s ON s.supplier_id=p.supplier_id WHERE p.stock <= p.reorder_level ORDER BY p.stock")]


@mcp.tool()
def search_products(query: str) -> dict:
    """Find products in the shop by any name, brand or local word (Hindi, Tamil, Kannada, English). Returns top 3 with price and stock."""
    try:
        conn = db.connect()
        _, rest = parse_qty(query)
        m = match_product(rest or query, db.products(conn))
        if not m:
            with conn:
                conn.execute("INSERT INTO missed_demand(date, query) VALUES(?,?)", (db.now().date().isoformat(), query))
            return {"ok": False, "message": f"'{query}' is not stocked. Logged as missed demand.", "matches": []}
        return {"ok": True, "matches": [_p(p) for p, _ in m],
                "message": ", ".join(f"{p['name']} ₹{p['unit_price']} (stock {p['stock']})" for p, _ in m)}
    except Exception as e:
        return {"ok": False, "message": f"search failed: {e}"}


@mcp.tool()
def suggest_alternatives(sku: str) -> dict:
    """In-stock alternatives in the same category for a product sku, closest pack and price first."""
    try:
        alts = alternatives(db.connect(), sku)
        return {"ok": True, "alternatives": alts, "message": ", ".join(f"{a['name']} ₹{a['price']}" for a in alts) or "none"}
    except Exception as e:
        return {"ok": False, "message": f"failed: {e}"}


@mcp.tool()
def low_stock_report() -> dict:
    """All products at or below their reorder level, with supplier."""
    try:
        items = low_stock(db.connect())
        return {"ok": True, "items": items,
                "message": "; ".join(f"{i['name']}: {i['stock']} left (reorder at {i['reorder_level']})" for i in items)}
    except Exception as e:
        return {"ok": False, "message": f"failed: {e}"}


@mcp.tool()
def update_stock(item: str, qty: int, mode: str = "add") -> dict:
    """Shopkeeper stock change. mode 'add' (new delivery arrived) or 'set' (counted stock)."""
    try:
        conn = db.connect()
        m = match_product(item, db.products(conn))
        if not m:
            return {"ok": False, "message": f"No product matches '{item}'."}
        p = m[0][0]
        new = p["stock"] + int(qty) if mode == "add" else int(qty)
        with conn:
            conn.execute("UPDATE products SET stock=? WHERE sku=?", (new, p["sku"]))
        return {"ok": True, "sku": p["sku"], "name": p["name"], "old_stock": p["stock"], "new_stock": new,
                "message": f"{p['name']}: stock {p['stock']} -> {new}"}
    except Exception as e:
        return {"ok": False, "message": f"failed: {e}"}


@mcp.resource("kirana://stock/low")
def low_stock_resource() -> str:
    """Low-stock list as text."""
    return "\n".join(f"{i['sku']} {i['name']}: {i['stock']}/{i['reorder_level']} ({i['supplier']})" for i in low_stock(db.connect()))


@mcp.resource("kirana://catalog")
def catalog_resource() -> str:
    """Full catalogue: sku, name, pack, price, stock."""
    return "\n".join(f"{p['sku']} | {p['name']} | {p['pack']} | ₹{p['unit_price']} | stock {p['stock']}" for p in db.products(db.connect()))


if __name__ == "__main__":
    mcp.run()
