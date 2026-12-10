"""Developer-mode views: per-turn flow diagram (SVG), full event log with raw MCP JSON-RPC, static architecture diagram."""
import html
import json

# component boxes: id -> (x, y, w, h, title, subtitle, colour)
BOX = {
    "customer":  (16, 228, 132, 100, "Customer", "browser · mic · speaker", "#64748b"),
    "stt":       (178, 96, 166, 84, "Speech-to-text", "faster-whisper", "#0891b2"),
    "tts":       (178, 382, 166, 84, "Text-to-speech", "Kokoro (hi) · Piper (ta, en)", "#0891b2"),
    "host":      (372, 190, 172, 170, "Agent host", "MCP client · loop · guardrails", "#7c3aed"),
    "compose":   (372, 396, 172, 70, "Reply composer", "tool results → language", "#7c3aed"),
    "llm":       (588, 12, 214, 80, "LLM (Ollama)", "", "#db2777"),
    "policy":    (372, 12, 172, 76, "MCP · policy", "role → allowed actions · check every call", "#dc2626"),
    "inventory": (588, 108, 214, 64, "MCP · inventory", "search · alternatives · stock", "#16a34a"),
    "orders":    (588, 180, 214, 64, "MCP · orders", "cart · bill · udhaar", "#16a34a"),
    "customer-memory": (588, 252, 214, 64, "MCP · customer-memory", "identify · history · payments", "#16a34a"),
    "supplier":  (588, 324, 214, 64, "MCP · supplier", "reorder · supplier message", "#16a34a"),
    "filesystem": (588, 404, 214, 64, "MCP · filesystem", "@modelcontextprotocol (Node)", "#ca8a04"),
    "sqlite":    (846, 170, 134, 200, "SQLite", "kirana.db (WAL)", "#475569"),
    "bills":     (846, 404, 134, 64, "bills/", "receipts .txt", "#475569"),
    "google-sheets": (588, 484, 214, 64, "MCP · google-sheets", "mcp-google-sheets (read-only)", "#ca8a04"),
    "gsheet":    (846, 484, 134, 64, "Google Sheet", "Products · Customers · Orders", "#475569"),
    "zepto":     (588, 564, 214, 64, "MCP · Zepto", "read-only search (OAuth)", "#ca8a04"),
    "zeptoapi":  (846, 564, 134, 64, "Zepto dark store", "live prices near the shop", "#475569"),
}
# Measured on the i3 laptop (benchmarks/ram.json, process RSS): RAM and how hard each part works the CPU during a turn.
RES = {
    "customer": ("browser tab", None),
    "stt": ("190 MB base · 320 MB small", "HIGH 2–8 s"),
    "tts": ("Kokoro 380 MB · Piper 95 MB", "HIGH hi · LOW ta/en"),
    "host": ("app process 1.3 GB incl. voice models", "LOW"),
    "compose": ("in host", "LOW"),
    "llm": ("2.4 GB (qwen3:1.7b, 8K ctx)", "HIGH 4 threads"),
    "policy": ("60 MB", "LOW"), "inventory": ("65 MB", "LOW"), "orders": ("65 MB", "LOW"), "customer-memory": ("65 MB", "LOW"), "supplier": ("65 MB", "LOW"),
    "filesystem": ("65 MB (Node)", "LOW"),
    "sqlite": ("<5 MB · file", "LOW"),
    "bills": ("disk", None),
    "google-sheets": ("≈65 MB, only at start / reset", "LOW"),
    "gsheet": ("in Google Drive", None),
    "zepto": ("remote server · ≈3-5 s per bill", "LOW"),
    "zeptoapi": ("internet", None),
}
LOAD_COL = {"HIGH": "#ef4444", "MED": "#f59e0b", "LOW": "#22c55e"}
W, H = 990, 640


def _c(b, side):
    x, y, w, h = BOX[b][:4]
    return {"l": (x, y + h / 2), "r": (x + w, y + h / 2), "t": (x + w / 2, y), "b": (x + w / 2, y + h)}[side]


def _anchor(a, b):
    ax, ay, aw, ah = BOX[a][:4]
    bx, by, bw, bh = BOX[b][:4]
    def clamp(v, lo, hi):
        return max(lo + 10, min(hi - 10, v))
    if bx >= ax + aw:   # b is to the right: leave a at the height of b's centre (so arrows from a tall box fan out)
        return (ax + aw, clamp(by + bh / 2, ay, ay + ah)), (bx, clamp(ay + ah / 2, by, by + bh))
    if ax >= bx + bw:
        return (ax, clamp(by + bh / 2, ay, ay + ah)), (bx + bw, clamp(ay + ah / 2, by, by + bh))
    if by >= ay + ah:
        return _c(a, "b"), _c(b, "t")
    return _c(a, "t"), _c(b, "b")


def hops(events, user_text="", typed=True):
    """Turn events -> ordered hops (src, dst, label, kind)."""
    out = []
    if typed and user_text:
        out.append(("customer", "host", f"typed: {user_text}", "text"))
    for e in events:
        t, n = e.get("type"), e.get("name", "")
        if t == "tool" and e.get("server") == "speech":
            if n.startswith("whisper"):
                out.append(("customer", "stt", "audio (push-to-talk)", "audio"))
                out.append(("stt", "host", f"heard: {e.get('result', '')}", "text"))
            elif n == "tts":
                out.append(("compose", "tts", f"speak: {e.get('result', '')}", "text"))
                out.append(("tts", "customer", f"audio ({e.get('ms', 0)} ms to synthesise)", "audio"))
        elif t == "llm":
            d = e.get("detail") or {}
            out.append(("host", "llm", f"chat: {d.get('messages_in', '?')} msgs + {len(d.get('tools_offered', []))} tools", "llm"))
            calls = d.get("tool_calls") or []
            back = ", ".join(f"{c['name']}({json.dumps(c.get('arguments', {}), ensure_ascii=False)[:60]})" for c in calls) or f"text: {d.get('text', '')[:80]}"
            out.append(("llm", "host", f"{back}  [{e.get('ms', 0)} ms]", "llm"))
        elif t == "tool":
            srv = e.get("server")
            if srv not in BOX:
                continue
            args = {k: v for k, v in (e.get("args") or {}).items() if k != "by"}
            who = " (host guardrail)" if e.get("by") == "host" else ""
            out.append(("host", srv, f"tools/call {n}({json.dumps(args, ensure_ascii=False)[:90]}){who}", "mcp"))
            if srv == "filesystem":
                out.append(("filesystem", "bills", f"write {args.get('path', '')}", "data"))
            elif srv == "zepto":
                out.append(("zepto", "zeptoapi", f"{n} at the store serving the shop", "data"))
            elif srv == "policy":
                pass   # rules only, no shop data
            elif srv == "google-sheets":
                out.append(("google-sheets", "gsheet", f"Sheets API values.batchGet ({args.get('sheet', '')})", "data"))
            else:
                out.append((srv, "sqlite", "SQL read/write", "data"))
            out.append((srv, "host", f"result: {e.get('result', '')[:110]}  [{e.get('ms', 0)} ms]", "mcp"))
        elif t == "seed":
            out.append(("host", "sqlite", f"seed SQLite: {e.get('result', '')}", "data"))
        elif t == "compose":
            out.append(("host", "compose", f"tool results → {e.get('args', {}).get('lang', '')}", "text"))
            out.append(("compose", "customer", f"reply: {e.get('result', '')}", "text"))
    return out


COL = {"text": "#7c3aed", "audio": "#0891b2", "llm": "#db2777", "mcp": "#16a34a", "data": "#64748b"}


def _res_line(bid, x, y, w, h):
    ram, load = RES.get(bid, ("", None))
    if not ram and not load:
        return ""
    lvl = (load or "").split()[0] if load else ""
    col = LOAD_COL.get(lvl, "currentColor")
    if h < 80:   # short boxes: RAM and CPU on one line so nothing spills past the border
        t = (f'<text x="{x + w / 2}" y="{y + 54}" text-anchor="middle" font-size="9.5" fill="currentColor" opacity="0.85">RAM {html.escape(ram)}'
             + (f' · <tspan font-weight="700" fill="{col}">CPU {html.escape(load)}</tspan>' if load else "") + '</text>')
        return t
    t = f'<text x="{x + w / 2}" y="{y + 54}" text-anchor="middle" font-size="9.5" fill="currentColor" opacity="0.85">RAM {html.escape(ram)}</text>'
    if load:
        t += f'<text x="{x + w / 2}" y="{y + 68}" text-anchor="middle" font-size="9.5" font-weight="700" fill="{col}">CPU {html.escape(load)}</text>'
    return t


SUBS: dict = {}   # live subtitles per box (set by the app from the current settings)


def flow_svg(events, user_text="", typed=True, llm_name="", hs=None):
    hs = hs if hs is not None else hops(events, user_text, typed)
    pair_count: dict = {}
    arrows, labels = [], []
    for i, (a, b, label, kind) in enumerate(hs, 1):
        if a not in BOX or b not in BOX:
            continue
        key = tuple(sorted((a, b)))
        k = pair_count.get(key, 0)
        pair_count[key] = k + 1
        (x1, y1), (x2, y2) = _anchor(a, b)
        off = (k - 1.5) * 7
        if abs(x2 - x1) > abs(y2 - y1):
            y1 += off; y2 += off
        else:
            x1 += off; x2 += off
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        bend = 18 if a < b else -18
        cx, cy = (mx, my + bend) if abs(x2 - x1) > abs(y2 - y1) else (mx + bend, my)
        c = COL[kind]
        arrows.append(f'<path d="M{x1:.0f},{y1:.0f} Q{cx:.0f},{cy:.0f} {x2:.0f},{y2:.0f}" stroke="{c}" stroke-width="1.8" fill="none" '
                      f'marker-end="url(#ah-{kind})" opacity="0.85"><title>{i}. {html.escape(label)}</title></path>')
        arrows.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="8.5" fill="{c}"/><text x="{cx:.0f}" y="{cy + 3.5:.0f}" font-size="10" '
                      f'text-anchor="middle" fill="#fff" font-weight="700">{i}</text>')
        labels.append(f'<li><span class="n" style="background:{c}">{i}</span><b>{html.escape(BOX[a][4])} → {html.escape(BOX[b][4])}</b>'
                      f'<span class="lbl">{html.escape(label)}</span></li>')
    boxes = []
    active = {a for a, *_ in hs} | {b for _, b, *_ in hs}
    for bid, (x, y, w, h, title, sub, col) in BOX.items():
        sub = SUBS.get(bid) or (llm_name if bid == "llm" and llm_name else sub)
        op = "1" if bid in active else "0.35"
        boxes.append(f'<g opacity="{op}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{col}22" stroke="{col}" stroke-width="1.6"/>'
                     f'<text x="{x + w / 2}" y="{y + 22}" text-anchor="middle" font-size="12.5" font-weight="700" fill="currentColor">{html.escape(title)}</text>'
                     f'<text x="{x + w / 2}" y="{y + 38}" text-anchor="middle" font-size="10" fill="currentColor" opacity="0.75">{html.escape(sub)}</text>'
                     + _res_line(bid, x, y, w, h) + '</g>')
    defs = "".join(f'<marker id="ah-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                   f'<path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>' for k, c in COL.items())
    legend = " ".join(f'<span style="color:{c}">■ {k}</span>' for k, c in COL.items()) +         ' · CPU load: <span style="color:#ef4444">HIGH</span> <span style="color:#f59e0b">MED</span> <span style="color:#22c55e">LOW</span> · RAM measured on the i3'

    return f"""<div class="kflow">
<svg viewBox="0 0 {W} {H}" width="100%" style="max-width:{W}px;color:var(--body-text-color,#e5e7eb);font-family:system-ui">
<defs>{defs}</defs>{''.join(boxes)}{''.join(arrows)}</svg>
<div style="font-size:12px;margin:4px 0 6px">{legend} · hover an arrow for its text · faded boxes were not used this turn</div>
<ol class="hops">{''.join(labels) or '<li>No turn yet.</li>'}</ol></div>
<style>.kflow ol.hops{{list-style:none;padding:0;margin:0;font-size:12.5px}}.kflow ol.hops li{{margin:3px 0;line-height:1.35}}
.kflow .n{{display:inline-block;min-width:18px;text-align:center;border-radius:9px;color:#fff;font-weight:700;margin-right:6px;font-size:11px}}
.kflow .lbl{{display:block;margin-left:26px;opacity:.85;font-family:ui-monospace,monospace;font-size:11.5px;word-break:break-word}}</style>"""


def event_log_html(turns):
    """turns: list of {'user': str, 'events': [...]} -> collapsible log with raw MCP JSON-RPC."""
    out = []
    for ti, turn in enumerate(turns, 1):
        rows = []
        for e in turn["events"]:
            t = e.get("type")
            head = {"llm": "🧠 LLM", "tool": "🔧 MCP" if e.get("server") not in ("speech",) else "🎙 speech", "compose": "✍️ composer", "seed": "🗄 seed"}.get(t, t)
            who = f" · <i>{e.get('by')}</i>" if e.get("by") else ""
            title = f"{head} · <b>{html.escape(str(e.get('server', '')))}{'.' if e.get('server') else ''}{html.escape(e.get('name', ''))}</b>{who} · {e.get('ms', 0)} ms"
            body = []
            if e.get("args"):
                body.append(f"<div class=k>arguments</div><pre>{html.escape(json.dumps(e['args'], ensure_ascii=False, indent=1))}</pre>")
            if e.get("detail"):
                body.append(f"<div class=k>detail</div><pre>{html.escape(json.dumps(e['detail'], ensure_ascii=False, indent=1))}</pre>")
            for w in e.get("wire") or []:
                arrow = "host → server" if w["dir"] == "out" else "server → host"
                body.append(f"<div class=k>MCP JSON-RPC · {arrow} · {html.escape(w['server'])}</div><pre>{html.escape(json.dumps(w['msg'], ensure_ascii=False, indent=1))}</pre>")
            body.append(f"<div class=k>result</div><pre>{html.escape(str(e.get('result', '')))}</pre>")
            rows.append(f"<details><summary>{title}</summary>{''.join(body)}</details>")
        out.append(f"<div class=turn><div class=u>Turn {ti}: “{html.escape(turn.get('user', ''))}”</div>{''.join(rows)}</div>")
    return ("<div class=klog>" + ("".join(out) or "<i>No events yet.</i>") + "</div>"
            "<style>.klog details{border:1px solid #8884;border-radius:6px;margin:4px 0;padding:3px 8px}.klog summary{cursor:pointer;font-size:13px}"
            ".klog pre{font-size:11px;white-space:pre-wrap;word-break:break-word;max-height:320px;overflow:auto;background:#0002;padding:6px;border-radius:4px}"
            ".klog .k{font-size:11px;opacity:.7;margin-top:6px;text-transform:uppercase;letter-spacing:.04em}.klog .u{font-weight:700;margin:10px 0 4px}</style>")


ARCH_STEPS = [
    ("host", "google-sheets", "0 · at start / Reset: tools/call get_sheet_data ×3 (Products, Customers, Orders)", "mcp"),
    ("google-sheets", "gsheet", "0 · Sheets API read with a read-only service account", "data"),
    ("host", "sqlite", "0 · seed the shop database (falls back to local files)", "data"),
    ("customer", "stt", "1 · voice (optional): push-to-talk audio", "audio"),
    ("stt", "host", "2 · transcript in Devanagari / Tamil script / English", "text"),
    ("customer", "host", "1' · or typed Hinglish / Tanglish / Hindi / Tamil / English", "text"),
    ("host", "llm", "3 · system prompt + history + role tool schemas (session ids hidden)", "llm"),
    ("llm", "host", "4 · tool_calls: find_customer, add_items, place_order …", "llm"),
    ("host", "customer-memory", "5 · MCP tools/call (stdio JSON-RPC)", "mcp"),
    ("host", "orders", "5 · add_items / place_order (host injects session_id)", "mcp"),
    ("host", "inventory", "5 · search / alternatives / stock", "mcp"),
    ("host", "policy", "guardrail · before EVERY tool call: check_call(role, tool) → allow / deny + reason", "mcp"),
    ("host", "supplier", "5 · reorder message draft (shopkeeper)", "mcp"),
    ("orders", "sqlite", "6 · one transaction: stock, order, udhaar", "data"),
    ("host", "filesystem", "7 · write_file bills/ORD-xxxx.txt (host-only)", "mcp"),
    ("filesystem", "bills", "7 · receipt on disk", "data"),
    ("host", "compose", "8 · tool results → reply in the customer's language", "text"),
    ("host", "zepto", "8a · after a bill (opt-in): search_multiple_products, read-only (cart/order tools blocked)", "mcp"),
    ("zepto", "zeptoapi", "8a · live prices at the dark store near the shop", "data"),
    ("zepto", "host", "8b · same brand + same pack matched on the host; raw text never reaches the LLM", "mcp"),
    ("compose", "tts", "9 · short line in Devanagari / Tamil / English", "text"),
    ("tts", "customer", "10 · spoken reply", "audio"),
]


def architecture_svg(llm_name="qwen3:1.7b"):
    return flow_svg([], llm_name=llm_name, hs=ARCH_STEPS)
