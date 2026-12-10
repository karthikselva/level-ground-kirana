"""Hinglish / Tanglish / Kannada / Hindi / Tamil number words and text normalisation."""
import re

NUMBERS = {
    # Hindi romanised + Devanagari
    "ek": 1, "एक": 1, "do": 2, "दो": 2, "teen": 3, "तीन": 3, "char": 4, "chaar": 4, "चार": 4,
    "paanch": 5, "panch": 5, "पांच": 5, "पाँच": 5, "chhe": 6, "che": 6, "chah": 6, "छह": 6, "छः": 6,
    "saat": 7, "सात": 7, "aath": 8, "आठ": 8, "nau": 9, "नौ": 9, "das": 10, "दस": 10,
    "aadha": 0.5, "adha": 0.5, "aadhi": 0.5, "आधा": 0.5, "आधी": 0.5, "dedh": 1.5, "डेढ़": 1.5, "dhai": 2.5, "ढाई": 2.5,
    "dozen": 12, "darjan": 12, "दर्जन": 12,
    # Tamil romanised + script
    "onnu": 1, "oru": 1, "ondru": 1, "ஒன்று": 1, "ஒரு": 1, "ஒண்ணு": 1,
    "rendu": 2, "irandu": 2, "ரெண்டு": 2, "இரண்டு": 2, "moonu": 3, "munu": 3, "மூணு": 3, "மூன்று": 3,
    "naalu": 4, "நாலு": 4, "நான்கு": 4, "anju": 5, "ainthu": 5, "அஞ்சு": 5, "ஐந்து": 5,
    "aaru": 6, "ஆறு": 6, "ezhu": 7, "ஏழு": 7, "ettu": 8, "எட்டு": 8, "ombathu": 9, "ஒன்பது": 9,
    "pathu": 10, "பத்து": 10, "ara": 0.5, "அரை": 0.5, "onnara": 1.5, "ஒன்றரை": 1.5, "rendara": 2.5, "இரண்டரை": 2.5,
    # Kannada
    "ondu": 1, "ಒಂದು": 1, "eradu": 2, "ಎರಡು": 2, "mooru": 3, "ಮೂರು": 3, "naalku": 4, "ನಾಲ್ಕು": 4,
    "aidu": 5, "ಐದು": 5, "hattu": 10, "ಹತ್ತು": 10, "ardha": 0.5, "ಅರ್ಧ": 0.5,
    # English
    "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "half": 0.5, "twelve": 12,
}
# Words that mean "one" but are also ordinary words: only a quantity when followed by more words.
WEAK_NUMBERS = {"a", "an", "do", "ara"}

FILLER = set("""aur bhi wala wali wale woh vo jo de dena dijiye chahiye bhaiya anna akka didi please kudunga kudu venum
venam apram and the bhai ji haan hai ka ki ke ko mein me se toh to bhi naan main hoon some give me i want need pls
kilo kg packet pack packets pcs piece chalega ok okay seri sari theek thik hai fine wala
udhaar udhar pe par khaate likh kanakkula kanakku cash upi kudunga kodunga tharunga pls
दीदी भैया हाँ हां चलेगा ठीक है दो दे दो और भी वाला वाली वो जो चाहिए भैया जी मुझे दीजिए किलो पैकेट
சரி ஓகே குடுங்க கொடுங்க வேணும் அப்புறம் அண்ணா அக்கா போதும் கிலோ பாக்கெட் ஒன்னு""".split())

UNIT_WORDS = {"kilo": "kg", "kg": "kg", "litre": "l", "liter": "l", "ltr": "l"}

HISTORY_MARKERS = ["pichli baar", "pichhli baar", "last time", "pichle hafte", "pehle wala", "hamesha wala",
                   "pona thadava", "pona dhadava", "pona vaati", "kadaisiya", "munnadi vaangina", "vaangina",
                   "पिछली बार", "पिछली", "போன தடவை", "போன முறை", "வாங்கின", "usual", "same as before", "regular"]

_SCRIPT_KEEP = r"[^\w\sऀ-ॿ஀-௿ಀ-೿.]"


def normalise(text: str) -> str:
    t = text.lower()
    t = re.sub(r"(\d)([a-z]+)", r"\1 \2", t)          # 500ml -> 500 ml
    t = re.sub(_SCRIPT_KEEP, " ", t)
    t = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", t)          # keep decimal points only
    return re.sub(r"\s+", " ", t).strip()


# Request verbs ("kudunga", "दीजिए", "குடுங்க", garbled "அடுப்புண்டுங்க") carry no product meaning: drop them by ending.
_VERB_END = re.compile(r"(ங்க|ங்கள்|ுங்க|ுங்கோ|ிடுங்க|िए|िये|ीजिए|ीजिये|ाइए|ाइये)$")


def is_verb(w: str) -> bool:
    return bool(_VERB_END.search(w)) and len(w) > 3


def parse_qty(text: str) -> tuple[float | None, str]:
    """Return (qty, rest). qty is None when no quantity word/digit is present."""
    words = normalise(text).split()
    qty = None
    rest = []
    for i, w in enumerate(words):
        if qty is None:
            if re.fullmatch(r"\d+(\.\d+)?", w):
                qty = float(w); continue
            if w in NUMBERS and not (w in WEAK_NUMBERS and i == len(words) - 1):
                if w == "do" and i > 0 and rest:   # "... de do" style: 'do' after the item is filler
                    pass
                else:
                    qty = float(NUMBERS[w]); continue
        rest.append(w)
    # "aadha kilo" style: fraction followed by 'kilo' stays the fraction
    out = [w for w in rest if (w not in FILLER and not is_verb(w)) or w in ("kg", "l", "ml", "g")]
    if qty is not None:   # once the quantity is known, "do" is the verb "give" ("ek Parle-G de do"), not the number two
        out = [w for w in out if w not in ("do", "दो", "dena", "dedo")]
    elif out and out[-1] in ("do", "दो"):   # "Maggi do" = "give Maggi"
        out = out[:-1]
    return qty, " ".join(out)


def split_items(text: str) -> list[str]:
    parts = re.split(r",|;|\.\s|\.$|।|\?|!|\s+aur\s+|\s+and\s+|\s+apram\s+|\s+அப்புறம்\s+|\s+और\s+|\s+மற்றும்\s+", text, flags=re.I)
    return [p.strip() for p in parts if p and p.strip()]


def wants_history(text: str) -> bool:
    t = text.lower()
    return any(m in t for m in HISTORY_MARKERS)


def strip_history_words(text: str) -> str:
    t = text.lower()
    for m in sorted(HISTORY_MARKERS, key=len, reverse=True):
        t = t.replace(m, " ")
    for w in ("liya tha", "liya", "tha", "thadava", "vaangina", "வாங்கின", "jo", "woh", "wala", "वो", "वाला", "जो"):
        t = re.sub(rf"(?<!\w){re.escape(w)}(?!\w)", " ", t)
    return re.sub(r"\s+", " ", t).strip()
