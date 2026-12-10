"""Writes data/lakshmi_akka_store.xlsx with three tabs (Products, Customers, Orders) to upload to Google Drive.
Run: uv run --with openpyxl python scripts/export_sheet.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import Workbook
from kirana import db

prods, custs, orders = db.local_seed()
wb = Workbook()
for i, (title, cols, rows) in enumerate([("Products", db.PRODUCT_COLS, prods), ("Customers", db.CUSTOMER_COLS, custs),
                                         ("Orders", db.ORDER_COLS, orders)]):
    ws = wb.active if i == 0 else wb.create_sheet()
    ws.title = title
    ws.append(cols)
    for r in rows:
        ws.append([r.get(c, "") for c in cols])
    ws.freeze_panes = "A2"
out = Path(__file__).resolve().parents[1] / "data" / "lakshmi_akka_store.xlsx"
wb.save(out)
print("wrote", out, {"Products": len(prods), "Customers": len(custs), "Orders rows": len(orders)})
