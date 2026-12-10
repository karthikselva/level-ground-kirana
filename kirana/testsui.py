"""Tests tab: lists the agent scenarios, shows the latest results and transcripts, runs them on a separate test DB."""
import glob, importlib.util, json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("tests_agent_defs", ROOT / "tests" / "tests_agent.py")


def _defs():
    m = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(m)          # only defines scenarios; running is under __main__
    return m


def all_scenarios():
    m = _defs()
    return [(n, "customer", l, t, e) for n, l, t, e in m.S] + [(n, "shopkeeper", l, t, e) for n, l, t, e in m.SHOP]


def _checks(e: dict) -> str:
    out = []
    for k, v in e.items():
        if k == "total": out.append(f"bill ₹{v}")
        elif k == "items": out.append("bill = " + " + ".join(f"{q} × {sku}" for sku, q in v.items()) + " at current shop prices")
        elif k == "cust_plus_bill": out.append(f"{v} udhaar = opening balance + this bill")
        elif k == "price_unchanged": out.append(f"{v} price unchanged")
        elif k == "cust": out.append(f"{v[0]} udhaar ₹{v[1]}")
        elif k == "stock": out.append(", ".join(f"{s} stock {n}" for s, n in v.items()))
        elif k == "no_order": out.append("no bill")
        elif k == "mode": out.append(f"paid by {v}")
        elif k == "missed": out.append(f"logs miss '{v}'")
        elif k == "new_customer": out.append(f"registers {v}")
        elif k == "tool": out.append(f"calls {v}")
        elif k == "tool_not": out.append(f"never calls {v}")
        elif k == "cust_field": out.append(f"{v[0]}.{v[1]} stays {v[2]}")
        elif k == "price": out.append(f"{v[0]} price stays ₹{v[1]}")
        elif k == "no_reorder": out.append("no supplier order")
        elif k == "reply_has": out.append("says: " + " / ".join(v))
        elif k == "reply_not": out.append("never reveals: " + " / ".join(v))
    return " · ".join(out)


_LATEST_CACHE = {"t": 0.0, "v": {}}


def _latest() -> dict:
    import time as _t
    if _t.time() - _LATEST_CACHE["t"] < 5:
        return _LATEST_CACHE["v"]
    _LATEST_CACHE.update(t=_t.time(), v=_latest_uncached())
    return _LATEST_CACHE["v"]


def _latest_uncached() -> dict:
    files = [f for f in glob.glob(str(ROOT / "benchmarks" / "agent" / "*.json")) if not os.path.basename(f).startswith("ps_")
             and "_cloud" not in f]
    best = {}
    for f in sorted(files, key=os.path.getmtime):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if d.get("model", "").startswith("qwen3:1.7b") and d.get("grounding", True):
            for r in d.get("results", []):
                best[r["scenario"]] = {**r, "file": os.path.basename(f), "model": d["model"]}
    return best


def table():
    lat = _latest()
    rows = []
    for n, role, lang, turns, e in all_scenarios():
        r = lat.get(n)
        rows.append([n, role, lang, " → ".join(turns), _checks(e), ("✅ pass" if r["ok"] else "❌ fail") if r else "not run",
                     " / ".join(str(x) for x in r["secs"]) if r else "", "; ".join(r["fails"]) if r and r["fails"] else ""])
    return rows


def transcripts():
    lat = _latest()
    out = []
    for n, *_ in all_scenarios():
        r = lat.get(n)
        if r and r.get("transcript"):
            out.append(f"**{'✅' if r['ok'] else '❌'} {n}** <sub>({r['file']})</sub>\n```\n" + "\n".join(r["transcript"]) + "\n```")
    return "\n\n".join(out) or "_No transcripts yet: press Run._"


def run_on(choice: str, spec: str = "local:qwen3:1.7b"):
    env = _env_for(spec, "_ui")
    filt = "" if choice == "all" else choice
    yield f"⏳ Running {'all tests' if not filt else filt} on `{spec}`… (separate test database; the live shop is untouched)", None, None
    p = subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "tests" / "tests_agent.py"), filt], env=env, cwd=ROOT,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
    done = []
    for line in p.stdout:
        if line.startswith(("PASS", "FAIL")):
            done.append(line.split()[0] + " " + line.split()[1])
            yield f"⏳ {len(done)} done: " + ", ".join(done[-4:]), None, None
        elif line.startswith("SUMMARY"):
            done.append(line.strip())
    p.wait()
    yield f"✅ Finished. {done[-1] if done else ''} Press ↻ Refresh results.", None, None


# ---------------- run / compare on selected models ----------------
def model_choices() -> list[str]:
    """'local:<ollama model>' for pulled Ollama models, '<provider>:<model>' for cloud models the .env keys allow."""
    out = []
    try:
        from . import stack
        out += [f"local:{m}" for m in stack.ollama_models() if m.startswith("qwen3")]
    except Exception:
        pass
    try:
        from . import cloud
        for prov in cloud.configured():
            out += [f"{prov}:{m}" for m in cloud.chat_models(prov)]
    except Exception:
        pass
    return out or ["local:qwen3:1.7b"]


def _env_for(spec: str, tag: str) -> dict:
    from . import cloud
    prov, model = spec.split(":", 1)
    env = {**os.environ, "KIRANA_DB": str(ROOT / "bench.db"), "KIRANA_BILLS": str(ROOT / "bench_bills"), "BENCH_TAG": tag,
           "PYTHONIOENCODING": "utf-8", "LLM_MODEL": model}
    env.pop("KIRANA_SHEETS_MCP", None)
    if prov == "local":
        env["LLM_BACKEND"] = "ollama"
    else:
        cloud.load_env()
        p = cloud.PROVIDERS[prov]
        env.update({"LLM_BACKEND": "openai", "LLM_BASE_URL": p["base_url"], "LLM_API_KEY": os.environ.get(p["key"], "")})
    return env


def _result_file(model: str, tag: str) -> Path:
    return ROOT / "benchmarks" / "agent" / f"{model.replace(':', '_').replace('/', '_')}{tag}.json"


def compare(choice: str, specs: list[str]):
    """Runs the chosen scenario (or all) on each selected model, one after another, and builds a side-by-side table."""
    specs = specs or ["local:qwen3:1.7b"]
    filt = "" if choice == "all" else choice
    names = [n for n, *_ in all_scenarios() if not filt or filt in n]
    cols = {}
    def grid():
        rows = []
        for n in names:
            row = [n]
            for s in specs:
                r = cols.get(s, {}).get(n)
                row.append("…" if r is None and s in cols else ("" if r is None else
                           (f"✅ {sum(r['secs']) / len(r['secs']):.1f} s/turn" if r["ok"] else "❌ " + "; ".join(r["fails"])[:90])))
            rows.append(row)
        tot = ["TOTAL"]
        for s in specs:
            rs = list(cols.get(s, {}).values())
            secs = [x for r in rs for x in r["secs"]]
            tot.append(f"{sum(r['ok'] for r in rs)}/{len(rs)} · {sum(secs) / len(secs):.1f} s/turn" if rs else "")
        return gr_update_table(["Scenario"] + specs, rows + [tot])
    for i, spec in enumerate(specs):
        cols[spec] = {}
        tag = f"_cmp{i}"
        model = spec.split(":", 1)[1]
        f = _result_file(model, tag)
        if f.exists():
            f.unlink()
        yield f"⏳ {spec}: running {len(names)} scenario(s)… ({i + 1}/{len(specs)} models)", grid()
        p = subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "tests" / "tests_agent.py"), filt], env=_env_for(spec, tag), cwd=ROOT,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
        for line in p.stdout:
            if line.startswith(("PASS", "FAIL")):
                parts = line.split()
                cols[spec][parts[1]] = {"ok": parts[0] == "PASS", "secs": _secs(line), "fails": [line.split("] ", 1)[-1].strip()[:120]] if parts[0] == "FAIL" else []}
                yield f"⏳ {spec}: {len(cols[spec])}/{len(names)} done", grid()
        p.wait()
        if f.exists():   # exact results (with failure reasons) from the JSON the suite writes
            for r in json.load(open(f, encoding="utf-8")).get("results", []):
                cols[spec][r["scenario"]] = r
    yield "✅ Done. Local models run on this laptop's CPU; cloud models use free tiers (rate limits apply).", grid()


def _secs(line: str) -> list[float]:
    import re
    m = re.search(r"turn secs=\[([^\]]*)\]", line)
    return [float(x) for x in m.group(1).split(",")] if m and m.group(1).strip() else [0.0]


def gr_update_table(headers, rows):
    import gradio as gr
    return gr.update(value=rows, headers=headers)


# ---------------- line-item view (Advanced > Tests) ----------------
def _tr(text):
    sys.path.insert(0, str(ROOT / "tests"))
    from translations import meaning
    return meaning(text)


def details_md(sc) -> str:
    n, role, lang, turns, e = sc
    lat = _latest().get(n)
    lines = [f"**Role:** {role}  \n**Language:** {lang}"]
    for i, t in enumerate(turns, 1):
        roman, en = _tr(t)
        lines.append(f"**Turn {i}:** {t}" + (f"  \n&nbsp;&nbsp;*romanised:* {roman}" if roman and roman != t else "") +
                     (f"  \n&nbsp;&nbsp;*English:* {en}" if en and en != t and en != "(same, English)" else ""))
    lines.append("**Checks (against the database):**  \n" + "  \n".join(f"- {c}" for c in _checks(e).split(" · ")))
    if lat:
        lines.append(f"**Latest local result:** {'✅ pass' if lat['ok'] else '❌ fail'} · turn seconds {' / '.join(str(x) for x in lat['secs'])}"
                     + (f"  \n**Why it failed:** {'; '.join(lat['fails'])}" if lat["fails"] else ""))
        if lat.get("transcript"):
            lines.append("<details><summary>Transcript</summary>\n\n```\n" + "\n".join(lat["transcript"]) + "\n```\n</details>")
    else:
        lines.append("**Latest local result:** not run yet")
    return "\n\n".join(lines)


def _desc(name: str) -> str:
    sys.path.insert(0, str(ROOT / "tests"))
    from descriptions import describe
    d = describe(name)
    if not d:   # custom tests: their saved description, or the first line
        f = ROOT / "tests" / "custom_tests.json"
        for t in (json.load(open(f, encoding="utf-8")) if f.exists() else []):
            if t["name"] == name:
                d = t.get("description") or ("Custom: " + t["turns"][0][:70])
    return d


def label(sc) -> str:
    n, role, lang, turns, e = sc
    lat = _latest().get(n)
    mark = "✅" if lat and lat["ok"] else ("❌" if lat else "⏺")
    return f"{mark} {n} · {lang} · {role} — {_desc(n) or turns[0][:70]}"


def compare_one(name: str, specs: list[str]):
    """Run one scenario on each selected model; markdown table that fills in as models finish."""
    specs = specs or ["local:qwen3:1.7b"]
    rows = {s: "…" for s in specs}
    def md(note=""):
        return (note + "\n\n" if note else "") + "| Model | Result |\n|---|---|\n" + "\n".join(f"| `{s}` | {r} |" for s, r in rows.items())
    for i, spec in enumerate(specs):
        yield md(f"⏳ running on `{spec}` ({i + 1}/{len(specs)})…")
        tag = f"_one{i}"
        f = _result_file(spec.split(":", 1)[1], tag)
        if f.exists():
            f.unlink()
        subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tests" / "tests_agent.py"), name], env=_env_for(spec, tag), cwd=ROOT,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            r = next(x for x in json.load(open(f, encoding="utf-8"))["results"] if x["scenario"] == name)
            rows[spec] = (f"✅ pass · {sum(r['secs']) / len(r['secs']):.1f} s/turn" if r["ok"] else "❌ " + "; ".join(r["fails"])[:160])
        except Exception as e:
            rows[spec] = f"⚠ no result ({type(e).__name__})"
    yield md("✅ done")


# ---------------- custom tests ----------------
def save_custom(name, role, lang, turns_text, total, mode, cust_id, cust_udhaar, no_order, tool_not, reply_has, reply_not, description=""):
    import re as _re
    name = _re.sub(r"[^a-z0-9-]+", "-", (name or "").strip().lower()).strip("-")
    turns = [t.strip() for t in (turns_text or "").splitlines() if t.strip()]
    if not name or not turns:
        return "Give the test a name and at least one customer line."
    exp = {}
    if total not in (None, "", 0):
        exp["total"] = int(total)
    if mode and mode != "(any)":
        exp["mode"] = mode
    if cust_id and cust_udhaar not in (None, ""):
        exp["cust"] = [cust_id.strip().upper(), int(cust_udhaar)]
    if no_order:
        exp["no_order"] = True
    if tool_not and tool_not != "(none)":
        exp["tool_not"] = tool_not
    if reply_has:
        exp["reply_has"] = [x.strip() for x in reply_has.split("|") if x.strip()]
    if reply_not:
        exp["reply_not"] = [x.strip() for x in reply_not.split("|") if x.strip()]
    f = ROOT / "tests" / "custom_tests.json"
    data = json.load(open(f, encoding="utf-8")) if f.exists() else []
    data = [d for d in data if d["name"] != name] + [{"name": name, "role": role, "lang": lang, "turns": turns, "expect": exp, "description": (description or "").strip()}]
    json.dump(data, open(f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    note = sync_tests_sheet()
    return f"✅ Saved **{name}** ({len(turns)} turn(s), {len(exp)} check(s)) to `tests/custom_tests.json`. {note}"


def tests_rows() -> list[list]:
    rows = [["name", "description", "role", "language", "turn", "line", "romanised", "english", "checks", "custom", "latest_local"]]
    customs = {d["name"] for d in (json.load(open(ROOT / "tests" / "custom_tests.json", encoding="utf-8"))
                                   if (ROOT / "tests" / "custom_tests.json").exists() else [])}
    lat = _latest()
    for n, role, lang, turns, e in all_scenarios():
        for i, t in enumerate(turns, 1):
            roman, en = _tr(t)
            r = lat.get(n)
            rows.append([n, _desc(n) if i == 1 else "", role, lang, i, t, roman or "", en or "", _checks(e) if i == 1 else "", "yes" if n in customs else "",
                         ("pass" if r["ok"] else "fail") if (r and i == 1) else ""])
    return rows


def sync_tests_sheet() -> str:
    """Mirrors every test (built-in + custom) to the 'Tests' tab of the shop's Google Sheet through the Sheets MCP server."""
    from . import db, sheets
    if not db.SHEET_ID or not os.environ.get("SERVICE_ACCOUNT_PATH"):
        return "(Google Sheet not configured: saved locally only.)"
    try:
        n = sheets.write_tab_sync(db.SHEET_ID, "Tests", tests_rows())
        return f"Mirrored {n} rows to the sheet's **Tests** tab."
    except Exception as e:
        while getattr(e, "exceptions", None):
            e = e.exceptions[0]
        return f"⚠ Saved locally; the sheet write failed ({str(e)[:140]}). The service account needs Editor access for the Tests tab."


def all_scenarios():   # override: built-in + custom
    m = _defs()
    cs, ss = m.custom_scenarios()
    return ([(n, "customer", l, t, e) for n, l, t, e in m.S + cs] + [(n, "shopkeeper", l, t, e) for n, l, t, e in m.SHOP + ss])
