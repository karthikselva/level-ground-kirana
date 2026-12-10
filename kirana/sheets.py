"""Reads the shop's Products / Customers / Orders tabs through a real third-party MCP server:
mcp-google-sheets (xing5, PyPI, pinned), started over stdio with ONLY read tools enabled.

Auth: the server tries a service account (SERVICE_ACCOUNT_PATH), then OAuth, then Google Application Default Credentials.
Needs (created by the shop owner, never by the app):
  SERVICE_ACCOUNT_PATH  Google service-account JSON key (Sheets + Drive APIs enabled)
  KIRANA_SHEET_ID       the spreadsheet ID, shared with the service account's client_email
Turn on with KIRANA_SHEETS_MCP=1. Any failure falls back to the next source (see db.load_seed)."""
import asyncio, json, os, shutil

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PACKAGE = os.environ.get("SHEETS_MCP_PACKAGE", "mcp-google-sheets==0.6.3")
READ_ONLY_TOOLS = "get_sheet_data,list_sheets"   # update_cells / add_rows etc. are never exposed
TABS = ("Products", "Customers", "Orders")
LAST_WIRE: list[dict] = []                        # one entry per tools/call: arguments, rows, ms, raw JSON-RPC request + result
LAST_TOOLS: list[str] = []                        # tools the server exposed (proves read-only)


def _trim(m: dict, keep: int = 3) -> dict:
    """Copy of a JSON-RPC message with long cell arrays cut to the first rows (the log stays readable)."""
    import copy
    m = copy.deepcopy(m)
    res = m["msg"].get("result")
    if isinstance(res, dict):
        for c in res.get("content", []) or []:
            if isinstance(c, dict) and isinstance(c.get("text"), str) and len(c["text"]) > 600:
                c["text"] = c["text"][:600] + f"… ({len(c['text'])} chars)"
        sc = res.get("structuredContent")
        if isinstance(sc, dict):
            for vr in (sc.get("result") or {}).get("valueRanges", []) or []:
                if isinstance(vr.get("values"), list) and len(vr["values"]) > keep:
                    n = len(vr["values"])
                    vr["values"] = vr["values"][:keep] + [[f"… {n - keep} more rows"]]
    return m


def _rows(values: list[list]) -> list[dict]:
    if not values:
        return []
    head = [str(h).strip() for h in values[0]]
    return [{h: (r[i] if i < len(r) else "") for i, h in enumerate(head)} for r in values[1:] if any(str(c).strip() for c in r)]


async def read_tabs(sheet_id: str) -> dict[str, list[dict]]:
    import time
    from .agent import _Tap, WIRE
    env = {**os.environ, "ENABLED_TOOLS": READ_ONLY_TOOLS}
    params = StdioServerParameters(command=shutil.which("uvx") or "uvx", args=["--from", PACKAGE, "--with", "mcp<2", "mcp-google-sheets"], env=env)
    out: dict[str, list[dict]] = {}
    LAST_WIRE.clear()
    async with stdio_client(params) as (r, w):
        async with ClientSession(_Tap(r, "google-sheets", "in"), _Tap(w, "google-sheets", "out")) as s:
            await s.initialize()
            names = {t.name for t in (await s.list_tools()).tools}
            LAST_TOOLS[:] = sorted(names)
            assert "get_sheet_data" in names and not names - set(READ_ONLY_TOOLS.split(",")), f"unexpected tools {names}"
            for tab in TABS:
                args = {"spreadsheet_id": sheet_id, "sheet": tab}
                i0, t0 = len(WIRE), time.time()
                res = await s.call_tool("get_sheet_data", args)
                ms = int((time.time() - t0) * 1000)
                wire = [m for m in WIRE[i0:] if m["server"] == "google-sheets"]
                wire = [_trim(m) for m in wire]
                text = res.content[0].text if res.content else "{}"
                if res.isError:
                    raise RuntimeError(f"get_sheet_data({tab}) failed: {text[:200]}")
                data = json.loads(text)
                if isinstance(data, dict) and "valueRanges" in data:      # mcp-google-sheets 0.6.x returns a batchGet result
                    values = [row for vr in data["valueRanges"] for row in vr.get("values", [])]
                elif isinstance(data, dict):
                    values = data.get("values", [])
                else:
                    values = data
                out[tab] = _rows(values or [])
                if not out[tab]:   # never seed an empty shop from a bad read: fail and let db.load_seed fall back
                    raise RuntimeError(f"tab {tab} came back empty")
                LAST_WIRE.append({"tool": "get_sheet_data", "arguments": args, "rows": len(out[tab]), "ms": ms, "wire": wire})
    return out


def read_tabs_sync(sheet_id: str) -> dict[str, list[dict]]:
    """Works from plain code and from inside a running event loop (runs on its own thread then)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(read_tabs(sheet_id))
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(1) as ex:
        return ex.submit(lambda: asyncio.run(read_tabs(sheet_id))).result(timeout=120)


# ---------------- writing (only the Tests tab from the app; shop tabs only from scripts/create_sheet_via_mcp.py) ----------------
WRITE_TOOLS = "list_sheets,create_sheet,update_cells"
APP_WRITABLE = {"Tests"}


def _col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


async def write_tab(sheet_id: str, tab: str, rows: list[list], allow: set | None = None) -> int:
    allow = allow or APP_WRITABLE
    if tab not in allow:
        raise PermissionError(f"the app may not write the '{tab}' tab")
    env = {**os.environ, "ENABLED_TOOLS": WRITE_TOOLS}
    params = StdioServerParameters(command=shutil.which("uvx") or "uvx", args=["--from", PACKAGE, "--with", "mcp<2", "mcp-google-sheets"], env=env)
    width = max(len(r) for r in rows)
    data = [[("" if c is None else c) for c in r] + [""] * (width - len(r)) for r in rows] + [[""] * width for _ in range(30)]   # blank tail clears old rows
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            res = await s.call_tool("list_sheets", {"spreadsheet_id": sheet_id})
            sc = getattr(res, "structuredContent", None) or {}
            existing = sc.get("result") if isinstance(sc.get("result"), list) else None
            if existing is None:   # plain-text answer: one name per item / line
                text = "\n".join(getattr(c, "text", "") for c in res.content or [])
                try:
                    existing = json.loads(text)
                except json.JSONDecodeError:
                    existing = [t.strip(' "[],') for t in text.replace(",", "\n").splitlines() if t.strip(' "[],')]
            if tab not in (existing or []):
                await s.call_tool("create_sheet", {"spreadsheet_id": sheet_id, "title": tab})
            res = await s.call_tool("update_cells", {"spreadsheet_id": sheet_id, "sheet": tab, "range": f"A1:{_col(width)}{len(data)}", "data": data})
            if res.isError:
                raise RuntimeError(res.content[0].text[:200] if res.content else "update_cells failed")
    return len(rows)


def write_tab_sync(sheet_id: str, tab: str, rows: list[list], allow: set | None = None) -> int:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(write_tab(sheet_id, tab, rows, allow))
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(1) as ex:
        return ex.submit(lambda: asyncio.run(write_tab(sheet_id, tab, rows, allow))).result(timeout=120)
