import sys as _s; from pathlib import Path as _P; _s.path.insert(0, str(_P(__file__).resolve().parents[1]))
import sys; sys.stdout.reconfigure(encoding="utf-8")
from kirana import db
from kirana.lang import parse_qty, split_items
from kirana.match import match_product
db.reset()
P = db.products(db.connect())
cases = [("2 Maggi","MAG-70",2),("ek doodh","NAN-TM500",1),("rendu Maggi","MAG-70",2),("oru paal","NAN-TM500",1),
 ("दूध","NAN-TM500",None),("பால்","NAN-TM500",None),("aadha kilo cheeni","SUG-1",0.5),("magi","MAG-70",None),
 ("Amul","AMU-TZ500",None),("amul paal","AMU-TZ500",None),("1 Tata salt","TAT-SALT1",1),("6 ande","EGG-6",6),
 ("teen anda","EGG-6",3),("Parle-G","PAR-G80",None),("10 Bourbon","BRI-BOU100",10),("akki 5 kg","IND-SON5",5),
 ("togari bele 1 kg","TOO-DAL1",1),("Dark Fantasy","SUN-DF75",None),("two maggi","MAG-70",2),("one milk","NAN-TM500",1),
 ("दो मैगी","MAG-70",2),("एक दूध","NAN-TM500",1),("இரண்டு மேகி","MAG-70",2),("ஒரு பால்","NAN-TM500",1),("ரெண்டு மேகி","MAG-70",2),
 ("muttai aaru","EGG-6",6),("Good Day","BRI-GDC100",None),("Amul Kool",None,None),("500 ml",None,None),("thayir","NAN-CRD200",None)]
bad=0
for q,sku,qty in cases:
    n, rest = parse_qty(q); m = match_product(rest or q, P)
    got = m[0][0]["sku"] if m else None
    ok = got == sku and (qty is None or n == qty)
    bad += not ok
    print("OK " if ok else "BAD", q, "->", got, n, [ (p["sku"],s) for p,s in m])
print("split:", split_items("2 Maggi, ek doodh, aur woh wala biscuit jo pichli baar liya tha"))
print("split:", split_items("Rendu Maggi, oru paal, apram pona thadava vaangina biscuit kudunga"))
print("FAILS", bad)
