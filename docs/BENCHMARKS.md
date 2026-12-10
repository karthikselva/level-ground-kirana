# Benchmarks

Machine: Intel i3-8145U (2 cores / 4 threads), 32 GB RAM, no GPU, Windows 11. Ollama 0.40, temperature 0. The same tables are in the app (Settings → Benchmarks).

## 1. Agent scenario suite (16 scenarios, real MCP servers, DB checked)

| Model | Grounding | Run | Passed | Mean s/turn | Max s/turn | Ollama RAM GB | By language | Failed |
|---|---|---|---|---|---|---|---|---|
| qwen3:1.7b | on | run1 | 16/16 | 18.2 | 176.5 | 2.43 | Hinglish 9/9 · Tanglish 3/3 · Hindi 1/1 · Tamil 1/1 · English 2/2 | - |
| qwen3:1.7b | on | run2 | 16/16 | 11.8 | 30.1 | 2.43 | Hinglish 9/9 · Tanglish 3/3 · Hindi 1/1 · Tamil 1/1 · English 2/2 | - |
| qwen3:1.7b | off | nog | 4/16 | 17.4 | 43.1 | 2.43 | Hinglish 3/9 · Tanglish 0/3 · Hindi 0/1 · Tamil 0/1 · English 1/2 | hinglish-main, tanglish-main, hindi-main, tamil-main, english-main, hinglish-cancel, missed-demand, new-customer, tanglish-new, shop-reorder, shop-stock, shop-summary |


Ollama resident RAM at num_ctx 8192: qwen3:1.7b 2.43 GB · qwen3:4b-instruct 3.89 GB · qwen3:8b 6.68 GB.
Not yet run on the full suite: 1.7B without grounding, 4B-instruct, 8B (`bash benchmarks/run_llm_bench.sh`).

## 2. LLM quick tests
Measured on the demo laptop (Intel i3-8145U, 2C/4T, 32 GB RAM, no GPU, Windows 11) on 9-10 Dec 2026 with Ollama 0.40, temperature 0, think=false. Test A = Hinglish -> JSON. Test B = single-turn tool call test. Loop = same demo sentence with stub tool results fed back for up to 4 rounds (benchmarks/loop_test.py): PASS needs find_customer + get_purchase_history + Maggi x2 + doodh + a final reply.

| Model | Disk GB | Test A | A s | eval tok/s | Test B | Loop | Loop s | Notes |
|---|---|---|---|---|---|---|---|---|
| qwen3:1.7b | 1.4 | good JSON (items as phrases) | 15.0 | 12.6 | 0/3 (calls find_customer + get_purchase_history, waits for results before add_to_order) | 3/3 | 29 | Replies in English unless forced; fastest; tool choice good, arguments sometimes wrong (rendu -> qty 1) |
| qwen3:4b (thinking build) | 2.5 | ran out of tokens thinking | 72.4 | 5.7 | 0/3 (ignores think=false, prose reasoning, no tool calls) | not run | None | The current qwen3:4b tag is the thinking-only 2507 build: unusable on CPU |
| qwen3:4b-instruct-2507-q4_K_M | 2.5 | not run | None | None | not run | 0/3 (skips history; chatty Hinglish replies) | 95 | Best Hinglish wording, but ~95 s per turn on the i3 |
| qwen3:8b | 5.2 | best JSON (marks needs_history) | 52.3 | 3.8 | 0/3 (find_customer only, then waits) | 0/3 (every call correct but one per round: hit the 4-round cap) | 61 | Most accurate tool arguments; 60-106 s per turn on CPU |


## 3. Free hosted models
Free hosted models reachable from Hermes / OpenCode (opencode.ai Zen catalogue, 10 Dec 2026). Direct API calls without the OpenCode client return 'FreeUsageLimitError: Free models work in OpenCode'. So they cannot back this app's agent loop without a paid key; and only open-weights ones would satisfy the hackathon rule even then (grey area: hosted service).

| Id | Canonical | Open weights | Tools | Rule |
|---|---|---|---|---|
| deepseek-v4.1-flash-free | deepseek/deepseek-v4.1-flash-1017 | yes | yes | grey (open model, hosted) |
| nemotron-3.5-lightning-free | nvidia/nemotron-3.5-lightning | yes | yes | grey (open model, hosted) |
| nemotron-3.5-super-vl-free | nvidia/nemotron-3.5-super-vl-120b-a12b | yes | yes | grey (open model, hosted) |
| mimo-v2.6-flash-free | xiaomi/mimo-v2.6-flash | yes | yes | grey (open model, hosted) |
| hy4-flash-free | tencent/hy4-flash | yes | yes | grey (open model, hosted) |
| flint-40b-free | recursive/flint | yes | yes | grey (open model, hosted) |
| big-pickle | - | no | yes | out (closed) |
| iceman-free | - | no | yes | out (closed) |
| seaglass-alpha-free | - | no | yes | out (closed) |
| jev-1.13-free | typesafe/jev-1.13.0 | no | no | out (closed) |
| subq-savant-1.4-free | subquadratic/subq-savant-1.4 | no | yes | out (closed) |
| muse-ember-1.1-free | meta/muse-ember-1.1 | no | yes | out (closed) |


## 4. Text-to-speech (synthesis + Whisper-small round trip)

| Text | Engine | Synth s | Audio s | RTF | Round-trip % | Heard |
|---|---|---|---|---|---|---|
| Hindi (Devanagari) | kokoro:hf_alpha:hi | 5.97 | 5.74 | 1.04 | 82 | दूद खत्म है, अमुल ताजा अथाइस रुप्ये का चलेगा, अभी दक कुल साथ रुप्ये. |
| Hindi (Devanagari) | kokoro:hf_beta:hi | 5.55 | 5.1 | 1.09 | 78 | दूद हत्महे, अमुल ताजा अथाइस रुप्ये का चलेगा, अभी दक कुल साथ रुप्ये. |
| Hindi (Devanagari) | kokoro:hm_omega:hi | 5.86 | 5.67 | 1.03 | 78 | दूद हत्महे आमुल ताजा अथाइस रुप्ये का चलेगा अभी तक कुल साथ रुप्ये. |
| Hindi (Devanagari) | kokoro:hm_psi:hi | 5.97 | 5.72 | 1.04 | 78 | दूद हत्महे, अमुल ताजा अथाइस रुप्ये का चलेगा, अभी दक कुल साथ रुप्ये. |
| Hindi (Devanagari) | piper:hi_IN-pratham | 0.64 | 5.07 | 0.13 | 77 | दूद खत्म है, अमुल ताजा ठाइस रूपे का चलिगा, अभी तक कुल साथ रूपै. |
| Hindi (Devanagari) | piper:hi_IN-priyamvada | 1.06 | 5.94 | 0.18 | 76 | दूद कत्महें अमोल ताजा अथाइस रुपे का चलेगा अबही तक कुल साथ रुपे. |
| Tamil (script) | piper:ta_IN-rasa | 0.96 | 6.18 | 0.15 | 85 | நந்தினி பாலி இல்லை, அமுல் பால் 28 ரூபாய் சரியா இதுவரை மற்று மைன்வத்துவின்று ரூபாய் |
| Tamil (script) | kokoro:hf_alpha:hi | 11.35 | 8.75 | 1.3 | 62 | தன்னந்தினி பால் இல்லையி, தாமல் பால்யி, அத்தாயில் தாருபாயி, தாசரியாயி, தா இடவராயி முட்டம் ப |
| English | kokoro:af_heart:en-us | 8.74 | 6.63 | 1.32 | 98 | Nandini Milk is out of stock. Amultasa for 28 rupees, okay. Total so far, 30 rupees. |
| English | kokoro:am_michael:en-us | 9.45 | 7.42 | 1.27 | 98 | Nandini milk is out of stock. Amal Taza for 28 rupees, okay. Total so far, 30 rupees. |
| English | kokoro:bf_emma:en-gb | 8.55 | 6.31 | 1.35 | 86 | Nandini milk is out of stock. Amaltasa for ₹28 okay. Total so far ₹30. |
| English | piper:en_US-lessac | 0.85 | 6.4 | 0.13 | 93 | Nandini milk is out of stock, Amal Taza for 28 rubies, okay, total so far 30 rubies. |
| English | piper:en_GB-alba | 0.91 | 7.14 | 0.13 | 95 | Nandini milk is out of stock. Amel Taser for 28 rupees. Okay. Total so far 30 rupees. |
| Hinglish (romanised) via English voice | kokoro:af_heart:en-us | 6.55 | 5.61 | 1.17 | 75 | Nandini Dude caught him high, Amultasa 28 rupee Chailga, a high-tax 60 rupee. |
| Hinglish (romanised) via English voice | piper:en_US-lessac | 0.64 | 5.68 | 0.11 | 71 | Nandini dude caught him high, Amal toss a 28 rupee chelga, a pi tax 60 rupee. |
| Hinglish (romanised) via Hindi voice | kokoro:hf_alpha:hi | 10.59 | 8.6 | 1.23 | 15 | इन्नन्दीनी दूद कातम है ही इन आमल ताज़ही अठ्फाइस इन रुपे चेलगही इन अबहाइ ताकही साथ इन रुपे  |
| Hinglish (romanised) via Hindi voice | piper:hi_IN-pratham | 0.69 | 5.48 | 0.13 | 18 | नान्दीनी दुद कतम है आमल ताजा अथाए स्वूपी चिल्ग अब है ताक साथ वुपे |


## 5. Speech-to-text (synthetic utterances; products recovered)

| Utterance | Whisper | Prompt | STT s | Audio s | Script | Products | Heard |
|---|---|---|---|---|---|---|---|
| Hinglish | base | no | 3.45 | 5.61 | Urdu/Arabic | 0/2 | بیے, میںین شامدھا, دو مگی, اگ دوڑ اور وہ لبس کے دو پتری بالیت سا |
| Hinglish | base | yes | 2.39 | 5.61 | Devanagari | 0/2 | बें प्राभा दार, दू मागी, एक दूद, भो वाल पिस के दूप प्री बाल्या साँ |
| Hinglish | small | no | 7.33 | 5.61 | Devanagari | 0/2 | बिय, में, शामद, दूमा, एक दूद, औवूवाल, बिसके दूपिठ्री भालिय साँ. |
| Hinglish | small | yes | 7.41 | 5.61 | Devanagari | 1/2 | बीए में शामद है, दूमा की, एक दूध, औवूवाल बिसके दो पिट्री भालिया साद. |
| Hindi | base | no | 3.0 | 5.76 | Urdu/Arabic | 0/2 | بھیا میں شرما جی دو مگی ایک دود اور وہ والا بسکھڑ جو پچھلی بارلیا تھا |
| Hindi | base | yes | 2.6 | 5.76 | Urdu/Arabic | 0/2 | बहया में शर्मा जी। दू मैगी, पूद, भूद, भूवाला पिस्टूपिचली बारलिया تھा |
| Hindi | small | no | 7.32 | 5.76 | Devanagari | 0/2 | भेया में शर्मा जी तो मैगी, एक दूद और वो वाला बिस्कृट जो पिछली बार लिया दा. |
| Hindi | small | yes | 7.53 | 5.76 | Devanagari | 2/2 | भैया मैं शर्मा जी। दो मैगी, एक दूध, और वो वाला पिस्कृत जो पिछली बार लिया दा। |
| Tanglish | base | no | 2.59 | 5.17 | Tamil | 0/2 | அண்ணா, நலக்குஞி, இரண்டுமேகி, ஒரு பால் அப்பிற்றும் போன்ன தடவ வாங்கினே பிரிக்குடுங்கள். |
| Tanglish | base | yes | 2.65 | 5.17 | Tamil | 2/2 | அண்ணா, நலக்ஷுமி, இரண்டு மேகி, ஒரு பால், அப்பொழும் போன்று தடவ வாங்கினே பிரச்சிக்கொள்ளுங்கள் |
| Tanglish | small | no | 7.3 | 5.17 | Tamil | 0/2 | அன்னா நலக்ஷ்மி, இரண்டு மேக்கி ஒரு பால் அப்பிறகு போனத்ததான் அவள் வாங்கினே பிஸ்கத் குடுங்க |
| Tanglish | small | yes | 7.59 | 5.17 | Tamil | 2/2 | அண்ணா, நான் லட்சுமி, ரெண்டு மேகி, ஒரு பால், பிறகு போனத்தடைவை வாங்கினே பிஸ்கத் குடுங்க. |
| Tamil | base | no | 2.06 | 2.98 | Tamil | 0/1 | சரி, அமுள் பாலுக்கே, கணக்கலையும் இதுங்கள் |
| Tamil | base | yes | 1.96 | 2.98 | Tamil | 0/1 | சரி, அமுல் பாலுக்கு கணக்குல எழுதுங்க. |
| Tamil | small | no | 6.27 | 2.98 | Tamil | 0/1 | சரி, அமுழ் பால் ஊக்கே, கணக்கலையுவிதுங்க. |
| Tamil | small | yes | 6.52 | 2.98 | Tamil | 0/1 | சரி, அமுழ் பால் ஊக்கே, கணக்குல எழுதுங்க. |
| English | base | no | 1.76 | 2.97 | Latin | 2/2 | Hi, this is Priya, two Maggie and one milk please. |
| English | base | yes | 1.92 | 2.97 | Latin | 2/2 | Hi, this is Priya. Two Maggi and one milk please. |
| English | small | no | 5.87 | 2.97 | Latin | 2/2 | Hi, this is Priya. Two Maggie and one milk, please. |
| English | small | yes | 6.35 | 2.97 | Latin | 2/2 | Hi, this is Priya. Two Maggi and one milk, please. |
| Hindi-2 | base | no | 3.27 | 2.71 | Latin | 0/2 | 1 Tata Namakor Chhe & 1 Diddhu |
| Hindi-2 | base | yes | 2.09 | 2.71 | Devanagari | 0/2 | अग ताता नमकोर नचे है, खने दे दे दे दो |
| Hindi-2 | small | no | 6.26 | 2.71 | Devanagari | 0/2 | 1 ताता नमक और 6 अंदे दिदो |
| Hindi-2 | small | yes | 7.07 | 2.71 | Devanagari | 0/2 | एक ताता नमक और चहे अंदे दिदो। |
| Tamil-2 | base | no | 2.01 | 1.95 | Urdu/Arabic | 0/2 | ஒٹھாடா உப்பு இரண்டு மேகிக் குடுங்கள் |
| Tamil-2 | base | yes | 1.96 | 1.95 | Tamil | 0/2 | ஒரு தாடா, உப்பு இரண்டு மேகி குடுங்கள். |
| Tamil-2 | small | no | 6.4 | 1.95 | Tamil | 0/2 | ஒட்டாடா உப்பு இரண்டு மேகி குடுங்க |
| Tamil-2 | small | yes | 7.07 | 1.95 | Tamil | 2/2 | ஒரு தாடா, உப்பு, இரண்டு மேகி குடுங்க. |
