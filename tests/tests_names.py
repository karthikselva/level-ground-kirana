"""Every product a customer can see in the side panel must resolve in romanised, Hindi-script and Tamil-script words,
bare and with a quantity. Deterministic (matcher only, no LLM). Run: uv run python -X utf8 tests/tests_names.py"""
import sys as _s
from pathlib import Path as _P
_s.path.insert(0, str(_P(__file__).resolve().parents[1]))
import sys
sys.stdout.reconfigure(encoding="utf-8")
from kirana import db
from kirana.lang import parse_qty
from kirana.match import match_product

NAMES = {
    # ---- in stock (Zepto-compared) ----
    "MAG-70": ["maggi", "magi", "maggie noodles", "मैगी", "मेगी", "மேகி", "மேக்கி", "maggi packet"],
    "AMU-TZ500": ["amul taaza", "amul milk", "amul doodh", "amul paal", "अमूल दूध", "अमूल ताज़ा", "அமுல் பால்", "அமுல்"],
    "NAN-CRD200": ["curd", "dahi", "thayir", "mosaru", "दही", "தயிர்", "nandini curd", "நந்தினி தயிர்"],
    "AMU-BUT100": ["butter", "makhan", "amul butter", "vennai", "मक्खन", "अमूल बटर", "வெண்ணெய்", "அமுல் பட்டர்"],
    "AMU-PAN200": ["paneer", "amul paneer", "पनीर", "பனீர்", "பன்னீர்"],
    "BRI-GDC100": ["good day", "goodday", "kaju biscuit", "गुड डे", "குட் டே", "குட்டே"],
    "BRI-GDB100": ["good day butter", "butter biscuit", "गुड डे बटर", "குட் டே பட்டர்"],
    "BRI-BOU100": ["bourbon", "chocolate biscuit", "बॉर्बन", "बोरबॉन", "போர்பன்", "போர்பான்"],
    "PAR-MON120": ["monaco", "मोनाको", "மொனாக்கோ", "salted biscuit"],
    "TAT-SALT1": ["salt", "namak", "uppu", "tata salt", "नमक", "टाटा नमक", "உப்பு", "டாடா உப்பு"],
    "TOO-DAL1": ["toor dal", "arhar dal", "dal", "paruppu", "togari bele", "तूर दाल", "अरहर दाल", "दाल", "துவரம் பருப்பு", "பருப்பு"],
    "FOR-OIL1": ["oil", "tel", "sunflower oil", "ennai", "तेल", "सूरजमुखी तेल", "எண்ணெய்", "சன்ஃப்ளவர் எண்ணெய்"],
    "GHE-AMU500": ["ghee", "desi ghee", "nei", "घी", "நெய்", "amul ghee"],
    "SUG-1": ["sugar", "cheeni", "chini", "sakkarai", "seeni", "चीनी", "शक्कर", "சர்க்கரை", "சீனி"],
    "BRO-RL250": ["red label", "chai patti", "tea", "रेड लेबल", "चाय पत्ती", "டீ தூள்", "ரெட் லேபிள்"],
    "TAT-TEA250": ["tata tea", "टाटा चाय", "டாடா டீ"],
    "BRU-50": ["bru", "coffee", "kaapi", "bru coffee", "ब्रू", "कॉफ़ी", "कॉफी", "காபி", "ப்ரூ"],
    "NES-50": ["nescafe", "नेस्कैफे", "நெஸ்கஃபே", "நெஸ்கபே"],
    "SUR-EX1": ["surf", "surf excel", "washing powder", "सर्फ", "सर्फ एक्सेल", "சர்ஃப்", "சர்ப் எக்செல்"],
    "VIM-BAR": ["vim", "vim bar", "bartan sabun", "विम", "विम बार", "விம்", "விம் பார்"],
    "COL-TP100": ["colgate", "toothpaste", "कोलगेट", "टूथपेस्ट", "கோல்கேட்", "பற்பசை"],
    "HAL-BHU200": ["bhujia", "haldiram", "namkeen", "भुजिया", "हल्दीराम", "மிக்சர்", "ஹல்திராம்"],
    "EGG-6": ["eggs", "anda", "ande", "muttai", "अंडे", "अंडा", "முட்டை"],
    "BRD-MLK": ["bread", "double roti", "ब्रेड", "பிரெட்", "ரொட்டி", "modern bread"],
    "CHI-150": ["hakka noodles", "chings", "चिंग्स", "हक्का नूडल्स", "சிங்ஸ்", "ஹக்கா நூடுல்ஸ்"],
    "MAG-280": ["bada maggi", "maggi family pack", "मैगी फैमिली पैक", "மேகி பெரிய பாக்கெட்"],
    # ---- out of stock (must still resolve, so the agent can offer the substitute and log the demand) ----
    "NAN-TM500": ["nandini milk", "doodh", "milk", "paal", "दूध", "नंदिनी दूध", "பால்", "நந்தினி பால்"],
    "TOP-RAM70": ["top ramen", "topramen", "टॉप रामेन", "टॉप रेमन", "டாப் ராமென்", "டாப் ரேமன்"],
    "BRI-MAR250": ["marie gold", "marie biscuit", "मैरी गोल्ड", "मारी बिस्कुट", "மேரி கோல்ட்", "மாரி பிஸ்கட்"],
    "HNS-CC120": ["hide and seek", "hide n seek", "हाइड एंड सीक", "ஹைட் அண்ட் சீக்"],
    "SUN-MM75": ["moms magic", "mom's magic", "मॉम्स मैजिक", "மாம்ஸ் மேஜிக்"],
    "DET-OR75": ["dettol", "dettol soap", "डेटॉल", "डेटॉल साबुन", "டெட்டால்", "டெட்டால் சோப்பு"],
    "PEP-GC150": ["pepsodent", "pepsodent paste", "पेप्सोडेंट", "பெப்சோடென்ட்"],
    "ARI-MT1": ["ariel", "ariel powder", "एरियल", "ஏரியல்"],
    "PRI-BAR200": ["pril", "pril bar", "प्रिल", "ப்ரில்"],
    "BIN-MA66": ["bingo", "mad angles", "बिंगो", "बिंगो मैड एंगल्स", "பிங்கோ"],
}
QTY = {"r": "2 {}", "h": "दो {}", "t": "ரெண்டு {}"}


def script(q: str) -> str:
    if any("ऀ" <= c <= "ॿ" for c in q):
        return "h"
    if any("஀" <= c <= "௿" for c in q):
        return "t"
    return "r"


def main() -> int:
    db.reset()
    P = db.products(db.connect())
    bad = total = 0
    for sku, names in NAMES.items():
        for name in names:
            for q in (name, QTY[script(name)].format(name)):
                total += 1
                n, rest = parse_qty(q)
                m = match_product(rest or q, P)
                got = m[0][0]["sku"] if m else None
                if got != sku:
                    bad += 1
                    print(f"BAD  {q!r:38} -> {got}  (want {sku})")
    print(f"names: {total - bad}/{total} resolve")
    return bad


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
