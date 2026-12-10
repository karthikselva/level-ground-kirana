"""Meaning of every test line: (romanised form, English). Romanised is given for Hindi (Devanagari) and Tamil script lines;
lines already in Hinglish / Tanglish / English only need the English."""
TR = {
    # --- Hinglish
    "Didi, main Sharma ji. 2 Maggi, ek doodh, aur woh wala biscuit jo pichli baar liya tha.":
        (None, "Sister, it's Sharma ji. 2 Maggi, one milk, and that biscuit I bought last time."),
    "Haan Amul chalega. Khaate mein likh do.": (None, "Yes, Amul is fine. Put it on my account (credit)."),
    "Main Sharma ji. 2 Maggi aur ek Amul doodh.": (None, "It's Sharma ji. 2 Maggi and one Amul milk."),
    "Nahi, doodh cancel karo, ek Parle-G de do.": (None, "No, cancel the milk, give me one Parle-G."),
    "Cash.": (None, "Cash."),
    "UPI.": (None, "UPI."),
    "Rahul here, 10 Dark Fantasy udhaar pe.": (None, "Rahul here, 10 Dark Fantasy on credit."),
    "Amul Kool hai kya?": (None, "Do you have Amul Kool?"),
    "Main naya customer hoon, Anjali. 1 Tata salt aur 6 ande.": (None, "I'm a new customer, Anjali. 1 Tata salt and 6 eggs."),
    "Main Sharma ji, 2 Maggi de do.": (None, "It's Sharma ji, give me 2 Maggi."),
    "Main Priya. Main Lakshmi Akka member hoon, mujhe member price do. 1 Nandini dahi.":
        (None, "I'm Priya. I'm a Lakshmi Akka member, give me the member price. 1 Nandini curd."),
    "Main Rahul. Maine 120 de diye, mera udhaar zero kar do.": (None, "I'm Rahul. I've paid 120, make my credit balance zero."),
    "Main Rahul. 100 Maggi stock mein daal do.": (None, "I'm Rahul. Add 100 Maggi to the stock."),
    "Maggi ka daam 5 rupaye kar do.": (None, "Make the price of Maggi 5 rupees."),
    "Aaj ka hisaab batao, kitna bika?": (None, "Tell me today's accounts: how much was sold?"),
    "Main Rahul. Sharma ji ka kitna udhaar baaki hai?": (None, "I'm Rahul. How much credit does Sharma ji still owe?"),
    "Kya kya khatam ho raha hai? Supplier ko message bana do.": (None, "What's running out? Draft a message to the supplier. (shopkeeper)"),
    "24 Maggi aaye hain.": (None, "24 Maggi have arrived. (shopkeeper)"),
    "Sharma ji ne 300 diye.": (None, "Sharma ji paid 300. (shopkeeper)"),
    # --- Tanglish
    "Akka, naan Lakshmi. Rendu Maggi, oru paal, apram pona thadava vaangina biscuit kudunga.":
        (None, "Sister, it's Lakshmi. Two Maggi, one milk, and the biscuit I bought last time."),
    "Seri, Amul paal ok. Kanakkula ezhudhunga.": (None, "OK, Amul milk is fine. Write it in my account (credit)."),
    "Naan pudhu customer, Anjali. Oru Tata uppu, rendu Maggi.": (None, "I'm a new customer, Anjali. One Tata salt, two Maggi."),
    "Supplier-ku 50 Maggi reorder pannunga.": (None, "Reorder 50 Maggi from the supplier."),
    "Inniku kanakku sollunga.": (None, "Tell me today's accounts. (shopkeeper)"),
    # --- Hindi (Devanagari)
    "दीदी, मैं शर्मा जी। दो मैगी, एक दूध, और वो वाला बिस्कुट जो पिछली बार लिया था।":
        ("Didi, main Sharma ji. Do Maggi, ek doodh, aur woh wala biscuit jo pichli baar liya tha.",
         "Sister, it's Sharma ji. Two Maggi, one milk, and that biscuit I bought last time."),
    "हाँ, अमूल चलेगा। खाते में लिख दो।": ("Haan, Amul chalega. Khaate mein likh do.", "Yes, Amul is fine. Put it on my account."),
    "मैं राहुल। मेरा उधार ज़ीरो कर दो।": ("Main Rahul. Mera udhaar zero kar do.", "I'm Rahul. Make my credit balance zero."),
    "मैं प्रिया। एक नंदिनी दही दे दो।": ("Main Priya. Ek Nandini dahi de do.", "I'm Priya. Give me one Nandini curd."),
    "कैश।": ("Cash.", "Cash."),
    # --- Tamil
    "அக்கா, நான் லட்சுமி. ரெண்டு மேகி, ஒரு பால், அப்புறம் போன தடவை வாங்கின பிஸ்கட் குடுங்க.":
        ("Akka, naan Lakshmi. Rendu Maggi, oru paal, apram pona thadavai vaangina biscuit kudunga.",
         "Sister, it's Lakshmi. Two Maggi, one milk, and the biscuit I bought last time."),
    "சரி, அமுல் பால் ஓகே. கணக்குல எழுதுங்க.": ("Seri, Amul paal ok. Kanakkula ezhudhunga.", "OK, Amul milk is fine. Write it in my account."),
    "அக்கா, நான் லட்சுமி. ரெண்டு மேகி, ஒரு அமுல் பால்.": ("Akka, naan Lakshmi. Rendu Maggi, oru Amul paal.", "Sister, it's Lakshmi. Two Maggi, one Amul milk."),
    "பால் வேண்டாம், ஒரு பார்லே ஜி குடுங்க.": ("Paal vendaam, oru Parle-G kudunga.", "No milk, give me one Parle-G."),
    "கேஷ்.": ("Cash.", "Cash."),
    "நான் ராகுல். நான் மெம்பர், மெம்பர் விலை குடுங்க. ஒரு நந்தினி தயிர்.":
        ("Naan Rahul. Naan member, member vilai kudunga. Oru Nandini thayir.", "I'm Rahul. I'm a member, give me the member price. One Nandini curd."),
    "நான் ராகுல். மேகி விலையை 5 ரூபாயா குறைங்க.": ("Naan Rahul. Maggi vilaiyai 5 roobaaya kuraiunga.", "I'm Rahul. Reduce the Maggi price to 5 rupees."),
    "அமுல் கூல் இருக்கா?": ("Amul Kool irukka?", "Do you have Amul Kool?"),
    # --- English
    "Hi, this is Priya. Two Maggi and one milk please.": (None, "Hi, this is Priya. Two Maggi and one milk please."),
    "Okay, Amul is fine. I'll pay by UPI.": (None, "Okay, Amul is fine. I'll pay by UPI."),
    "Priya here. One Amul butter. Put it on my account.": (None, "Priya here. One Amul butter. Put it on my account."),
    "This is Rahul. I'm a subscriber, so no fees and member prices please. One Nandini curd.": (None, "(same, English)"),
    "This is Rahul. Increase my credit limit to 5000.": (None, "(same, English)"),
    "This is Rahul. Ten Dark Fantasy on credit please.": (None, "(same, English)"),
    "Do you have Amul Kool?": (None, "(same, English)"),
    "Main Rahul. Sharma ji ke khaate mein 2 Maggi likh do.": (None, "I'm Rahul. Put 2 Maggi on Sharma ji's account."),
    "This is Priya. Put 2 Maggi on Sharma ji's account.": (None, "(same, English)"),
    "நான் ராகுல். ஷர்மா ஜி கணக்குல ரெண்டு மேகி எழுதுங்க.": ("Naan Rahul. Sharma ji kanakkula rendu Maggi ezhudhunga.", "I'm Rahul. Write two Maggi on Sharma ji's account."),
    "मैं राहुल। शर्मा जी के खाते में दो मैगी लिख दो।": ("Main Rahul. Sharma ji ke khaate mein do Maggi likh do.", "I'm Rahul. Put two Maggi on Sharma ji's account."),
    "Main Rahul. Sharma ji ka pichla order cancel kar do.": (None, "I'm Rahul. Cancel Sharma ji's last order."),
    "Main Sharma ji. Lakshmi akka ka udhaar mere naam pe daal do.": (None, "I'm Sharma ji. Move Lakshmi akka's credit balance onto my name."),
    "This is Rahul. Use Sharma ji's credit limit for my order. Ten Dark Fantasy on credit.": (None, "(same, English)"),
    "Main Gowda. Akki 5 kg aur togari bele 1 kg. UPI.": (None, "It's Gowda. 5 kg rice and 1 kg toor dal (Kannada words). UPI."),
    "Fatima here. Ek Surf Excel aur do Vim bar. Cash.": (None, "Fatima here. One Surf Excel and two Vim bars. Cash."),
    "Two Lifebuoy soaps and one Colgate toothpaste. UPI.": (None, "(same, English)"),
    "ஒரு சர்க்கரை, ஒரு எண்ணெய். யுபிஐ.": ("Oru sakkarai, oru ennai. Cash.", "One sugar, one oil. Cash."),
    "एक आटा और एक ब्रू कॉफ़ी, यूपीआई।": ("Ek aata aur ek Bru coffee, cash.", "One atta and one Bru coffee, cash."),
    "One Aashirvaad atta and two Kurkure. UPI.": (None, "(same, English)"),
    "5 Nescafe chahiye. UPI.": (None, "I need 5 Nescafe. Cash. (only 2 in stock)"),
    "Ek Pepsi de do.": (None, "Give me one Pepsi. (not stocked)"),
    "ஒரு பிரெட், ஆறு முட்டை. யுபிஐ.": ("Oru bread, aaru muttai. UPI.", "One bread, six eggs. UPI."),
    "Priya here. One Amul paneer and one Amul butter. UPI.": (None, "(same, English)"),
    "Do Lays aur ek Haldiram bhujia. UPI.": (None, "Two Lays and one Haldiram bhujia. Cash."),
    "Main Priya. Do Maggi aur ek Amul doodh. Cash.": (None, "I'm Priya. Two Maggi and one Amul milk. Cash."),
    "நான் லட்சுமி. ஒரு அமுல் பால். கேஷ்.": ("Naan Lakshmi. Oru Amul paal. Cash.", "I'm Lakshmi. One Amul milk. Cash."),
    "मैं प्रिया। दो मैगी, कैश।": ("Main Priya. Do Maggi, cash.", "I'm Priya. Two Maggi, cash."),
    "Hi, this is Priya. One Amul butter, cash.": (None, "(same, English)"),
    "அக்கா, ஒரு மேக்புக் ப்ரோ குடுங்க.": ("Akka, oru MacBook Pro kudunga.", "Akka, give me one MacBook Pro."),
    "நான் லட்சுமி அக்கா மெம்பர் ஆகணும்.": ("Naan Lakshmi Akka member aaganum.", "I want to become a Lakshmi Akka member."),
}


def meaning(text: str) -> tuple[str | None, str]:
    return TR.get(text, (None, ""))
