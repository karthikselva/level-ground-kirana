"""Match every shop product to the real Zepto product (live, read-only MCP) and set our price to Zepto's price or up to 5% lower.
Dry run by default (prints the proposal). With --apply: updates data/products.csv (price, and pack/name where we adopt Zepto's
real pack) and catalog/quickcommerce_prices.csv (the Zepto prices used for the 'you saved' line).
Run:  uv run python scripts/reprice_from_zepto.py [--apply]"""
import asyncio, csv, math, re, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.stdout.reconfigure(encoding="utf-8")
from kirana import zepto

APPLY = "--apply" in sys.argv
PRODUCTS = ROOT / "data" / "products.csv"
SNAP = ROOT / "catalog" / "quickcommerce_prices.csv"
QUERY = {  # how a shopper would search Zepto for each product line
    "MAG-70": "maggi masala noodles", "MAG-280": "maggi masala noodles", "YIP-70": "yippee magic masala noodles", "CHI-150": "chings hakka noodles",
    "NAN-TM500": "nandini toned milk", "NAN-SM500": "nandini standardized milk", "AMU-TZ500": "amul taaza toned milk", "NAN-CRD200": "nandini curd",
    "AMU-BUT100": "amul butter", "AMU-PAN200": "amul paneer", "BRI-GDC100": "good day cashew", "BRI-GDB100": "good day butter cookies",
    "PAR-G80": "parle g biscuits", "BRI-BOU100": "britannia bourbon", "SUN-DF75": "dark fantasy choco fills", "PAR-MON120": "parle monaco",
    "TAT-SALT1": "tata salt", "AAS-ATTA5": "aashirvaad atta 5 kg", "IND-SON5": "india gate sona masoori rice", "TOO-DAL1": "tata sampann toor dal",
    "FOR-OIL1": "fortune sunflower oil", "GHE-AMU500": "amul ghee", "SUG-1": "madhur sugar", "BRO-RL250": "red label tea",
    "TAT-TEA250": "tata tea premium", "BRU-50": "bru instant coffee", "NES-50": "nescafe classic", "SUR-EX1": "surf excel easy wash",
    "VIM-BAR": "vim bar", "LIF-BAR": "lifebuoy soap", "COL-TP100": "colgate strong teeth", "KUR-MM50": "kurkure masala munch",
    "LAY-MM50": "lays magic masala", "HAL-BHU200": "haldiram bhujia", "EGG-6": "eggs 6", "BRD-MLK": "modern bread",
}


def amount(pack: str):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g|ml|l|pcs|pc)\b", pack.lower())
    if not m:
        return None, None
    v, u = float(m.group(1)), m.group(2)
    return {"kg": (v * 1000, "g"), "g": (v, "g"), "l": (v * 1000, "ml"), "ml": (v, "ml"), "pcs": (v, "pcs"), "pc": (v, "pcs")}[u]


def family_match(p: dict, results: list[dict]):
    """Same product line when Zepto doesn't sell our exact pack: brand + name words, no variant words, nearest pack size."""
    brands = {p["brand"].lower().split()[0].strip("'s"), p["name"].lower().split()[0]}
    ours = set(re.findall(r"[a-z]+", (p["brand"] + " " + p["name"]).lower())) - {"g", "ml", "kg", "l", "pack"}
    want, unit = amount(p["pack"])
    best, key = None, None
    for rank, r in enumerate(results):
        words = set(re.findall(r"[a-z]+", r["name"].lower()))
        v, u = amount(r["pack"])
        if not (brands & words) or v is None or u != unit or " x " in r["pack"] or "or" in r["pack"].split() or not zepto.must_have(p) <= words:
            continue
        if (words & zepto.VARIANT) - ours:
            continue
        score = len(ours & words)
        k = (score, -abs(math.log(v / want)) if want else 0, -rank)
        if score >= 2 and (key is None or k > key):
            best, key = r, k
    return best


async def fetch():
    out = {}
    async def f(s):
        await zepto.select_shop_store(s)
        for k in QUERY:   # one search per product: the batched multi-search drops queries and mixes results
            for attempt in range(4):   # Zepto rate-limits bursts ("Too Many Requests"): pace + back off
                res, text = await zepto._call(s, "search_products", {"query": f"{QUERY[k]} {PACK[k]}"})
                if "too many requests" not in text.lower():
                    break
                print(f"  {k}: Zepto rate limit, waiting {15 * (attempt + 1)} s", flush=True)
                await asyncio.sleep(15 * (attempt + 1))
            out[k] = [r for r in zepto.parse_results(text) if " x " not in r["pack"].lower()]   # no multipacks
            print(f"  {k}: {len(out[k])} results", flush=True)
            await asyncio.sleep(3)
        return out
    return await zepto._session(False, f)


rows = list(csv.DictReader(open(PRODUCTS, encoding="utf-8")))
PACK = {p["sku"]: p["pack"] for p in rows}
found = asyncio.run(fetch())
plan = []
for p in rows:
    res = found.get(p["sku"], [])
    m = zepto.best_match(p, res)
    how = "same pack"
    if not m:
        m = family_match(p, res)
        how = "Zepto's pack" if m else "no match"
    if not m:
        plan.append((p, None, how, int(p["unit_price"]), p["pack"]))
        continue
    zp = m["price"]
    ours = max(1, math.ceil(zp * 0.95))   # equal to Zepto, or up to 5% lower
    plan.append((p, m, how, ours, m["pack"] if how == "Zepto's pack" else p["pack"]))

print(f"{'SKU':<11} {'old':>5} -> {'new':>5}  {'Zepto':>6}  {'how':<12} Zepto product (pack)")
for p, m, how, new, pack in plan:
    print(f"{p['sku']:<11} {p['unit_price']:>5} -> {new:>5}  {('₹%g' % m['price']) if m else '-':>6}  {how:<12} "
          f"{(m['name'][:58] + ' (' + m['pack'] + ')') if m else '(kept as is)'}")

if APPLY:
    for p, m, how, new, pack in plan:
        if not m:
            continue
        if how == "Zepto's pack" and pack != p["pack"]:
            p["name"] = re.sub(r"\s*\d+(\.\d+)?\s*(kg|g|ml|L|l)\b", "", p["name"]).strip() + " " + pack.replace(" ", "")
            p["pack"] = pack
        p["unit_price"] = str(new)
    with open(PRODUCTS, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    keep = {row["sku"]: row for row in csv.DictReader(open(SNAP, encoding="utf-8"))} if SNAP.exists() else {}
    matched = {p["sku"] for p, m, *_ in plan if m}
    with open(SNAP, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sku", "qc_name", "qc_pack", "qc_price", "qc_mrp", "source"])
        for p, m, how, new, pack in plan:
            if m:
                w.writerow([p["sku"], m["name"], m["pack"], f"{m['price']:g}", f"{m['price']:g}", f"Zepto live {time.strftime('%Y-%m-%d %H:%M')} (MCP)"])
        for sku, row in keep.items():   # products not matched this time keep their earlier snapshot price
            if sku not in matched:
                w.writerow([row["sku"], row["qc_name"], row["qc_pack"], row["qc_price"], row["qc_mrp"], row["source"]])
    print("\napplied:", PRODUCTS, "and", SNAP)
