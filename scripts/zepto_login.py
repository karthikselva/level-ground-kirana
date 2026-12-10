"""One-time Zepto MCP login (phone + OTP in your browser), then lists Zepto's tools and runs one read-only search.
Run:  uv run python scripts/zepto_login.py      Token file: ~/.kirana/zepto_oauth.json (outside the repo)."""
import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.stdout.reconfigure(encoding="utf-8")
from kirana import zepto


async def main():
    tools = await zepto.list_tools(interactive=True)
    print(f"\nLogged in. Zepto MCP exposes {len(tools)} tools:")
    for t in tools:
        flag = "read-only OK" if t in zepto.safe_tools(tools) else "BLOCKED (never called)"
        print(f"  - {t['name']}: {flag} | {t['description'][:90]}")
    r = await zepto.search("maggi masala 70g")
    print("\nTest search 'maggi masala 70g' via", r.get("tool"), "->", (r.get("text") or r.get("message", ""))[:600])


asyncio.run(main())
