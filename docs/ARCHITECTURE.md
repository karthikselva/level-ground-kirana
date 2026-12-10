# Architecture: speech → LLM → MCP → speech

The running app draws this diagram itself (🗺 **Architecture** tab), and **Developer mode** redraws it for every turn,
with numbered arrows carrying the actual text, tool arguments and results.

```mermaid
flowchart LR
  C([Customer<br/>browser · mic · speaker]) -- "1 audio (push-to-talk)" --> STT[Speech-to-text<br/>faster-whisper<br/>hi: small · ta/en: base<br/>+ script prompt]
  STT -- "2 transcript (Devanagari / Tamil / English)" --> H
  C -- "1' typed Hinglish / Tanglish / Hindi / Tamil / English" --> H
  subgraph Host["Agent host · kirana/agent.py"]
    H[MCP client + tool loop<br/>role tool sets · hidden session_id<br/>guardrails: ground calls in customer's words]
    CMP[Reply composer<br/>tool results → customer's language]
  end
  H -- "3 chat: prompt + history + tool schemas" --> LLM[(LLM · Ollama<br/>qwen3:1.7b open weights · CPU)]
  LLM -- "4 tool_calls" --> H
  H -- "4b before EVERY tool call: check_call(role, tier, tool, payment)" --> POL[MCP policy · guardrail<br/>shopkeeper / member / regular / anonymous<br/>allowed actions · allow or deny + reason]
  POL -- "allow / deny" --> H
  H -- "5 tools/call (stdio JSON-RPC)" --> INV[MCP inventory<br/>search · alternatives · low stock · update stock]
  H -- "5" --> ORD[MCP orders<br/>add_items · remove · view · place_order · daily_summary]
  H -- "5" --> CUS[MCP customer-memory<br/>find · register · history · payments]
  H -- "5" --> SUP[MCP supplier<br/>reorder suggestions · WhatsApp draft]
  INV & ORD & CUS & SUP -- "6 SQL (WAL, one txn per bill)" --> DB[(SQLite kirana.db)]
  H -- "0 at start / Reset: get_sheet_data x3" --> GS[MCP google-sheets<br/>mcp-google-sheets, read-only tools]
  GS -- "Sheets API, read-only service account" --> SHEET[(Google Sheet<br/>Products · Customers · Orders)]
  H -- "0 seed" --> DB
  H -- "7 write_file (host-only)" --> FS[MCP filesystem<br/>@modelcontextprotocol/server-filesystem]
  FS --> B[(bills/ORD-xxxx.txt)]
  H -- "8a after a bill (opt-in): search, read-only" --> ZP[MCP zepto<br/>mcp.zepto.co.in · OAuth · cart/order tools blocked]
  ZP -- "live prices near the shop" --> ZAPI[(Zepto dark store)]
  H -- "8" --> CMP
  CMP -- "9 short line in Devanagari / Tamil / English" --> TTS[Text-to-speech<br/>Kokoro-82M hi · Piper ta, en]
  TTS -- "10 audio" --> C
  CMP -- "reply text" --> C
```

## Why it is built this way (decisions backed by benchmarks/)

| Decision | Evidence |
|---|---|
| **qwen3:1.7b** is the default LLM | Only model fast enough on the i3 (≈11 s/turn, 16/16 scenarios with guardrails). 8B gets arguments right but takes 60–100 s per turn on CPU. `qwen3:4b` (thinking build) ignores `think=false`. |
| **One `add_items` call with all items; history resolved inside the tool** | Small models do one call per round; every round costs 5–25 s on CPU. Resolving "woh wala biscuit jo pichli baar liya tha" inside `orders` keeps a turn to ~2 rounds. |
| **Host guardrails** (grounding) | The 1.7B model picks the right tools but sometimes the wrong arguments (`rendu Maggi` → qty 1, `cash` when the customer said `khaate mein`). The host checks quantities, payment mode and accepted alternatives against the customer's own words. Every host-made call is labelled `host` in the trace. Toggle in Settings to see the model alone. |
| **Host composes the reply** from tool results | Language and numbers are always right (the model never invents a total), Hinglish/Tanglish/Hindi/Tamil/English templates, and it saves one model round. |
| **Hidden `session_id` / `customer_id`** | The model can't mix up sessions; the host injects them into every `tools/call` (visible in the raw MCP log). |
| **Whisper small for Hindi, base for Tamil/English, with a script prompt** | base without a prompt writes Hindi in Urdu script; only small+prompt recovered both products from Hindi audio; base+prompt was enough for Tamil. |
| **Phonetic matching** (ट/त, ड/द, aspiration, vowel length, ழ/ள/ல, Tamil case endings) | Whisper writes "ताता नमक", "अमुल ताजा", "அமுழ் பால்", "பாலுக்கு"; all now match. |
| **TTS: Kokoro for Hindi, Piper for Tamil/English** | Piper is 8–10× faster, but both Piper Hindi voices are CC-BY-NC-SA (non-commercial). Kokoro is Apache-2.0. Tamil rasa and English alba are CC-BY-4.0. |
| **Speak a short line in the right script** | Romanised Hinglish through a Hindi voice is unintelligible (15–18% round-trip). |
| **filesystem server is called by the host, never offered to the model** | Receipts are deterministic; the model can't write arbitrary files. |
| **A policy MCP server in front of every other server** | Before running any tool call (the model's or the host's own), the host asks `policy.check_call` who is calling and whether this call is allowed. Tiers: **shopkeeper** (stock, payments, sales, reorders), **member** and **regular** customers (their own order; cash, UPI, or credit within their own limit), **anonymous** callers (their own order, **UPI only**: no cash on delivery, no credit). No customer tier can change prices, stock or credit limits, or see the shop's sales. The model never sees the policy tools; every verdict shows in the trace. If the policy server is down, the same rules still run inside the host. |
| **Zepto MCP for the "you saved ₹X" line** | Live, read-only: the shop's own location picks the dark store; only location / store / search tools are allowed (19 of 23 Zepto tools, incl. cart, orders, payments, profile, are blocked in code). The host matches same brand + same pack and rejects variants (Special, Organic, multipacks), so a wrong comparison is never shown. Zepto's raw text, which contains instructions aimed at AI models, never reaches our LLM. Off by default; falls back to the price snapshot. |
| **The shop's back office is a Google Sheet, read through a third-party MCP server** | Owners and helpers edit Products / Customers / Orders on any Android phone. `mcp-google-sheets` is started with only `get_sheet_data,list_sheets`; the service account is a Viewer on one sheet. Read at start and on Reset (≈1.4 s per tab), never per turn, so turns stay offline-fast; any failure (or an empty tab) falls back to local files. |

## Components and files

| Layer | File | Notes |
|---|---|---|
| UI | `kirana/app.py` | Customer call, shopkeeper, developer mode, settings, architecture |
| Agent host | `kirana/agent.py` | `Agent.run_turn()` async generator; `CONFIG` is live-editable; `WIRE` holds raw JSON-RPC |
| Reply composer | `kirana/compose.py` | 5 languages; speech line in Devanagari / Tamil script |
| Language | `kirana/lang.py` | number words (hi/ta/kn, romanised + script), fillers, history markers, item splitting |
| Matching | `kirana/match.py` | aliases + rapidfuzz + phonetic key + unmatched-word penalty ("Amul Kool" ≠ Amul Taaza) |
| MCP servers | `kirana/servers/{inventory,orders,customers,supplier}.py` | FastMCP (mcp<2), stdio |
| Speech | `kirana/speech.py` | faster-whisper, Kokoro, Piper; per-language engines |
| Dev views | `kirana/devview.py` | flow SVG, event log, architecture |
| Stack/benchmarks | `kirana/stack.py`, `benchmarks/` | registry and results shown in Settings |
