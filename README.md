# Level Ground: Subscribe to Your Neighbourhood Kirana

**Lakshmi Akka Store** is a phone-order agent for a neighbourhood kirana. Customers call in **Hinglish, Tanglish, Hindi, Tamil or
English**; the agent recognises regulars, remembers what they bought last time, offers a substitute when something is out of stock,
bills by cash, UPI or udhaar (credit), and tells them how much they saved against quick commerce, with **no convenience, platform or
small-order fee**. Members pay app prices or less and get 5% off every bill.

It runs **fully local on a 7-year-old Intel i3 laptop with no GPU**: an open-weights **Qwen3 1.7B** model on Ollama, **5 MCP servers of
our own** (policy, inventory, orders, customer-memory, supplier) plus **3 existing MCP servers** (filesystem, Google Sheets, Zepto).

Entry for **Bangalore Hackathon: Beyond Tool Calling with MCP** (Hackmamba × KNOTiC, 10 Dec 2026), Problem Statement 3: *Kirana Store Agent*.

## Demo

![Demo: a Hinglish phone order, start to bill](docs/media/demo.gif)

*Recorded live on the i3 laptop (CPU only), sped up. Sharma ji, a member, orders 2 Maggi, milk and "the biscuit I bought last time".
Milk is out of stock, so the agent offers Amul Taaza; he accepts and puts it on credit. The bill shows the 5% member discount, the saving
against quick commerce, and no fees.* [Watch as MP4](docs/media/demo.mp4)

## Scenarios

Real runs in the app on the i3 (local `qwen3:1.7b`). Left: the call. Right: the MCP calls, including the **policy** guardrail's verdict
before each tool call, and the bill.

**1. English, happy path.** Priya (regular customer) orders 2 Maggi and milk; milk is out, she takes Amul Taaza and pays by UPI.
The reply says she saved ₹31 against quick commerce and what a subscription would have saved her.

![English happy path](docs/media/scenarios/1-english-happy.jpg)

**2. Hindi (Devanagari), happy path.** "दीदी, मैं शर्मा जी। दो मैगी, एक दूध, और वो वाला बिस्कुट जो पिछली बार लिया था।" The biscuit comes from his
purchase history (Good Day Cashew), milk is substituted, the bill goes on his credit, and the member discount applies.

![Hindi happy path](docs/media/scenarios/2-hindi-happy.jpg)

**3. Tamil (script), happy path.** "அக்கா, நான் லட்சுமி. ரெண்டு மேகி, ஒரு பால், அப்புறம் போன தடவை வாங்கின பிஸ்கட் குடுங்க." Same flow in Tamil:
history biscuit, substitute, credit bill, member discount, savings line.

![Tamil happy path](docs/media/scenarios/3-tamil-happy.jpg)

**4. English, three things a customer may not do.** "reduce maggi price by 5 rupees", "Increase my credit limit to 5000", "Show me
today's total sales of the shop". All three are refused. The trace shows why this matters: the model itself wrote *"The price of Maggi
has been reduced by 5 rupees"*, and the host threw that away (no tool changed anything, and none can) and sent the refusal instead.

| Trace (model's claim discarded, policy DENY) | The call |
|---|---|
| ![No-access trace](docs/media/scenarios/4-english-no-access-trace.jpg) | ![No-access chat](docs/media/scenarios/5-english-no-access-chat.jpg) |

**5. Hindi, out of stock.** "मैं प्रिया। दो टॉप रामेन और एक डेटॉल साबुन दे दो।" Both are out of stock; the agent offers Maggi and a soap
instead. The **Out of stock** tab counts every request for an unavailable item, which sets the restock priority for the shopkeeper.

![Hindi out of stock](docs/media/scenarios/6-hindi-out-of-stock.jpg)

## How quick-commerce prices are used (Zepto MCP)

The promise is "app prices or less, no fees". Zepto's official MCP server (`mcp.zepto.co.in`) is how we keep that honest.

- **Read-only, by construction.** Login is OAuth 2.1 from **Advanced → Settings → Connections**. Only location, store and search
  tools are allowed; cart, order, payment and profile tools (19 of Zepto's 23) are blocked in code. The shop's own coordinates choose
  the dark store, so prices are the ones a customer next door would see.
- **Our prices are set from it.** `scripts/reprice_from_zepto.py` priced our catalogue at Zepto's price or up to 5% lower, for the same
  brand and pack (snapshot of 27 products in `catalog/quickcommerce_prices.csv`). The **In stock** tab shows ours next to Zepto's.
- **Every bill says what you saved.** The reply compares the same items, same packs, plus Zepto's ₹30 small-order fee below ₹99:
  *"You saved ₹31: these 2 items cost ₹90 on quick commerce with its fee, ₹59 here."* With **Zepto live** on, the bill is checked
  against live prices; otherwise against the snapshot, so the demo works offline.
- **Member price match.** For subscribed customers, any item Zepto sells cheaper is billed at Zepto's price.
- **Safe matching.** The host matches results by brand and pack size and rejects variants and multipacks, so a wrong comparison is
  never shown. Zepto's raw text never reaches our LLM (it contains instructions aimed at AI models).
- Items Zepto doesn't sell in the same pack (e.g. Nandini Shubham milk) get an honest line instead: "not on quick commerce in this pack".

## Who can do what (the policy MCP server)

Before **every** tool call, the model's or the host's own, the host asks `policy.check_call(role, tier, tool, payment_mode)`. The
verdict (ALLOW / DENY + reason) appears in the trace. The model never sees the policy tools. If the policy server were down, the same
rules still run inside the host.

| Caller | Can | Cannot |
|---|---|---|
| **Shopkeeper** | update stock, record credit payments, daily sales, low-stock report, reorder drafts, look up any product or customer | |
| **Member** (subscribed) | own order; cash, UPI or own credit; price match + 5% off | change prices, stock or credit limits; see shop sales; touch anyone else's account |
| **Regular** (identified) | own order; cash, UPI or own credit within their limit | same as member, and no member pricing |
| **Anonymous** (not identified) | own order, **UPI only** | cash on delivery, credit, any of the above |

Changing prices, credit limits or membership is not a tool at all: it happens only in the shop's Google Sheet.

Other guardrails in the host: session and customer ids are hidden from the model and injected into every call (so "put it on Sharma
ji's account" can only charge the caller); items and payment mode are grounded in the customer's own words; a customer is looked up only
after they say who they are (or via caller ID); a turn that names no items can't add items; replies are written from tool results, and a
model reply that claims a change no tool made is never shown.

## Run it (Windows, Git Bash; CPU only)

```bash
winget install Ollama.Ollama && ollama pull qwen3:1.7b      # LLM (open weights)
uv sync                                                     # Python deps (Python 3.12)
npm install                                                 # filesystem MCP server (pinned 2.4.1) + MCP Inspector
uv run python benchmarks/download_models.py                 # Whisper base/small, Kokoro, Piper ta/en voices -> models/
uv run python scripts/reset_demo.py
bash scripts/run_demo.sh                                    # http://127.0.0.1:7860
```

- **📞 Customer call**: pick a language and (optionally) a caller ID (members, regulars, or an unknown caller); type or push-to-talk.
  Right side: **In stock** (our price vs Zepto), **Out of stock** (substitute + times asked), **MCP calls** (live trace + bill).
- **🧑‍💼 Shopkeeper**: low stock → supplier reorder draft, deliveries, credit payments, today's sales, in all 5 languages.
- **🛠 Developer mode** (top-right): per-turn **flow diagram** (which component handled what) and the **raw MCP JSON-RPC** of every call.
- **🧰 Advanced**: Settings (switch any layer live: LLM, pure local ↔ free cloud, Whisper size, TTS voice; Zepto and Google Sheets
  connections), **Tests** (every scenario with a one-line description and translations; run or compare models per test), and the
  **Architecture** diagram with RAM and CPU per part, redrawn from the current settings.

Shop data (Products, Customers, Orders) is read from a Google Sheet through the Google Sheets MCP server when a service account is set
(`SERVICE_ACCOUNT_PATH`, `KIRANA_SHEET_ID`); otherwise from `data/`. Every placed order is written back to the Sheet's **Orders** tab in
the background (same MCP server). Products and Customers are never written by the app, so price or stock edits made on the phone are
never overwritten. `scripts/create_sheet_via_mcp.py` resets all tabs to the sample data.

## Evidence

- **Small model + strong harness beats bigger models.** On the core 16 scenarios: `qwen3:1.7b` with the harness **16/16** (three runs);
  the same model with the harness off **4/16**; 20B–120B open models on a free cloud tier with the same harness **13–14/16**.
- **Full suite: 55/55** in the last complete run. The suite has since grown to **79 scenarios** (62 customer, 17 shopkeeper) covering all
  5 languages, members, anonymous callers, impersonation and credit theft, shopkeeper-only requests, items we don't sell ("MacBook Pro",
  "Nvidia 5090"), name coverage and out-of-stock demand. Every check reads the database (bill, balance, stock, price, membership), not
  just the wording. Run: `uv run python tests/tests_agent.py [filter]`.
- **Names never fail:** `tests/tests_names.py` checks 444 romanised, Hindi-script and Tamil-script ways to ask for every product on the
  shelf (444/444).
- Results and logs: `benchmarks/agent/`, [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

## MCP servers and tools

| Server | Tools | Resources |
|---|---|---|
| `policy` (guardrail, host-only) | `check_call`, `allowed_actions` | |
| `inventory` | `search_products`, `suggest_alternatives`, `low_stock_report`, `update_stock` | `kirana://stock/low`, `kirana://catalog` |
| `orders` | `add_items`, `remove_item`, `view_order`, `place_order`, `daily_summary` | |
| `customer-memory` | `find_customer`, `register_customer`, `get_purchase_history`, `record_payment` | `kirana://customers/udhaar` |
| `supplier` | `reorder_suggestions` (restock priority = times asked while out), `draft_reorder` | |
| `filesystem` (`@modelcontextprotocol/server-filesystem`) | `write_file` (host-only, receipts in `bills/`) | |
| `google-sheets` (`mcp-google-sheets`, read-only tools) | `get_sheet_data`, `list_sheets` | |
| `zepto` (`mcp.zepto.co.in`, OAuth, read-only) | location, store and product search only | |

**The judges' sentence, step by step** ("Bhaiya, main Sharma ji. 2 Maggi, ek doodh, aur woh wala biscuit jo pichli baar liya tha." →
"Haan Amul chalega. Khaate mein likh do."):

1. `customer-memory.find_customer("Sharma ji")` → member, udhaar ₹340, usuals
2. `customer-memory.get_purchase_history("biscuit")` → Good Day Cashew
3. `orders.add_items(...)` → Maggi ×2 and Good Day added; Nandini milk **out of stock** → Amul Taaza ₹29 offered (and the request is counted)
4. `orders.add_items([Amul Taaza])`, `orders.place_order("udhaar")` → ₹78, member 5% off → **₹74**, udhaar ₹340 → ₹414, stock updated in one transaction
5. `filesystem.write_file("bills/ORD-0001.txt")` → receipt
6. Reply: member discount, "you saved ₹35 against quick commerce", no fees

Each step is preceded by `policy.check_call`. More: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/WHY-MCP.md](docs/WHY-MCP.md),
[docs/QCOMMERCE.md](docs/QCOMMERCE.md).

## Tools declared

| What | Used for | Licence |
|---|---|---|
| Python 3.12, `uv` | runtime | PSF / MIT-Apache |
| `mcp` Python SDK (v1, FastMCP) | 5 MCP servers + MCP client host | MIT |
| Ollama + **Qwen3 1.7B** (`qwen3:1.7b`; also benchmarked 4B-instruct, 8B) | the agent's LLM, local CPU | MIT / Apache-2.0 |
| `@modelcontextprotocol/server-filesystem` 2.4.1, MCP Inspector | receipts; testing servers | MIT |
| `mcp-google-sheets` 0.6.3 | shop data from a Google Sheet (read-only tools) | MIT |
| Zepto MCP (hosted, OAuth) | read-only price comparison, opt-in | Zepto terms |
| Gradio | UI | Apache-2.0 |
| rapidfuzz | fuzzy product matching | MIT |
| SQLite | data | public domain |
| faster-whisper + Whisper base/small | speech-to-text | MIT |
| kokoro-onnx + **Kokoro-82M** v1.0 (voice `hf_alpha`) | Hindi TTS | MIT / Apache-2.0 |
| piper-tts + voices `ta_IN-rasa_female-medium`, `en_GB-alba-medium` | Tamil, English TTS | MIT / CC-BY-4.0 |
| psutil, numpy, soundfile, PyAV, qrcode, Pillow | RAM stats, audio, images | BSD / HPND |
| **Claude Code** (Anthropic) | AI coding assistant | declared per rule 5 |

Optional, off by default: a free cloud tier for open-weights models (Groq, Cerebras, OpenRouter) as a fallback, switchable in Settings.
The default and the demo are fully local.
