# Level Ground: Subscribe to Your Neighbourhood

**Lakshmi Akka Store**: members pay app prices or less, with no fees and 5% back, ordered by a phone call.
A kirana phone-order agent on MCP, in Hinglish, Tanglish, Hindi, Tamil and English, running on a 7-year-old i3 with a local 1.7B model.

## Demo

![Demo: a Hinglish phone order, start to bill](docs/media/demo.gif)

*Recorded live on the i3 laptop (CPU only), sped up. Sharma ji, a premium member, orders 2 Maggi, milk and "the biscuit I bought last time".
Milk is out of stock, so the agent offers Amul Taaza; he accepts and puts it on credit. The bill shows the 5% member discount,
how much he saved against quick commerce, and that there are no convenience or platform fees.*
[Watch as MP4](docs/media/demo.mp4)

| Customer call | Developer mode: who handled what |
|---|---|
| ![Customer call with live MCP tool calls and the bill](docs/media/customer-call.jpg) | ![Flow diagram of the last turn](docs/media/dev-flow.jpg) |
| **Raw MCP log (every JSON-RPC call)** | **Architecture with RAM and CPU per part** |
| ![Event log of MCP calls](docs/media/mcp-event-log.jpg) | ![Architecture diagram incl. Google Sheets and Zepto MCP](docs/media/architecture.jpg) |

Entry for **Bangalore Hackathon: Beyond Tool Calling with MCP** (Hackmamba × KNOTiC, 10 Dec 2026),
Problem Statement 3: *Kirana Store Agent*.

An AI agent that runs a neighbourhood kirana store: it takes Hinglish orders, remembers regulars,
checks and updates stock, suggests substitutes, bills (including udhaar), and drafts supplier reorders,
all through four MCP servers: **inventory**, **billing**, **customer-memory** and **supplier**.

> Status: **working rehearsal build** (speech → LLM → MCP → speech, 5 languages, 16/16 scenarios). The public
> hackathon repo is started fresh at the venue and may reuse components from here.


Entry for **Bangalore Hackathon: Beyond Tool Calling with MCP** (Hackmamba × KNOTiC, 10 Dec 2026),
Problem Statement 3: *Kirana Store Agent*.

An AI agent that runs a neighbourhood kirana store: it takes Hinglish orders, remembers regulars,
checks and updates stock, suggests substitutes, bills (including udhaar), and drafts supplier reorders,
all through four MCP servers: **inventory**, **billing**, **customer-memory** and **supplier**.

> Status: **working rehearsal build** (speech → LLM → MCP → speech, 5 languages, 16/16 scenarios). The public
> hackathon repo is started fresh at the venue and may reuse components from here.

## Run it (Windows, Git Bash; CPU only)

```bash
winget install Ollama.Ollama && ollama pull qwen3:1.7b      # LLM (open weights)
uv sync                                                     # Python deps (Python 3.12)
npm install                                                 # filesystem MCP server (pinned 2.4.1) + MCP Inspector
uv run python benchmarks/download_models.py                 # Whisper base/small, Kokoro, Piper ta/en/hi voices -> models/
uv run python scripts/reset_demo.py
uv run python -m kirana.app                                 # http://127.0.0.1:7860
```

- **📞 Customer call**: type or push-to-talk in Hinglish / Tanglish / Hindi / Tamil / English; live MCP trace; bill card; spoken reply.
- **🧑‍💼 Shopkeeper**: low stock, reorder → WhatsApp `wa.me` QR, stock updates, udhaar payments, daily summary.
- **🛠 Developer mode** (top-right toggle): per-turn **flow diagram** (which component handled what, with the text on each arrow)
  and the **event log** with the raw MCP JSON-RPC (`tools/call` request and `result`) for every call.
- **⚙️ Settings → Stack**: switch the LLM (any Ollama model or an OpenAI-compatible server), rounds, context, guardrails, Whisper
  size per language, TTS engine/voice per language; live RAM/CPU. **Settings → Benchmarks**: all measured results.
- **🗺 Architecture**: the diagram + how a turn flows. Also [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Tests: `uv run python tests/tests_match.py` · `uv run python tests/tests_mcp.py` · `uv run python tests/tests_agent.py` (16 scenarios, needs Ollama).
Benchmarks: `bash benchmarks/run_llm_bench.sh` · `uv run python benchmarks/bench_voice.py` · `uv run python benchmarks/measure_ram.py`.

- [docs/BUILD-INSTRUCTIONS.md](docs/BUILD-INSTRUCTIONS.md): **the build runbook for 10 Dec** (speech → LLM → MCP → speech)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): **the built system**: diagram, decisions and the benchmark evidence behind them
- [docs/BENCHMARKS.md](docs/BENCHMARKS.md): LLM, STT, TTS and RAM results on the i3 laptop
- [docs/QCOMMERCE.md](docs/QCOMMERCE.md): Zepto / Swiggy Instamart MCP research and product mapping
- [docs/TONIGHT.md](docs/TONIGHT.md): laptop setup and the model test
- [docs/STACK-I3.md](docs/STACK-I3.md): stack, user flows and the 3-minute demo for the i3 / 32 GB laptop
- [docs/PLAN.md](docs/PLAN.md): architecture, MCP tools, timeline, demo flow
- [docs/RULES-AND-MODELS.md](docs/RULES-AND-MODELS.md): what's mandatory, the free and open-source rule, model choice, deferred desktop hosting
- [docs/WHY-MCP.md](docs/WHY-MCP.md): the MCP tools, and why they're MCP and not plain function calls
- [docs/LATER-ON-DEVICE.md](docs/LATER-ON-DEVICE.md): later: the agent on the iPhone with MLX, MCP servers on the laptop
- [docs/hackathon-context.md](docs/hackathon-context.md): rules, judging, deadlines
- [docs/participant-guide.md](docs/participant-guide.md): the organisers' guide (copy)
- [data/](data/): sample products, customers with purchase history and credit limits, suppliers, missed demand, demo script

## MCP tool calls

Five MCP servers of ours (Python, FastMCP, stdio) plus three existing ones (filesystem, Google Sheets, Zepto). The host hides
`session_id`/`customer_id` from the model and injects them into every call, and asks the **policy** server before every tool call.

| Server | Tools | Resources |
|---|---|---|
| `policy` (guardrail, host-only) | `check_call(role, tier, tool, payment_mode, …)` → allow / deny + reason, `allowed_actions(role, tier)` | |
| `inventory` | `search_products`, `suggest_alternatives`, `low_stock_report`, `update_stock` | `kirana://stock/low`, `kirana://catalog` |
| `orders` | `add_items`, `remove_item`, `view_order`, `place_order`, `daily_summary` | |
| `customer-memory` | `find_customer`, `register_customer`, `get_purchase_history`, `record_payment` | `kirana://customers/udhaar` |
| `supplier` | `reorder_suggestions`, `draft_reorder` | |
| `filesystem` (`@modelcontextprotocol/server-filesystem`) | `write_file` (host-only, receipts in `bills/`) | |

**Who can do what** (enforced by the `policy` server, checked again in the host):

| Caller | Can | Cannot |
|---|---|---|
| Shopkeeper | update stock, record credit payments, daily sales, low-stock report, reorder drafts, look up any product or customer | |
| Member (subscribed) | own order; cash, UPI or own credit; price match + 5% off | change prices, stock or credit limits; see shop sales; touch anyone else's account |
| Regular (identified) | own order; cash, UPI or own credit within their limit | same as member, and no member pricing |
| Anonymous (not identified) | own order, **UPI only** | cash on delivery, credit, any of the above |

**Main demo, the exact sequence** ("Bhaiya, main Sharma ji. 2 Maggi, ek doodh, aur woh wala biscuit jo pichli baar liya tha." →
"Haan Amul chalega. Khaate mein likh do."):

1. `customer-memory.find_customer("Sharma ji")` → udhaar ₹340, usuals
2. `orders.add_items([2 Maggi, ek doodh, woh wala biscuit jo pichli baar liya tha])` → Maggi ×2 added; Nandini milk **out of stock** →
   alternative Amul Taaza ₹28; biscuit resolved from **purchase history** → Good Day Cashew
3. `orders.add_items([Amul Taaza])` → cart ₹88
4. `orders.place_order("udhaar")` → ORD-0001, ₹88, udhaar ₹340 → ₹428, stock decremented in one transaction
5. `filesystem.write_file("bills/ORD-0001.txt")` → receipt
6. (shopkeeper) `inventory.low_stock_report` / `supplier.reorder_suggestions` → `supplier.draft_reorder` → `wa.me` link + QR

Tanglish mirror (Lakshmi akka): ₹83, udhaar ₹150 → ₹233. Hindi (Devanagari) and Tamil (script) versions give the same results.

## Tools declared

| What | Used for | Licence |
|---|---|---|
| Python 3.12, `uv` | runtime | PSF / MIT-Apache |
| `mcp` Python SDK (v1, FastMCP) | 5 MCP servers + MCP client host | MIT |
| Ollama + **Qwen3 1.7B** (`qwen3:1.7b`; also benchmarked 4B-instruct, 8B) | the agent's LLM, local CPU | MIT / Apache-2.0 |
| `@modelcontextprotocol/server-filesystem` 2.4.1, MCP Inspector | receipts; testing servers | MIT |
| Gradio | UI | Apache-2.0 |
| rapidfuzz | fuzzy product matching | MIT |
| qrcode, Pillow | WhatsApp reorder QR | BSD / HPND |
| SQLite | data | public domain |
| faster-whisper + Whisper base/small (Systran CTranslate2 conversions) | speech-to-text | MIT |
| kokoro-onnx + **Kokoro-82M** v1.0 (voice `hf_alpha`) | Hindi TTS | MIT / Apache-2.0 |
| piper-tts + voices `ta_IN-rasa_female-medium` (CC-BY-4.0, AI4Bharat Rasa), `en_GB-alba-medium` (CC-BY-4.0) | Tamil, English TTS | MIT / CC-BY-4.0 |
| psutil, numpy, soundfile, PyAV | RAM stats, audio | BSD |
| **Claude Code** (Anthropic) | AI coding assistant | declared per rule 5 |

Optional, off by default: Piper Hindi voices `pratham` / `priyamvada` are **CC-BY-NC-SA-4.0** (faster, but non-commercial).
Zepto / Swiggy Instamart MCP (closed services, read-only search) only if the facilitator OKs it: see docs/QCOMMERCE.md.
