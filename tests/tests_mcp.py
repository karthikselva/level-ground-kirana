import sys as _s; from pathlib import Path as _P; _s.path.insert(0, str(_P(__file__).resolve().parents[1]))
import sys, asyncio, json; sys.stdout.reconfigure(encoding="utf-8")
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from kirana import db
PY = sys.executable
async def main():
    db.reset()
    async with AsyncExitStack() as st:
        S = {}
        for name in ("inventory", "orders", "customers", "supplier"):
            r, w = await st.enter_async_context(stdio_client(StdioServerParameters(command=PY, args=[f"kirana/servers/{name}.py"])))
            s = await st.enter_async_context(ClientSession(r, w)); await s.initialize(); S[name] = s
            print(name, [t.name for t in (await s.list_tools()).tools])
        async def call(srv, tool, args):
            res = await S[srv].call_tool(tool, args)
            d = json.loads(res.content[0].text); print(f"{tool}: {d.get('message','')[:300]}"); return d
        await call("customers", "find_customer", {"name_or_phone": "Sharma ji", "session_id": "t"})
        await call("orders", "add_items", {"items": [{"query": "Maggi", "qty": 2}, {"query": "doodh", "qty": 1}, {"query": "woh wala biscuit jo pichli baar liya tha", "qty": 1}], "session_id": "t"})
        await call("orders", "add_items", {"items": [{"query": "Amul", "qty": 1}], "session_id": "t"})
        d = await call("orders", "place_order", {"payment_mode": "udhaar", "session_id": "t"})
        print(d.get("receipt"))
        await call("customers", "find_customer", {"name_or_phone": "Lakshmi", "session_id": "t2"})
        await call("orders", "add_items", {"items": [{"query": "rendu Maggi"}, {"query": "oru paal"}, {"query": "pona thadava vaangina biscuit"}], "session_id": "t2"})
        await call("orders", "add_items", {"items": [{"query": "Amul paal", "qty": 1}], "session_id": "t2"})
        await call("orders", "place_order", {"payment_mode": "kanakkula", "session_id": "t2"})
        await call("customers", "find_customer", {"name_or_phone": "Rahul", "session_id": "t3"})
        await call("orders", "add_items", {"items": [{"query": "Dark Fantasy", "qty": 10}], "session_id": "t3"})
        await call("orders", "place_order", {"payment_mode": "udhaar", "session_id": "t3"})
        await call("orders", "add_items", {"items": [{"query": "10 Bourbon", "qty": 10}, {"query": "Amul Kool", "qty": 1}], "session_id": "t4"})
        await call("orders", "remove_item", {"query": "doodh", "session_id": "t4"})
        await call("inventory", "low_stock_report", {})
        await call("supplier", "reorder_suggestions", {})
        await call("supplier", "draft_reorder", {"supplier_id": ""})
        await call("inventory", "update_stock", {"item": "Maggi", "qty": 24})
        await call("customers", "record_payment", {"customer": "Sharma ji", "amount": 300})
        await call("orders", "daily_summary", {})
        await call("inventory", "search_products", {"query": "சர்க்கரை"})
        print((await S["inventory"].read_resource("kirana://stock/low")).contents[0].text[:200])
    c = db.connect()
    print("CHECK MAG-70 stock", c.execute("select stock from products where sku='MAG-70'").fetchone()[0])
asyncio.run(main())
