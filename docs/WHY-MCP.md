# Why MCP (and not plain function calls)

The judges score "Theme fit: does your agent meaningfully use real tools through MCP?" (25%). The
event is called *Beyond tool calling*. So the question every judge will have is: **"Couldn't this be
a Python function the agent calls directly?"** This page is our answer.

## The honest test

If the agent, its tools and the data all live in one process, are used by one client, and only ever
call tools, MCP is overhead. A Python function would be simpler. Wrapping `add_to_order()` in an MCP
server *only* to tick the box doesn't make it "meaningful" use.

So the design has to depend on things only a protocol boundary gives us. Five of them do real work here.

## 1. One shop, many front-ends: the tools outlive any one agent

A kirana's stock, cart, udhaar khata and supplier book are **the shop's systems**, not the chatbot's.
The counter assistant, the shopkeeper's "kya khatam ho raha hai?" view, a future WhatsApp bot, a
voice line like dukaan-vani's, and any MCP client the shopkeeper already uses should all hit the
*same* rules. Today that means re-writing an API client per front-end. With MCP each front-end connects,
**discovers** the tools (`tools/list`) and uses them. No glue code.

**Shown in the demo:** the same four servers driven by our Gradio agent *and*, unmodified, by the
open-source MCP Inspector (or any MCP client). Nothing about the servers is specific to our agent.

## 2. The model is swappable; the shop logic isn't tied to it

The rules require free, open models, and which one runs well depends on the laptop (Qwen3 8B locally,
an open model on Groq's free tier as fallback). The servers have **no LLM code and no prompt
coupling**: tool names, JSON schemas and descriptions travel over the protocol. Switching models
changes one env var in the host, and the servers don't change.

## 3. Separate systems with separate owners and blast radius

Each server owns one concern and runs as its own process:

| Server | Owns | Writes? |
|---|---|---|
| inventory | stock levels, catalogue, aliases | stock only |
| orders (billing) | carts, orders, bills | orders, and stock + udhaar at checkout |
| customer-memory | regulars, history, udhaar khata | customers, payments |
| supplier | distributors, reorder drafts | reorder log |

In a real shop these *are* different things: the distributor's order book, the khata notebook, the
stock register. Process boundaries mean the host decides **per role** which servers and tools a
session gets: the customer chat never even sees `record_payment` or `update_stock`. Least privilege is
enforced at the connection, not by asking the model nicely.

## 4. We plug in MCP servers we didn't write

Our agent is a generic MCP host, so reaching an outside system is a config entry, not integration
code. Our own servers hold the shop's logic. Existing MCP servers reach outward:

| External system | Existing MCP server | What the agent does with it | Tools exposed to the model | Tier |
|---|---|---|---|---|
| **Local files** | `@modelcontextprotocol/server-filesystem` (open source) | Saves each bill as a receipt in `bills/` | `write_file` only | must |
| **Zepto** | Zepto's own MCP server (`https://mcp.zepto.co.in/mcp`) | "Zepto pe Maggi kitne ka hai?": checks whether the kirana's price is competitive | product search only | should* |
| **Swiggy Instamart** | Swiggy's own MCP server (`https://mcp.swiggy.com/im`) | Same, side by side; "can a 10-minute app cover the gap until Thursday's supplier delivery?" | product search only | should* |
| **WhatsApp** | open-source WhatsApp MCP (`lharries/whatsapp-mcp` / `verygoodplugins/whatsapp-mcp`) | Sends the approved reorder to the distributor | `send_message` only | stretch* |

\* Free but **closed** services: grey area under the "free and open-source" rule. Used only if the
facilitator OKs it at kickoff.

**The "kirana vs quick commerce" moment** is the strongest proof of the MCP pitch: our four servers
and **India's biggest quick-commerce apps' own production MCP servers**, driven side by side by one agent
running an open model, with zero Zepto- or Swiggy-specific integration code beyond login.

Rules that keep this safe on stage:

- **Expose only the tools we use** from each external server. The host filters each server's tool list.
  A small model choosing among dozens of generic tools picks wrong.
- **Quick-commerce is read-only.** Cart, checkout and order tools are never exposed: they spend real
  money, and Zepto's MCP has no cancel tool (lesson from anti-buy).
- **Nothing leaves the shop without approval.** Supplier messages are drafted, the shopkeeper
  approves, and only then are they sent.

**Supplier message without any external service (the default):** the supplier server returns a
`https://wa.me/<phone>?text=...` click-to-chat link, shown as a **QR code**. The shopkeeper scans it and
WhatsApp opens with the order typed in, one tap to send. No third-party API, no ban risk. (Telegram was
considered and dropped: suppliers here aren't on it, and its availability in India has been uncertain.
Google Sheets was dropped to save setup time.)

## 5. "Beyond tool calling": MCP primitives a plain function call can't express

This is the strongest argument and the one most teams will skip. A function call is
*model → function → return value*. MCP also lets the **server** talk back through the client, and it
exposes data and prompts, not just actions.

| MCP primitive | Where we use it | Why a hard-coded call can't do this cleanly |
|---|---|---|
| **Elicitation** (server asks the *human* for input mid-tool) | `place_order` asks the customer to confirm the final bill. Udhaar over the limit asks the shopkeeper to approve. `draft_reorder_message` asks before marking an order as sent | The confirmation is part of the **tool's contract**, so it can't be skipped by a model that forgets to ask. Every client gets it for free |
| **Sampling** (server asks the *client's* LLM to generate) | `draft_reorder_message` has the client's model write the Hinglish/Kannada supplier message. Optional fallback in `search_products` to interpret a phrase the alias table misses | The supplier server needs **no model, no API key and no prompt of its own**. It borrows whichever open model the host runs |
| **Resources** (readable data, not actions) | `kirana://stock/low`, `kirana://customer/{id}/khata`, `kirana://orders/today`. The UI side panels read these directly | Read-only state the UI and agent can **read without spending a tool call** or an LLM turn |
| **Resource notifications** | After `place_order`, the server notifies that `kirana://stock/low` changed, and the panel refreshes | Push updates without polling or a separate websocket API |
| **Prompts** (server-provided templates) | `take_order`, `shopkeeper_daily_close`, `reorder_round`, offered by the servers themselves | The *shop* ships its own workflows. Any client shows them as slash-commands, no agent code needed |

**Reality check:** elicitation and sampling need support in the *client*. Our host is our own Python
MCP client, so we register `elicitation_callback` and `sampling_callback` on the `ClientSession`
(Python SDK). Read those SDK docs tonight; **don't write code**, per the rules. If either breaks during
the build, the fallback is the chat-level confirmation already in the plan, so nothing else is at risk.

## The tool list (README will carry the final version)

**C** = customer session, **S** = shopkeeper session.

### inventory
| Tool | Role | MCP extras |
|---|---|---|
| `search_products(query)` | C, S | sampling fallback for unmatched phrases (stretch) |
| `check_stock(query, qty)` | C, S | |
| `suggest_alternatives(sku)` | C, S | |
| `low_stock_report()` | S | also resource `kirana://stock/low` |
| `update_stock(sku_or_name, qty, mode)` | S | |
| `top_missed_items(days)` | S | |

### orders (billing)
| Tool | Role | MCP extras |
|---|---|---|
| `add_to_order(query, qty)` | C | |
| `remove_from_order(query)` | C | |
| `view_order()` | C | |
| `place_order(payment_mode)` | C | **elicitation**: confirm bill; over-limit udhaar needs approval. Sends a resource update |
| `cancel_order(order_id)` | S | elicitation: confirm |
| `daily_summary()` | S | also resource `kirana://orders/today` |

### customer-memory
| Tool | Role | MCP extras |
|---|---|---|
| `find_customer(name_or_phone)` | C, S | |
| `register_customer(name, phone)` | C, S | |
| `get_purchase_history(category?)` | C, S | |
| `get_usuals()` | C | |
| `get_udhaar(customer?)` | C, S | also resource `kirana://customer/{id}/khata` |
| `record_payment(customer, amount)` | S | elicitation: confirm amount |

### supplier
| Tool | Role | MCP extras |
|---|---|---|
| `reorder_suggestions()` | S | |
| `draft_reorder_message(supplier_id, items)` | S | returns the `wa.me` link + QR; stretch: **sampling** writes the message, **elicitation** approves, WhatsApp MCP sends |
| `log_reorder(supplier_id, items)` | S | |

Prompts: `take_order`, `shopkeeper_daily_close`, `reorder_round`.

### External MCP servers (not ours)
| Server | Tool used | When |
|---|---|---|
| filesystem | `write_file` | after every `place_order` (receipt) |
| Zepto MCP | product search | shopkeeper price check (if OK'd) |
| Swiggy Instamart MCP | product search | shopkeeper price check (if OK'd) |
| WhatsApp MCP | `send_message` | stretch: after the shopkeeper approves a reorder |

## The one-line pitch for the judges

> The kirana's stock, khata, orders and supplier book are four MCP servers we built. Zepto and Swiggy
> Instamart are MCP servers we didn't build, plugged in next to them with no integration code, so the
> kirana can check its prices against quick commerce. It all runs on an open model, and money and stock
> never move without a confirmation the model can't skip.
