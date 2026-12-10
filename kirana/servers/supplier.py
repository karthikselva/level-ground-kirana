"""MCP server: supplier (reorder suggestions incl. missed demand, WhatsApp draft)."""
import json, sys
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mcp.server.fastmcp import FastMCP
from kirana import db
from kirana.match import match_product

mcp = FastMCP("supplier")


def suggestions(conn) -> dict:
    out: dict[str, dict] = {}
    sup = {r["supplier_id"]: dict(r) for r in conn.execute("SELECT * FROM suppliers")}
    since = (db.now().date() - timedelta(days=14)).isoformat()
    asked = {r["sku"]: (r["n"], r["q"] or 0) for r in conn.execute(
        "SELECT sku, COUNT(*) n, SUM(qty) q FROM stockout_demand WHERE date >= ? GROUP BY sku", (since,))}
    for p in conn.execute("SELECT * FROM products WHERE stock <= reorder_level"):
        s = out.setdefault(p["supplier_id"], {"supplier_id": p["supplier_id"], "supplier": sup[p["supplier_id"]]["name"],
                                              "contact": sup[p["supplier_id"]]["contact_person"], "items": [], "missed": []})
        n, q = asked.get(p["sku"], (0, 0))
        s["items"].append({"sku": p["sku"], "name": p["name"], "stock": p["stock"], "asked_while_out": n,
                           "suggested_qty": max(1, p["reorder_level"] * 2 - p["stock"]) + int(q)})
    for s in out.values():   # restock priority: most-asked-while-out first, then emptiest shelf
        s["items"].sort(key=lambda i: (-i["asked_while_out"], i["stock"]))
    misses = conn.execute("SELECT lower(query) q, COUNT(*) n FROM missed_demand WHERE date >= ? GROUP BY lower(query) ORDER BY n DESC", (since,)).fetchall()
    products = db.products(conn)
    for m in misses:
        hit = match_product(m["q"], products)
        sid = hit[0][0]["supplier_id"] if hit else ("SUP05" if "amul" in m["q"] else "SUP04" if "nandini" in m["q"] else "SUP02")
        s = out.setdefault(sid, {"supplier_id": sid, "supplier": sup[sid]["name"], "contact": sup[sid]["contact_person"], "items": [], "missed": []})
        s["missed"].append({"query": m["q"], "times_asked": m["n"]})
    return out


@mcp.tool()
def reorder_suggestions() -> dict:
    """Shopkeeper: what to reorder from which supplier: low-stock items plus things customers asked for that we didn't have (last 14 days)."""
    try:
        s = suggestions(db.connect())
        msg = []
        for v in s.values():
            parts = [f"{i['name']} x{i['suggested_qty']} (stock {i['stock']}" + (f", asked {i['asked_while_out']}x while out" if i.get("asked_while_out") else "") + ")" for i in v["items"]]
            parts += [f"'{m['query']}' asked {m['times_asked']}x (not stocked)" for m in v["missed"]]
            msg.append(f"{v['supplier']} ({v['supplier_id']}): " + ", ".join(parts))
        return {"ok": True, "suppliers": list(s.values()), "message": " | ".join(msg)}
    except Exception as e:
        return {"ok": False, "message": f"failed: {e}"}


@mcp.tool()
def draft_reorder(supplier_id: str = "") -> dict:
    """Shopkeeper: draft a WhatsApp reorder message for one supplier (e.g. 'SUP01'); empty = the supplier with the most low-stock items."""
    try:
        conn = db.connect()
        s = suggestions(conn)
        if not supplier_id or supplier_id not in s:
            if not s:
                return {"ok": False, "message": "Nothing needs reordering."}
            supplier_id = max(s, key=lambda k: len(s[k]["items"]) * 10 + len(s[k]["missed"]))
        v = s[supplier_id]
        sup = dict(conn.execute("SELECT * FROM suppliers WHERE supplier_id=?", (supplier_id,)).fetchone())
        lines = [f"{i['name']} x {i['suggested_qty']}" for i in v["items"]]
        extra = [m["query"].title() for m in v["missed"]]
        text = (f"Namaste {sup['contact_person']} bhai, Lakshmi Akka Store se order: " + ", ".join(lines) +
                (f". Customers {', '.join(extra)} bhi maang rahe hain, ho sake to bhejiye" if extra else "") +
                ". Kal tak bhej dijiye. Dhanyavaad.")
        link = f"https://wa.me/{sup['phone']}?text={quote(text)}"
        with conn:
            conn.execute("INSERT INTO reorders(supplier_id, created_at, items_json, status) VALUES(?,?,?,?)",
                         (supplier_id, db.now().isoformat(), json.dumps(v), "drafted"))
        return {"ok": True, "supplier_id": supplier_id, "supplier": sup["name"], "text": text, "wa_link": link,
                "message": f"Draft for {sup['name']}: {text}"}
    except Exception as e:
        return {"ok": False, "message": f"failed: {e}"}


if __name__ == "__main__":
    mcp.run()
