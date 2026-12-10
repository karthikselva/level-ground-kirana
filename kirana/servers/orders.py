"""MCP server: orders (cart, bill, udhaar, receipts, daily summary)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mcp.server.fastmcp import FastMCP
from kirana import db
from kirana.lang import parse_qty, wants_history, strip_history_words, normalise
from kirana.match import match_product, category_of, pack_qty_fix
from kirana.servers.inventory import alternatives
from kirana.servers.customers import history

mcp = FastMCP("orders")
MEMBER_DISCOUNT = 0.05
QC_FILE = Path(__file__).resolve().parents[2] / "catalog" / "quickcommerce_prices.csv"
QC_FEE_BELOW, QC_FEE = 99, 30   # Zepto: Rs 30 delivery fee on orders below Rs 99 (reported Nov 2025)


def qc_snapshot() -> dict:
    import csv
    return {r["sku"]: r for r in csv.DictReader(open(QC_FILE, encoding="utf-8"))} if QC_FILE.exists() else {}


def qc_compare(lines) -> dict | None:
    """Same items, same pack, on quick commerce (price snapshot) + its small-order fee vs our bill."""
    import csv
    if not QC_FILE.exists():
        return None
    snap = {r["sku"]: r for r in csv.DictReader(open(QC_FILE, encoding="utf-8"))}
    ours = qc = 0.0
    matched = []
    for l in lines:
        r = snap.get(l["sku"])
        if r:
            ours += l["qty"] * l["unit_price"]; qc += l["qty"] * float(r["qc_price"]); matched.append(l["sku"])
    if not matched:
        return None
    fee = QC_FEE if qc < QC_FEE_BELOW else 0
    return {"items_compared": len(matched), "ours": round(ours), "qc_items": round(qc), "qc_fee": fee,
            "qc_total": round(qc + fee), "saving": round(qc + fee - ours), "source": "Zepto price snapshot 10 Dec 2026 + Rs 30 fee below Rs 99"}
SHOP = "Lakshmi Akka Store"


def _fmt_qty(q: float) -> str:
    return str(int(q)) if float(q).is_integer() else str(q)


def cart(conn, session_id: str) -> tuple[list[dict], int]:
    rows = [dict(r) for r in conn.execute(
        "SELECT c.sku, p.name, c.qty, p.unit_price, p.category FROM carts c JOIN products p ON p.sku=c.sku "
        "WHERE c.session_id=? ORDER BY p.name", (session_id,))]
    for r in rows:
        r["line_total"] = round(r["qty"] * r["unit_price"])
    return rows, sum(r["line_total"] for r in rows)


GENERIC = {"biscuit", "biscuits", "बिस्कुट", "பிஸ்கட்", "biskut", "chips", "namkeen", "noodles", "snacks"}


def _resolve(conn, query: str, session_id: str):
    """Returns (product or None, how, candidates). Handles 'the biscuit I bought last time' via purchase history."""
    products = db.products(conn)
    cust = db.session_customer(conn, session_id) if session_id else None
    _, rest = parse_qty(strip_history_words(query))
    core = rest or strip_history_words(query) or query
    cat = category_of(query)
    generic_only = bool(set(normalise(core).split()) and set(normalise(core).split()) <= GENERIC)
    if cust and cat and (wants_history(query) or generic_only):
        rows = history(conn, cust["customer_id"], cat)
        if rows:
            p = next(p for p in products if p["sku"] == rows[0]["sku"])
            return p, f"from {cust['name']}'s history (last bought {rows[0]['created_at'][:10]})", []
    m = match_product(core, products)
    if not m:
        return None, "no match", []
    return m[0][0], "matched", [p["name"] for p, _ in m[1:]]


@mcp.tool()
def add_items(items: list[dict], session_id: str = "") -> dict:
    """Add items to the customer's order. items = [{"query": words exactly as the customer said, e.g. "doodh", "woh wala biscuit jo pichli baar liya tha", "qty": number}].
    Handles out-of-stock (returns alternatives), low stock, and 'the one I bought last time' (uses purchase history)."""
    try:
        conn = db.connect()
        with conn:
            db.ensure_session(conn, session_id)
        results = []
        for it in items:
            if isinstance(it, str):
                it = {"query": it}
            query = str(it.get("query") or it.get("item") or it.get("name") or "").strip()
            pq, rest = parse_qty(query)
            qty = it.get("qty") or it.get("quantity")
            try:
                qty = float(qty) if qty not in (None, "") else (pq or 1.0)
            except (TypeError, ValueError):
                qty = pq or 1.0
            p, how, others = _resolve(conn, query, session_id)
            if not p:
                with conn:
                    cust = db.session_customer(conn, session_id)
                    conn.execute("INSERT INTO missed_demand(date, query, customer_id) VALUES(?,?,?)",
                                 (db.now().date().isoformat(), query, cust["customer_id"] if cust else None))
                r = {"query": query, "status": "not_stocked", "message": f"'{query}' is not available in the shop (logged)."}
                cat = category_of(query)
                if cat:  # e.g. an unrecognised kind of milk: offer what we do have in that category
                    alts = [{"sku": a["sku"], "name": a["name"], "pack": a["pack"], "price": a["unit_price"], "stock": a["stock"]}
                            for a in (dict(x) for x in conn.execute("SELECT * FROM products WHERE category=? AND stock>0 ORDER BY unit_price", (cat,)))][:2]
                    if alts:
                        r["alternatives"] = alts
                        r["message"] += f" We have {alts[0]['name']} ₹{alts[0]['price']}."
                results.append(r)
                continue
            qty = pack_qty_fix(query, qty, p)
            in_cart = conn.execute("SELECT qty FROM carts WHERE session_id=? AND sku=?", (session_id, p["sku"])).fetchone()
            have = in_cart["qty"] if in_cart else 0
            if p["stock"] <= 0:
                with conn:   # demand while out of stock: drives restock priority (supplier.reorder_suggestions)
                    cust = db.session_customer(conn, session_id)
                    conn.execute("INSERT INTO stockout_demand(date, sku, qty, customer_id) VALUES(?,?,?,?)",
                                 (db.now().date().isoformat(), p["sku"], qty, cust["customer_id"] if cust else None))
                alts = alternatives(conn, p["sku"])
                results.append({"query": query, "status": "out_of_stock", "sku": p["sku"], "name": p["name"],
                                "alternatives": alts,
                                "message": f"{p['name']} is out of stock." + (f" Alternative: {alts[0]['name']} ₹{alts[0]['price']}." if alts else "")})
                continue
            add = qty
            status = "added"
            if have + qty > p["stock"]:
                add = max(0, p["stock"] - have)
                status = "partial"
            if add > 0:
                with conn:
                    conn.execute("INSERT INTO carts(session_id, sku, qty) VALUES(?,?,?) ON CONFLICT(session_id, sku) "
                                 "DO UPDATE SET qty = qty + excluded.qty", (session_id, p["sku"], add))
            r = {"query": query, "status": status, "sku": p["sku"], "name": p["name"], "qty": add, "price": p["unit_price"], "how": how}
            if status == "partial" and add <= 0:   # nothing more to give: say it plainly, never "only 0 … added 0"
                alts = alternatives(conn, p["sku"])
                if have > 0:
                    r.update(status="already", qty=0, message=f"{_fmt_qty(have)} {p['name']} already in the order; that is all we have.")
                else:
                    r.update(status="out_of_stock", alternatives=alts,
                             message=f"{p['name']} is out of stock." + (f" Alternative: {alts[0]['name']} ₹{alts[0]['price']}." if alts else ""))
                results.append(r)
                continue
            if status == "partial":
                r["alternatives"] = alternatives(conn, p["sku"])
                r["message"] = f"Only {_fmt_qty(p['stock'])} {p['name']} in stock; added {_fmt_qty(add)}." + \
                    (f" Alternative: {r['alternatives'][0]['name']} ₹{r['alternatives'][0]['price']}." if r["alternatives"] else "")
            else:
                r["message"] = f"Added {_fmt_qty(add)} x {p['name']} (₹{p['unit_price']})" + (f", {how}" if how.startswith("from") else "")
            results.append(r)
        lines, total = cart(conn, session_id)
        return {"ok": True, "results": results, "cart_total": total,
                "message": " ".join(r["message"] for r in results) + f" Cart total ₹{total}."}
    except Exception as e:
        return {"ok": False, "message": f"add_items failed: {e}"}


@mcp.tool()
def remove_item(query: str, session_id: str = "") -> dict:
    """Remove an item from the current order (e.g. 'doodh cancel karo' -> query 'doodh')."""
    try:
        conn = db.connect()
        lines, _ = cart(conn, session_id)
        if not lines:
            return {"ok": False, "message": "The order is empty."}
        cart_products = [dict(r) for r in conn.execute(
            "SELECT p.* FROM carts c JOIN products p ON p.sku=c.sku WHERE c.session_id=?", (session_id,))]
        _, rest = parse_qty(query)
        m = match_product(rest or query, cart_products, threshold=70)
        target = m[0][0] if m else None
        if not target:  # 'doodh' when the cart holds the Amul substitute: same category
            full = match_product(rest or query, db.products(conn))
            cat = full[0][0]["category"] if full else category_of(query)
            target = next((p for p in cart_products if p["category"] == cat), None)
        if not target:
            return {"ok": False, "message": f"'{query}' is not in the order."}
        with conn:
            conn.execute("DELETE FROM carts WHERE session_id=? AND sku=?", (session_id, target["sku"]))
        lines, total = cart(conn, session_id)
        return {"ok": True, "removed": target["name"], "cart_total": total, "message": f"Removed {target['name']}. Cart total ₹{total}."}
    except Exception as e:
        return {"ok": False, "message": f"remove failed: {e}"}


@mcp.tool()
def view_order(session_id: str = "") -> dict:
    """Show the current order: lines, quantities and total."""
    try:
        lines, total = cart(db.connect(), session_id)
        return {"ok": True, "lines": [{k: l[k] for k in ("sku", "name", "qty", "unit_price", "line_total")} for l in lines], "total": total,
                "message": ("; ".join(f"{_fmt_qty(l['qty'])} x {l['name']} = ₹{l['line_total']}" for l in lines) or "Empty order") + f". Total ₹{total}."}
    except Exception as e:
        return {"ok": False, "message": f"failed: {e}"}


def _receipt(order_id, created, cust, lines, total, mode, bal_before, bal_after) -> str:
    out = [SHOP, "Bengaluru", "-" * 36, f"Bill: {order_id}", f"Date: {created[:16].replace('T', ' ')}"]
    if cust:
        out.append(f"Customer: {cust['name']} ({cust['customer_id']})")
    out.append("-" * 36)
    for l in lines:
        out.append(f"{_fmt_qty(l['qty']):>4} x {l['name'][:22]:<22} {l['line_total']:>5}")
    out += ["-" * 36, f"TOTAL{'':>24}Rs {total}", f"Payment: {mode.upper()}"]
    if mode == "udhaar":
        out.append(f"Udhaar: Rs {bal_before} -> Rs {bal_after}")
    out += ["-" * 36, "Dhanyavaad! Phir aaiye. - Lakshmi Akka"]
    return "\n".join(out)


@mcp.tool()
def place_order(payment_mode: str, session_id: str = "") -> dict:
    """Place the order and bill it. payment_mode: 'cash', 'upi' or 'udhaar' (khaate mein / kanakkula / on credit).
    Only call after the customer confirms the order and says how they will pay."""
    try:
        mode = normalise(payment_mode)
        mode = {"credit": "udhaar", "khata": "udhaar", "khaate": "udhaar", "account": "udhaar", "kanakku": "udhaar",
                "kanakkula": "udhaar", "gpay": "upi", "phonepe": "upi", "paytm": "upi", "online": "upi"}.get(mode, mode)
        if mode not in ("cash", "upi", "udhaar"):
            return {"ok": False, "message": "payment_mode must be cash, upi or udhaar."}
        conn = db.connect()
        lines, total = cart(conn, session_id)
        if not lines:
            return {"ok": False, "message": "The order is empty, nothing to bill."}
        cust = db.session_customer(conn, session_id)
        matched = []
        if cust and cust.get("subscribed"):   # Lakshmi Akka membership: price match with quick commerce, no fees
            snap = qc_snapshot()
            for l in lines:
                r = snap.get(l["sku"])
                if r and float(r["qc_price"]) < l["unit_price"]:
                    matched.append({"sku": l["sku"], "name": l["name"], "was": l["unit_price"], "now": int(float(r["qc_price"]))})
                    l["unit_price"] = int(float(r["qc_price"]))
                    l["line_total"] = round(l["qty"] * l["unit_price"])
            total = sum(l["line_total"] for l in lines)
        gross = total
        member = bool(cust and cust.get("subscribed"))
        discount = round(gross * MEMBER_DISCOUNT) if member else 0          # Lakshmi Akka members: 5% off every bill
        total = gross - discount
        could_save = 0 if member else round(gross * MEMBER_DISCOUNT)       # what a subscription would have saved
        with conn:
            for l in lines:
                st = conn.execute("SELECT stock FROM products WHERE sku=?", (l["sku"],)).fetchone()["stock"]
                if st < l["qty"]:
                    return {"ok": False, "message": f"Only {st} {l['name']} left now; please change the order."}
            bal_before = cust["udhaar_balance"] if cust else 0
            bal_after = bal_before
            if mode == "udhaar":
                if not cust:
                    return {"ok": False, "message": "Udhaar needs a known customer. Ask their name first."}
                if cust["credit_limit"] is None:
                    return {"ok": False, "refused": "no_credit", "message": f"{cust['name']} has no udhaar account. Please pay by cash or UPI."}
                room = cust["credit_limit"] - bal_before
                if total > room:
                    return {"ok": False, "refused": "over_limit", "credit_room": room,
                            "message": f"Total ₹{total} is over {cust['name']}'s udhaar room of ₹{room} (limit ₹{cust['credit_limit']}, owes ₹{bal_before}). Pay cash/UPI or reduce the order."}
                bal_after = bal_before + total
                conn.execute("UPDATE customers SET udhaar_balance=? WHERE customer_id=?", (bal_after, cust["customer_id"]))
            n = conn.execute("SELECT COUNT(*) FROM orders WHERE order_id LIKE 'ORD-%'").fetchone()[0] + 1
            oid = f"ORD-{n:04d}"
            created = db.now().isoformat()
            conn.execute("INSERT INTO orders VALUES(?,?,?,?,?,?)", (oid, cust["customer_id"] if cust else None, created, mode, total, "placed"))
            for l in lines:
                conn.execute("INSERT INTO order_items VALUES(?,?,?,?)", (oid, l["sku"], l["qty"], l["unit_price"]))
                conn.execute("UPDATE products SET stock = stock - ? WHERE sku=?", (l["qty"], l["sku"]))
            conn.execute("DELETE FROM carts WHERE session_id=?", (session_id,))
        receipt = _receipt(oid, created, cust, lines, total, mode, bal_before, bal_after)
        if discount:
            receipt += f"\nMember discount 5%: -Rs {discount} (items Rs {gross})"
        qc = qc_compare(lines)
        if qc and discount:   # members paid 5% less: count their share of the discount in the comparison
            share = round(discount * qc["ours"] / gross) if gross else 0
            qc["ours"] -= share; qc["saving"] += share
        if cust and cust.get("subscribed"):
            receipt += "\nLakshmi Akka member: price-matched, no delivery / handling / platform fee." + (
                "".join(f"\n  {m['name'][:22]}: Rs {m['was']} -> Rs {m['now']}" for m in matched))
        if qc and qc["saving"] > 0:
            receipt += (f"\nYou saved Rs {qc['saving']} vs quick commerce on {qc['items_compared']} items."
                        "\nNo convenience fee, platform fee or hidden charges."
                        "\nThank you for choosing Lakshmi Akka Store!")
        return {"ok": True, "order_id": oid, "total": total, "payment_mode": mode,
                "lines": [{k: l[k] for k in ("sku", "name", "qty", "unit_price", "line_total")} for l in lines],
                "customer": cust["name"] if cust else None, "udhaar_before": bal_before, "udhaar_after": bal_after,
                "receipt": receipt, "quick_commerce": qc, "member": member, "price_matched": matched, "gross": gross, "member_discount": discount, "could_save": could_save,
                "message": f"Order {oid} placed. Total ₹{total}, {mode}." + (f" Udhaar ₹{bal_before} -> ₹{bal_after}." if mode == "udhaar" else "")}
    except Exception as e:
        return {"ok": False, "message": f"place_order failed: {e}"}


@mcp.tool()
def daily_summary() -> dict:
    """Shopkeeper: today's orders, revenue and udhaar given."""
    try:
        conn = db.connect()
        today = db.now().date().isoformat()
        rows = [dict(r) for r in conn.execute("SELECT * FROM orders WHERE created_at LIKE ? AND status='placed'", (today + "%",))]
        rev = sum(r["total"] for r in rows)
        ud = sum(r["total"] for r in rows if r["payment_mode"] == "udhaar")
        return {"ok": True, "orders": len(rows), "revenue": rev, "udhaar_given": ud,
                "message": f"Today: {len(rows)} orders, ₹{rev} sales, ₹{ud} on udhaar, ₹{rev - ud} collected."}
    except Exception as e:
        return {"ok": False, "message": f"failed: {e}"}


if __name__ == "__main__":
    mcp.run()
