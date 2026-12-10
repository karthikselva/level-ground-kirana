"""Product matching: aliases (romanised, Devanagari, Tamil, Kannada) + rapidfuzz."""
import re
from rapidfuzz import fuzz

from .lang import normalise, FILLER

CATEGORY_WORDS = {
    "biscuit": "biscuit", "biscuits": "biscuit", "बिस्कुट": "biscuit", "பிஸ்கட்": "biscuit", "biskut": "biscuit",
    "noodles": "noodles", "milk": "milk", "doodh": "milk", "paal": "milk", "दूध": "milk", "பால்": "milk",
    "chips": "snacks", "namkeen": "snacks", "coffee": "beverages", "tea": "beverages", "chai": "beverages",
    "soap": "personal care", "oil": "staples",
}
STOP = FILLER | {"g", "ml", "kg", "l", "gm", "gram", "grams", "litre", "pcs"}


# Phonetic key: folds spellings Whisper confuses (retroflex/dental, aspiration, vowel length, nasal marks, Tamil l/zh/ll, n/nn).
_PH = str.maketrans({"ट": "त", "ठ": "थ", "ड": "द", "ढ": "ध", "ण": "न", "ी": "ि", "ू": "ु", "ै": "े", "ौ": "ो", "ं": "", "ँ": "", "़": "",
                     "ई": "इ", "ऊ": "उ", "ऐ": "ए", "औ": "ओ", "ृ": "र", "ध": "द", "थ": "त", "भ": "ब", "घ": "ग", "ख": "क", "छ": "च",
                     "झ": "ज", "फ": "प", "ॉ": "ो", "्": "",
                     "ழ": "ல", "ள": "ல", "ண": "ன", "ந": "ன", "ற": "ர", "ட": "த", "ீ": "ி", "ூ": "ு", "ே": "ெ", "ோ": "ொ", "ஷ": "ச", "ஜ": "ச",
                     "ஸ": "ச", "க": "க"})
_TA_SUFFIX = ("ுக்கு", "க்கு", "ிடம்", "ில்", "ுல", "ல", "ை", "ும்", "ே", "ா")


def phon(w: str) -> str:
    k = w.translate(_PH)
    if any("\u0B80" <= ch <= "\u0BFF" for ch in k):
        for suf in _TA_SUFFIX:
            if k.endswith(suf) and len(k) - len(suf) >= 2:
                k = k[: -len(suf)]
                break
    if all("a" <= ch <= "z" for ch in k):
        k = k.replace("aa", "a").replace("ee", "i").replace("oo", "u").replace("gg", "g").replace("ie", "i")
    return k


def _words(s: str) -> set[str]:
    return {w for w in normalise(s).split() if w not in STOP and not w.replace(".", "").isdigit()}


def _fields(p: dict) -> list[str]:
    return [p["name"], p["brand"]] + [a for a in (p.get("aliases") or "").split("|") if a]


def match_product(query: str, products: list[dict], limit: int = 3, threshold: float = 80) -> list[tuple[dict, float]]:
    q = normalise(query)
    qw = _words(q)
    if not qw:
        return []
    scored = []
    for p in products:
        fields = _fields(p)
        field_words = set()
        for f in fields:
            field_words |= _words(f)
        field_ph = {phon(fw) for fw in field_words}
        # at least one query word must (fuzzily) hit a name/brand/alias word
        hits = [w in field_words or phon(w) in field_ph or CATEGORY_WORDS.get(w) == p["category"]
                or any(len(w) > 3 and fuzz.ratio(phon(w), pf) >= 85 for pf in field_ph) for w in qw]
        if not any(hits):
            continue
        unmatched = hits.count(False)
        best = 0.0
        for f in fields:
            fn = normalise(f)
            s = fuzz.WRatio(q, fn)
            qph = " ".join(phon(w) for w in q.split())
            fph = " ".join(phon(w) for w in fn.split())
            if fn == q or fn in qw or fph == qph or fph in {phon(w) for w in qw}:
                s = 100 + len(fn) / 100       # exact alias (or its phonetic key) wins; longer exact alias wins ties
            elif re.search(rf"(?<!\w){re.escape(fn)}(?!\w)", q) or re.search(rf"(?<!\w){re.escape(fph)}(?!\w)", qph):
                s = max(s, 95 + len(fn) / 100)  # whole alias contained in query, e.g. "amul taaza" in "amul taaza milk"
            best = max(best, s)
        best -= 25 * unmatched          # "amul kool": 'kool' matches nothing -> not Amul Taaza
        if best >= threshold:
            scored.append((p, round(best, 2)))   # keep the longer-exact-alias tie-break (0.01 per char)
    scored.sort(key=lambda x: (-x[1], x[0]["stock"] <= 0))
    return scored[:limit]


def category_of(query: str) -> str | None:
    for w in normalise(query).split():
        if w in CATEGORY_WORDS:
            return CATEGORY_WORDS[w]
    return None


def pack_qty_fix(query: str, qty: float, product: dict) -> float:
    """'akki 5 kg' with a 5 kg pack means one pack, not five."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g|l|ml)\b", normalise(query))
    pack = normalise(product["pack"])
    if m and pack == f"{m.group(1)} {m.group(2)}" and qty == float(m.group(1)):
        return 1.0
    pcs = re.fullmatch(r"(\d+) pcs", pack)
    if pcs and qty == float(pcs.group(1)):      # "6 ande" with a 6-egg tray = 1 tray
        return 1.0
    return qty
