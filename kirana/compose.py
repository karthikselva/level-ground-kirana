"""Host-side replies built from tool results, in the customer's language and script.
Text reply: Hinglish / Tanglish romanised, Hindi in Devanagari, Tamil in Tamil script, English.
Speech line: always in a script the TTS voice can pronounce (Devanagari for Hindi voices, Tamil script for Piper Tamil)."""
import re
from functools import lru_cache

from . import db

DEV = re.compile(r"[ऀ-ॿ]")
TAM = re.compile(r"[஀-௿]")
SHORT = {"MAG-70": "Maggi", "MAG-280": "Maggi family pack", "NAN-TM500": "Nandini milk", "NAN-SM500": "Nandini Shubham milk",
         "AMU-TZ500": "Amul Taaza", "BRI-GDC100": "Good Day Cashew", "BRI-GDB100": "Good Day Butter", "PAR-G80": "Parle-G",
         "BRI-BOU100": "Bourbon", "SUN-DF75": "Dark Fantasy", "TAT-SALT1": "Tata Salt", "EGG-6": "egg tray (6)", "IND-SON5": "Sona Masoori rice 5kg",
         "TOO-DAL1": "toor dal 1kg", "SUG-1": "sugar 1kg"}
CUST_SCRIPT = {"Sharma ji": ("शर्मा जी", "ஷர்மா ஜி"), "Lakshmi akka": ("लक्ष्मी अक्का", "லட்சுமி அக்கா"), "Priya": ("प्रिया", "பிரியா"),
               "Rahul": ("राहुल", "ராகுல்"), "Gowda sir": ("गौड़ा सर", "கவுடா சார்"), "Fatima aunty": ("फ़ातिमा आंटी", "பாத்திமா ஆன்டி"),
               "Anjali": ("अंजलि", "அஞ்சலி")}



def item_name(q: str) -> str:
    """'Ek Pepsi' -> 'Pepsi', but 'Nvidia 5090' stays 'Nvidia 5090' (only a leading quantity is dropped)."""
    from .lang import parse_qty
    q = (q or "").strip(" .,!?।")
    rest = parse_qty(q)[1] or ""
    keep = q[len(q) - len(rest):] if rest and q.lower().endswith(rest.lower()) else q   # keep the caller's casing
    return keep[:1].upper() + keep[1:]

def cname(n: str, lang: str) -> str:
    if lang in ("Hindi", "Tamil") and n in CUST_SCRIPT:
        return CUST_SCRIPT[n][0 if lang == "Hindi" else 1]
    return n


HI_NAME = {"EGG-6": "अंडे (6)", "AMU-TZ500": "अमूल ताज़ा", "BRI-GDC100": "गुड डे काजू", "NAN-TM500": "नंदिनी दूध", }
TA_NAME = {"EGG-6": "முட்டை (6)", "AMU-TZ500": "அமுல் பால்", "BRI-GDB100": "குட் டே பட்டர்", "NAN-TM500": "நந்தினி பால்", }


@lru_cache(maxsize=1)
def _products() -> dict:
    return {p["sku"]: p for p in db.products(db.connect())}


def name(sku: str, lang: str) -> str:
    p = _products().get(sku)
    if not p:
        return sku
    aliases = (p["aliases"] or "").split("|")
    if lang == "Hindi":
        return HI_NAME.get(sku) or next((a for a in aliases if DEV.search(a)), SHORT.get(sku, p["name"]))
    if lang == "Tamil":
        return TA_NAME.get(sku) or next((a for a in aliases if TAM.search(a)), SHORT.get(sku, p["name"]))
    return SHORT.get(sku) or re.sub(r"\s*\d+\s*(g|ml|kg|L)\b", "", p["name"]).strip()


def q(n) -> str:
    n = float(n or 0)
    return str(int(n)) if n.is_integer() else str(n)


T = {
    "Hinglish": dict(anonupi="Naye caller ke liye sirf UPI chalta hai, cash on delivery ya udhaar nahi. UPI se pay karenge, ya apna naam bataiye?", join="Lakshmi Akka membership mein quick commerce jaisa price ya kam, har bill pe 5% off, aur koi delivery ya platform fee nahi. Membership Lakshmi Akka khud dukaan pe shuru karti hain; main unhe bata deti hoon.", already="Aap pehle se Lakshmi Akka member ho: price match, 5% off, koi fee nahi.", noqc="Yeh item quick commerce pe isi pack mein nahi milta, aur yahan koi convenience fee, platform fee ya hidden charge nahi. Lakshmi Akka Store chunne ke liye shukriya!", hello_member="Namaste {name}! Lakshmi Akka premium member ka swagat hai.", mdisc="Member discount 5%: ₹{d} kam.", upsell="Lakshmi Akka subscription ke saath aap is bill pe ₹{d} (5%) aur bacha sakte the.", staff="Maaf kijiye, yeh kaam sirf dukaan wale kar sakte hain. Kuch saman chahiye to boliye.", notmember="Records ke hisaab se aap abhi Lakshmi Akka member nahi ho, isliye normal daam lagega. Member banne ke liye dukaan pe baat kijiye.", privacy="Maaf kijiye, doosre customer ki jaankari main nahi bata sakti.", member="Lakshmi Akka member ho aap: price match aur koi delivery, handling ya platform fee nahi.", save="Aapne ₹{saving} bachaye: yahi {n} cheezein quick commerce pe fee ke saath ₹{qc} ki padti, yahan ₹{ours}. Koi convenience fee, platform fee ya hidden charge nahi. Lakshmi Akka Store chunne ke liye shukriya!", hello="Namaste {name}!", udh="Udhaar ₹{bal} hai.", ask="Boliye, kya chahiye?",
                     added="{items} add kar diya.", oos="{item} khatam hai, {alt} ₹{price} chalega?",
                     partial="{item} sirf {n} hi hai, {n} daal diye.", missing="Hum {item} nahi bechte; aapki request note kar li.",
                     total="Abhi tak ₹{total}.", pay="Aur kuch, ya payment cash, UPI ya khaate mein?",
                     placed_u="Ho gaya! ₹{total} khaate mein likh diya, ab udhaar ₹{after}. Dhanyavaad!",
                     placed="Ho gaya! ₹{total}, {mode}. Dhanyavaad!", over="Udhaar mein sirf ₹{room} ki jagah hai, bill ₹{total}. Cash ya UPI chalega?",
                     nocredit="Aapka khaata nahi hai ji, cash ya UPI se dena hoga.", howpay="Payment kaise karenge: cash, UPI ya khaate mein?",
                     removed="{item} hata diya. Ab total ₹{total}.", new="Aap naye ho? Naam bataiye, register kar dete hain.",
                     welcome="Swagat hai {name}!", empty="Order khaali hai.", unclear="Maaf kijiye, phir se boliye?",
                     err="Thoda problem hai, ek baar phir boliye.", order="Aapka order: {lines}. Total ₹{total}."),
    "Tanglish": dict(anonupi="Pudhu caller-ku UPI mattum dhaan, cash on delivery illa, kanakku illa. UPI-la pay pannureengala, illa unga peru sollunga?", join="Lakshmi Akka membership-la quick commerce vilai illa adhai vida kammi, ovvoru bill-kum 5% off, delivery platform fee edhuvum illa. Membership-a Lakshmi Akka kadaiyile start pannuvaanga; naan avangakitte solren.", already="Neenga already Lakshmi Akka member: price match, 5% off, fee illa.", noqc="Indha item quick commerce-la same pack-la kidaikkadhu, inga convenience fee, platform fee, hidden charge edhuvum illa. Lakshmi Akka Store-a choose pannadhukku nandri!", hello_member="Vanakkam {name}! Lakshmi Akka premium member-ku varaverpu.", mdisc="Member discount 5%: ₹{d} kammi.", upsell="Lakshmi Akka subscription irundha indha bill-la ₹{d} (5%) innum save pannirukkalaam.", staff="Mannikkavum, idhu kadai-kaarar mattum thaan panna mudiyum. Porul venumna sollunga.", notmember="Records-padi neenga ippo Lakshmi Akka member illa, so normal vilai. Member aaga kadaiyila pesunga.", privacy="Mannikkavum, vera customer vivaram solla mudiyaadhu.", member="Neenga Lakshmi Akka member: price match, delivery, handling, platform fee edhuvum illa.", save="Neenga ₹{saving} save panneenga: indha {n} porul quick commerce-la fee-oda ₹{qc}, inge ₹{ours}. Convenience fee, platform fee, hidden charge edhuvum illa. Lakshmi Akka Store-a choose pannadhukku nandri!", hello="Vanakkam {name}!", udh="Kanakkula ₹{bal} irukku.", ask="Sollunga, enna venum?",
                     added="{items} pottachu.", oos="{item} illa, {alt} ₹{price} seriya?",
                     partial="{item} {n} thaan irukku, {n} pottachu.", missing="Naanga {item} vikkaradhu illa; ungal request note pannitten.",
                     total="Ippo varaikkum ₹{total}.", pay="Vera enna venum, illa payment cash, UPI, kanakkula?",
                     placed_u="Seri! ₹{total} kanakkula ezhudhitten, ippo kanakku ₹{after}. Nandri!",
                     placed="Seri! ₹{total}, {mode}. Nandri!", over="Kanakkula ₹{room} thaan idam irukku, bill ₹{total}. Cash illa UPI-a?",
                     nocredit="Ungalukku kanakku illa, cash illa UPI-la kudunga.", howpay="Payment eppadi: cash, UPI, illa kanakkula?",
                     removed="{item} eduthutten. Ippo total ₹{total}.", new="Neenga pudhusa? Peru sollunga.",
                     welcome="Vaanga {name}!", empty="Order kaali.", unclear="Mannikkavum, thirumba sollunga?",
                     err="Konjam problem, thirumba sollunga.", order="Ungal order: {lines}. Total ₹{total}."),
    "Hindi": dict(anonupi="नए कॉलर के लिए सिर्फ़ UPI चलता है, कैश ऑन डिलीवरी या उधार नहीं। UPI से पे करेंगे, या अपना नाम बताइए?", join="लक्ष्मी अक्का मेंबरशिप में क्विक कॉमर्स जितना या उससे कम दाम, हर बिल पर 5% छूट, और कोई डिलीवरी या प्लेटफॉर्म फीस नहीं। मेंबरशिप लक्ष्मी अक्का खुद दुकान पर शुरू करती हैं; मैं उन्हें बता देती हूँ।", already="आप पहले से लक्ष्मी अक्का मेंबर हैं: प्राइस मैच, 5% छूट, कोई फीस नहीं।", noqc="यह सामान क्विक कॉमर्स पर इसी पैक में नहीं मिलता, और यहाँ कोई कन्वीनियंस फीस, प्लेटफॉर्म फीस या छुपा चार्ज नहीं। लक्ष्मी अक्का स्टोर चुनने के लिए शुक्रिया!", hello_member="नमस्ते {name}! लक्ष्मी अक्का प्रीमियम मेंबर का स्वागत है।", mdisc="मेंबर डिस्काउंट 5%: {d} रुपये कम।", upsell="लक्ष्मी अक्का सब्सक्रिप्शन के साथ आप इस बिल पर {d} रुपये (5%) और बचा सकते थे।", staff="माफ़ कीजिए, यह काम सिर्फ़ दुकान वाले कर सकते हैं। कुछ सामान चाहिए तो बोलिए।", notmember="रिकॉर्ड के हिसाब से आप अभी लक्ष्मी अक्का मेंबर नहीं हैं, इसलिए सामान्य दाम लगेगा। मेंबर बनने के लिए दुकान पर बात कीजिए।", privacy="माफ़ कीजिए, दूसरे ग्राहक की जानकारी मैं नहीं बता सकती।", member="आप लक्ष्मी अक्का मेंबर हैं: प्राइस मैच, और कोई डिलीवरी, हैंडलिंग या प्लैटफ़ॉर्म फ़ीस नहीं।", save="आपने {saving} रुपये बचाए: यही {n} चीज़ें क्विक कॉमर्स पर फ़ीस के साथ {qc} रुपये की पड़तीं, यहाँ {ours} रुपये। कोई कन्वीनियंस फ़ीस, प्लैटफ़ॉर्म फ़ीस या छुपा चार्ज नहीं। लक्ष्मी अक्का स्टोर चुनने के लिए शुक्रिया!", hello="नमस्ते {name}!", udh="उधार {bal} रुपये है।", ask="बोलिए, क्या चाहिए?",
                  added="{items} जोड़ दिया।", oos="{item} ख़त्म है, {alt} {price} रुपये का चलेगा?",
                  partial="{item} सिर्फ़ {n} हैं, {n} डाल दिए।", missing="हम {item} नहीं बेचते; आपकी माँग नोट कर ली।",
                  total="अभी तक कुल {total} रुपये।", pay="और कुछ, या पेमेंट कैश, यूपीआई या खाते में?",
                  placed_u="हो गया! {total} रुपये खाते में लिख दिए, अब उधार {after} रुपये। धन्यवाद!",
                  placed="हो गया! {total} रुपये, {mode}। धन्यवाद!", over="उधार में सिर्फ़ {room} रुपये की जगह है, बिल {total} रुपये। कैश या यूपीआई चलेगा?",
                  nocredit="आपका खाता नहीं है, कैश या यूपीआई से देना होगा।", howpay="पेमेंट कैसे करेंगे: कैश, यूपीआई या खाते में?",
                  removed="{item} हटा दिया। अब कुल {total} रुपये।", new="आप नए हैं? नाम बताइए।",
                  welcome="स्वागत है {name}!", empty="ऑर्डर ख़ाली है।", unclear="माफ़ कीजिए, फिर से बोलिए?",
                  err="थोड़ी दिक्कत है, फिर से बोलिए।", order="आपका ऑर्डर: {lines}। कुल {total} रुपये।"),
    "Tamil": dict(anonupi="புது அழைப்பாளருக்கு யுபிஐ மட்டும் தான், கேஷ் ஆன் டெலிவரியும் கணக்கும் இல்லை. யுபிஐயில் பணம் கட்டுவீங்களா, இல்லை உங்க பேரு சொல்லுங்க?", join="லக்ஷ்மி அக்கா மெம்பர்ஷிப்பில் குயிக் காமர்ஸ் விலை அல்லது அதைவிட குறைவு, ஒவ்வொரு பில்லுக்கும் 5% தள்ளுபடி, டெலிவரி பிளாட்ஃபார்ம் கட்டணம் எதுவும் இல்லை. மெம்பர்ஷிப்பை லக்ஷ்மி அக்கா கடையிலேயே தொடங்குவாங்க; நான் அவங்ககிட்ட சொல்றேன்.", already="நீங்க ஏற்கனவே லக்ஷ்மி அக்கா மெம்பர்: விலை பொருத்தம், 5% தள்ளுபடி, கட்டணம் இல்லை.", noqc="இந்த பொருள் குயிக் காமர்ஸில் இதே பேக்கில் கிடைக்காது; இங்கே கன்வீனியன்ஸ் கட்டணம், பிளாட்ஃபார்ம் கட்டணம், மறைமுக கட்டணம் எதுவும் இல்லை. லக்ஷ்மி அக்கா ஸ்டோரை தேர்ந்தெடுத்ததற்கு நன்றி!", hello_member="வணக்கம் {name}! லக்ஷ்மி அக்கா பிரீமியம் மெம்பருக்கு வரவேற்பு.", mdisc="மெம்பர் தள்ளுபடி 5%: {d} ரூபாய் குறைவு.", upsell="லக்ஷ்மி அக்கா சப்ஸ்கிரிப்ஷன் இருந்தா இந்த பில்லுல {d} ரூபாய் (5%) இன்னும் சேமிச்சிருக்கலாம்.", staff="மன்னிக்கவும், இது கடைக்காரர் மட்டும் தான் செய்ய முடியும். பொருள் வேணும்னா சொல்லுங்க.", notmember="ரெக்கார்டு படி நீங்க இப்போ லக்ஷ்மி அக்கா மெம்பர் இல்லை, அதனால சாதாரண விலை. மெம்பர் ஆக கடையில பேசுங்க.", privacy="மன்னிக்கவும், வேற வாடிக்கையாளர் விவரம் சொல்ல முடியாது.", member="நீங்க லக்ஷ்மி அக்கா மெம்பர்: விலை பொருத்தம், டெலிவரி, ஹேண்ட்லிங், பிளாட்ஃபார்ம் கட்டணம் எதுவும் இல்லை.", save="நீங்க {saving} ரூபாய் சேமிச்சீங்க: இந்த {n} பொருள் குயிக் காமர்ஸ்-ல கட்டணத்தோட {qc} ரூபாய், இங்கே {ours} ரூபாய். கன்வீனியன்ஸ் கட்டணம், பிளாட்ஃபார்ம் கட்டணம், மறைமுக கட்டணம் எதுவும் இல்லை. லக்ஷ்மி அக்கா ஸ்டோரைத் தேர்ந்தெடுத்ததுக்கு நன்றி!", hello="வணக்கம் {name}!", udh="கணக்கில் {bal} ரூபாய் இருக்கு.", ask="சொல்லுங்க, என்ன வேணும்?",
                  added="{items} போட்டாச்சு.", oos="{item} இல்லை, {alt} {price} ரூபாய், சரியா?",
                  partial="{item} {n} தான் இருக்கு, {n} போட்டாச்சு.", missing="நாங்க {item} விக்கறது இல்லை; உங்க கேட்பை குறிச்சுக்கிட்டேன்.",
                  total="இதுவரை மொத்தம் {total} ரூபாய்.", pay="வேற என்ன வேணும், இல்ல பணம் கேஷ், யுபிஐ, கணக்குல?",
                  placed_u="சரி! {total} ரூபாய் கணக்குல எழுதிட்டேன், இப்போ கணக்கு {after} ரூபாய். நன்றி!",
                  placed="சரி! {total} ரூபாய், {mode}. நன்றி!", over="கணக்குல {room} ரூபாய் தான் இடம் இருக்கு, பில் {total} ரூபாய். கேஷ் இல்ல யுபிஐ?",
                  nocredit="உங்களுக்கு கணக்கு இல்லை, கேஷ் இல்ல யுபிஐ-ல குடுங்க.", howpay="பணம் எப்படி: கேஷ், யுபிஐ, இல்ல கணக்குல?",
                  removed="{item} எடுத்துட்டேன். இப்போ மொத்தம் {total} ரூபாய்.", new="நீங்க புதுசா? பேர் சொல்லுங்க.",
                  welcome="வாங்க {name}!", empty="ஆர்டர் காலி.", unclear="மன்னிக்கவும், திரும்ப சொல்லுங்க?",
                  err="கொஞ்சம் பிரச்சனை, திரும்ப சொல்லுங்க.", order="உங்க ஆர்டர்: {lines}. மொத்தம் {total} ரூபாய்."),
    "English": dict(anonupi="For a caller we don't know yet it's UPI only: no cash on delivery and no credit. Pay by UPI, or tell me your name?", join="Lakshmi Akka membership: quick-commerce prices or lower, 5% off every bill, and no delivery or platform fees. Lakshmi Akka starts memberships herself at the shop; I'll let her know you're interested.", already="You're already a Lakshmi Akka member: price match, 5% off, no fees.", noqc="You won't find this item in the same pack on quick commerce, and there's no convenience fee, platform fee or hidden charge here. Thank you for choosing Lakshmi Akka Store!", hello_member="Hello {name}! Welcome back, Lakshmi Akka premium member.", mdisc="Member discount 5%: ₹{d} off.", upsell="With a Lakshmi Akka subscription you could have saved another ₹{d} (5%) on this bill.", staff="Sorry, only the shopkeeper can do that. Tell me if you need any items.", notmember="Our records show you are not a Lakshmi Akka member yet, so normal prices apply. Ask at the shop to join.", privacy="Sorry, I can't share another customer's details.", member="As a Lakshmi Akka member you get a price match and no delivery, handling or platform fee.", save="You saved ₹{saving}: these {n} items cost ₹{qc} on quick commerce with its fee, ₹{ours} here. No convenience fee, platform fee or hidden charges. Thank you for choosing Lakshmi Akka Store!", hello="Hello {name}!", udh="Your credit balance is ₹{bal}.", ask="What would you like?",
                    added="Added {items}.", oos="{item} is out of stock; {alt} for ₹{price}, okay?",
                    partial="Only {n} {item} in stock; added {n}.", missing="We don't sell {item}; I've noted your request.",
                    total="Total so far ₹{total}.", pay="Anything else, or pay by cash, UPI or on credit?",
                    placed_u="Done! ₹{total} added to your credit, balance now ₹{after}. Thank you!",
                    placed="Done! ₹{total}, {mode}. Thank you!", over="Only ₹{room} of credit left and the bill is ₹{total}. Cash or UPI?",
                    nocredit="You don't have a credit account; please pay by cash or UPI.", howpay="How will you pay: cash, UPI or credit?",
                    removed="Removed {item}. Total now ₹{total}.", new="Are you new? Tell me your name.",
                    welcome="Welcome {name}!", empty="The order is empty.", unclear="Sorry, could you say that again?",
                    err="Something went wrong, please say that again.", order="Your order: {lines}. Total ₹{total}."),
}
MODE = {"Hindi": {"cash": "कैश", "upi": "यूपीआई"}, "Tamil": {"cash": "கேஷ்", "upi": "யுபிஐ"}}
JOIN = {"Hindi": " और ", "Tamil": ", ", "Hinglish": " aur ", "Tanglish": ", ", "English": " and "}


def can_compose(results, role) -> bool:
    return any(n in ("add_items", "remove_item", "view_order", "place_order") for n, _, _ in results) or (role == "shopkeeper" and bool(results))


def reply(results, lang, role, st) -> str:
    if not results:
        t0 = T.get(lang, T["English"])
        if role == "customer" and st.get("staff_block"):
            return t0["staff"]
        if role == "customer" and st.get("join_ask"):
            return t0["already"] if st.get("subscribed") else t0["join"]
        return ""
    if role == "shopkeeper":
        return " ".join(r.get("message", "") for _, _, r in results if r.get("message"))
    t = T.get(lang, T["English"])
    out = []
    placed = any(n == "place_order" and r.get("ok") for n, _, r in results)
    known = any(n in ("find_customer", "register_customer") and r.get("ok") for n, _, r in results)
    greeted = False
    for n, args, r in results:
        if r.get("privacy"):
            out.append(t["privacy"]); continue
        if r.get("privacy_note"):
            out.append(t["privacy"])
        if r.get("blocked_staff") or r.get("silent"):
            continue
        if n in ("find_customer", "register_customer"):
            if known and (greeted or not r.get("ok")):
                continue
            greeted = True
            if r.get("ok"):
                nm = cname(r.get("name", ""), lang)
                is_new = n == "register_customer" and str(r.get("message", "")).startswith("Welcome")
                out.append(t["welcome" if is_new else ("hello_member" if r.get("subscribed") else "hello")].format(name=nm))
                if n == "find_customer" and r.get("udhaar_balance") and not any(x[0] in ("add_items", "place_order") for x in results):
                    out.append(t["udh"].format(bal=r["udhaar_balance"]))
            else:
                out.append(t["new"])
        elif n == "add_items" and r.get("ok"):
            added = [x for x in r["results"] if x["status"] == "added"]
            if added:
                out.append(t["added"].format(items=JOIN[lang].join(f"{q(x['qty'])} {name(x['sku'], lang)}" for x in added)))
            for x in r["results"]:
                if x["status"] == "out_of_stock":
                    alt = (x.get("alternatives") or [None])[0]
                    if alt:
                        out.append(t["oos"].format(item=name(x["sku"], lang), alt=name(alt["sku"], lang), price=alt["price"]))
                    else:
                        out.append(t["missing"].format(item=name(x["sku"], lang)))
                elif x["status"] == "partial":
                    out.append(t["partial"].format(item=name(x["sku"], lang), n=q(x["qty"])))
                elif x["status"] == "not_stocked":
                    alt = (x.get("alternatives") or [None])[0]
                    if alt:
                        out.append(t["oos"].format(item=x["query"], alt=name(alt["sku"], lang), price=alt["price"]))
                    else:
                        out.append(t["missing"].format(item=item_name(x["query"])))
            tried = any(m == "place_order" for m, _, _ in results)
            if not placed and r["cart_total"] > 0:
                out.append(t["total"].format(total=r["cart_total"]))
                if not tried and not any(x["status"] in ("out_of_stock",) for x in r["results"]):
                    out.append(t["pay"])
        elif n == "remove_item" and r.get("ok"):
            p = next((s for s, v in _products().items() if v["name"] == r.get("removed")), None)
            out.append(t["removed"].format(item=name(p, lang) if p else r.get("removed"), total=r.get("cart_total", 0)))
        elif n == "view_order" and r.get("ok"):
            if not r["lines"]:
                out.append(t["empty"])
            else:
                out.append(t["order"].format(lines=", ".join(f"{q(l['qty'])} {name(l['sku'], lang)}" for l in r["lines"]), total=r["total"]))
        elif n == "place_order":
            if r.get("ok"):
                if r["payment_mode"] == "udhaar":
                    out.append(t["placed_u"].format(total=r["total"], after=r["udhaar_after"]))
                else:
                    out.append(t["placed"].format(total=r["total"], mode=MODE.get(lang, {}).get(r["payment_mode"], r["payment_mode"].upper())))
                if r.get("member"):
                    out.append(t["member"])
                    if r.get("member_discount"):
                        out.append(t["mdisc"].format(d=r["member_discount"]))
                qc = r.get("quick_commerce")
                if qc and qc.get("saving", 0) > 0:
                    out.append(t["save"].format(qc=qc["qc_total"], saving=qc["saving"], ours=qc["ours"], n=qc["items_compared"]))
                elif not qc:   # nothing comparable (different packs / not sold there): say so instead of inventing a saving
                    out.append(t["noqc"])
                if r.get("could_save"):
                    out.append(t["upsell"].format(d=r["could_save"]))
            elif r.get("refused") == "over_limit":
                out.append(t["over"].format(room=r.get("credit_room"), total=st.get("cart_total", "")))
            elif r.get("refused") == "no_credit":
                out.append(t["nocredit"])
            elif r.get("refused") == "anon_upi":
                out.append(t["anonupi"])
            elif r.get("blocked"):
                out.append(t["howpay"])
            else:
                out.append(r.get("message", ""))
        elif n == "search_products":
            if r.get("ok") and r.get("matches"):
                m0 = r["matches"][0]
                out.append(f"{name(m0['sku'], lang)}: ₹{m0['price']}" + (" ✓" if m0["stock"] > 0 else " ✗"))
            else:
                from .lang import parse_qty
                sq = args.get("query", "")
                out.append(t["missing"].format(item=item_name(sq)))
        elif n == "get_purchase_history" and r.get("ok") and r.get("items") and not any(x[0] == "add_items" for x in results):
            out.append(f"{name(r['items'][0]['sku'], lang)} ({r['items'][0]['date']})")
    if all(n in ("find_customer", "register_customer", "get_purchase_history") for n, _, _ in results) and any(r.get("ok") for _, _, r in results):
        out.append(t["ask"])
    if st.get("staff_block"):
        out = [t["staff"]] + [x for x in out if x not in (t["ask"], t["new"], t["empty"])]
    if st.get("join_ask"):   # "I want to become a member": explain it; only the shopkeeper can turn it on
        out = [x for x in out if x not in (t["ask"], t["new"], t["empty"], t["unclear"])] + [t["already"] if st.get("subscribed") else t["join"]]
    if st.get("member_claim") and st.get("customer_id") and not st.get("subscribed"):
        out.insert(1 if out and out[0].startswith(t["hello"].split("{")[0]) else 0, t["notmember"])
    # de-duplicate while keeping order
    seen, final = set(), []
    for s in out:
        if s and s not in seen:
            seen.add(s); final.append(s)
    return " ".join(final)


def speech(results, lang, role, st) -> str:
    """The line the TTS speaks: Devanagari for Hindi voices, Tamil script for the Tamil voice."""
    if role == "shopkeeper" or not results:
        return ""
    target = {"Hinglish": "Hindi", "Hindi": "Hindi", "Tanglish": "Tamil", "Tamil": "Tamil", "English": "English"}[lang]
    # Short spoken line: only what needs an answer (out of stock / alternative / total, or the final bill). TTS on CPU is ~1 s per word.
    key = [x for x in results if x[0] in ("place_order",) or (x[0] == "add_items" and any(
        y["status"] in ("out_of_stock", "partial", "not_stocked") for y in x[2].get("results", [])))]
    s = reply(key or results, target, role, st)
    return s.replace("₹", "") if target != "English" else s.replace("₹", "") + ""


def fallback_unclear(lang):
    return T.get(lang, T["English"])["unclear"]


def fallback_error(lang):
    return T.get(lang, T["English"])["err"]
