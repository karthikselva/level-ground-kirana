"""Writes the shop's Google Sheet through the Google Sheets MCP server: Products, Customers, Orders (with readable slugs,
real names and names on orders) and Tests (every test, built-in + custom, with romanised and English translations).
Needs SERVICE_ACCOUNT_PATH and KIRANA_SHEET_ID; the service account must be an Editor on that one sheet.
Run:  uv run python scripts/create_sheet_via_mcp.py"""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.stdout.reconfigure(encoding="utf-8")
from kirana import db, sheets, testsui

sid = os.environ.get("KIRANA_SHEET_ID") or db.SHEET_ID
if not sid:
    sys.exit("Set KIRANA_SHEET_ID (and SERVICE_ACCOUNT_PATH).")
prods, custs, orders = db.local_seed()
tabs = [("Products", db.PRODUCT_COLS, prods), ("Customers", db.CUSTOMER_COLS, custs), ("Orders", db.ORDER_COLS, orders)]
ALLOW = {"Products", "Customers", "Orders", "Tests"}   # this setup script may write the shop tabs; the app may only write Tests
for title, cols, rows in tabs:
    data = [cols] + [[("" if r.get(c) is None else r.get(c)) for c in cols] for r in rows]
    n = sheets.write_tab_sync(sid, title, data, allow=ALLOW)
    print(f"{title}: wrote {n} rows ({len(cols)} columns)", flush=True)
n = sheets.write_tab_sync(sid, "Tests", testsui.tests_rows(), allow=ALLOW)
print(f"Tests: wrote {n} rows")
print("https://docs.google.com/spreadsheets/d/" + sid)
