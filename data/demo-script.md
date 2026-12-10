# Demo script and test utterances

The seed data is set up so the judges' sentence hits every capability:

- **Nandini Toned Milk (`NAN-TM500`) has stock 0**, so "ek doodh" must trigger a substitute
  (Amul Taaza `AMU-TZ500`, same pack, in stock).
- **Sharma ji's last biscuit is Good Day Cashew (`BRI-GDC100`)**, so "woh wala biscuit jo pichli baar
  liya tha" resolves from history.
- **Maggi 70g (`MAG-70`) starts at 11 with reorder level 10**, so after 2 are sold (→ 9) it shows up in the
  low-stock report and triggers a reorder draft to Sri Lakshmi Distributors (`SUP01`).
- Sharma ji has ₹340 udhaar already, so "khaate mein likh do" visibly raises the balance.
- Already low before the demo: Bourbon (3/6), Nescafe (2/3), Nandini Shubham (4/8).

## Main demo

1. "Bhaiya, main Sharma ji. 2 Maggi, ek doodh, aur woh wala biscuit jo pichli baar liya tha."
2. "Haan Amul chalega. Khaate mein likh do."
3. (shopkeeper) "Kya kya khatam ho raha hai? Supplier ko message bana do."

Expected bill: 2 × ₹15 + 1 × ₹28 + 1 × ₹30 = **₹88**. Udhaar goes from ₹340 to ₹428.

## Curveballs to rehearse

- "Nahi, doodh cancel karo, ek Parle-G de do."
- "10 Bourbon chahiye" (only 3 in stock: offer 3 + an alternative)
- "Main Priya, mera usual de do." (Amul Taaza ×2 from `get_usuals`)
- "Gowda sir here, akki 5 kg and togari bele 1 kg." (Kannada aliases)
- "Main naya customer hoon, Anjali, 1 Tata salt aur 6 ande." (new customer)
- "Sharma ji ka kitna udhaar baaki hai?"

## Credit and demand curveballs

- Rahul (limit ₹300, owes ₹120): "Rahul here, 10 Dark Fantasy udhaar pe" → ₹400 is over his ₹180 of room.
  The agent should offer cash/UPI, or fewer packs on udhaar.
- Priya has no credit limit (`null`): "khaate mein likh do" → politely refused; UPI or cash.
- "Amul Kool hai kya?" → not stocked, logged as a miss. Amul Kool is already the top missed item
  (`missed_demand.json`), so the shopkeeper's `reorder_suggestions` should mention it.
- Nandini milk shows up both as out of stock *and* as missed demand: the strongest reorder signal.

## Shopkeeper prompts

- "Kya khatam ho raha hai? Supplier ko message bana do."
- "24 Maggi aaye hain." (stock add)
- "Sharma ji ne 300 diye." (payment against udhaar)
- "Aaj ka hisaab batao." (daily summary)

## Tamil / Tanglish demo (Lakshmi akka, `C006`)

Mirrors the Hinglish demo so it can be driven in Tamil. Meanings are in [phrasebook.md](phrasebook.md).

1. "Anna, naan Lakshmi. Rendu Maggi, oru paal, apram pona thadava vaangina biscuit kudunga."
   - `paal` → Nandini Toned (out of stock) → offer Amul Taaza ₹28
   - "pona thadava vaangina biscuit" (the biscuit bought last time) → history → **Good Day Butter** (₹25)
2. "Seri, Amul paal ok. Kanakkula ezhudhunga."

Expected bill: 2 × ₹15 + ₹28 + ₹25 = **₹83**. Udhaar goes from ₹150 to ₹233 (limit ₹800).

Spoken Tamil comes out of Whisper in Tamil script (பால், மேகி): those aliases are in `products.csv` too.
