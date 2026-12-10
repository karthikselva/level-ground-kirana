# Zepto and Swiggy Instamart: MCP research and product mapping

Goal: when an item is out of stock or the customer asks "Zepto pe kitne ka hai?", show the closest quick-commerce product
(read-only search, never cart/checkout).

## What the servers are (checked 10 Dec 2026)

| | Swiggy Instamart MCP | Zepto MCP |
|---|---|---|
| Endpoint | `https://mcp.swiggy.com/im` (Streamable HTTP) | `https://mcp.zepto.co.in/mcp` |
| Auth | OAuth 2.1 + PKCE, phone + OTP in the browser. Access token 5 days, refresh 30 days. Redirects: HTTPS or `http://localhost` | OAuth, Indian mobile + OTP. Redirects include `http://localhost`, `http://127.0.0.1/callback` |
| Without login | **401** `invalid_token: Authentication required` (probed) | **401** `Authorization header is required` (probed; scope `tools:read`) |
| Search tool | `search_products(query, addressId? \| latitude+longitude (guest), offset?, filters?)` | `search_products` (name per third-party write-ups; schema not published) |
| Search result | `data.products[]`: `displayName, brand, inStock, isAvail, productId, parentProductId, variations[]` with `spinId, skuId, quantityDescription, price{mrp, offerPrice, unitLevelPrice}, isInStockAndAvailable, imageUrl` (read `structuredContent`) | not published: discover with `tools/list` after login |
| Location | `get_addresses` (saved) or guest lat/lng | needs a selected store/address ("Store not selected" otherwise) |
| Danger | `update_cart`, `checkout`, `confirm_order` exist | real orders, **no cancel**, "not a sandbox" |
| Terms | not stated in the docs read; Swiggy T&C linked | not stated in README |

**Rule status:** both are closed services. Use only as a read-only add-on if the facilitator says closed services through MCP are OK.

## How our products map (Zepto public catalogue, Bengaluru default location, 10 Dec 2026)

Findings from the raw Zepto results (price, MRP, name, pack):

| Our SKU | Our pack · ₹ | Best Zepto match | Zepto pack · ₹ (MRP) | Mapping issue |
|---|---|---|---|---|
| MAG-70 Maggi Masala | 70 g · 15 | MAGGI 2-Minute Instant Noodles \| Masala | 70 g · 15 | exact; name has marketing suffix |
| MAG-280 Maggi 4-pack | 280 g · 60 | same product family | 280 g · 60 | variant of the same family |
| YIP-70 Yippee | 70 g · 15 | Yippee Magic Masala | 135 g · 29 (30) / 270 g · 53 | **no 70 g pack**: nearest variant |
| CHI-150 Ching's Hakka | 150 g · 35 | Ching's Secret Hakka Noodles | 140 g · 35 | pack differs 150 vs 140 g |
| NAN-TM500 Nandini Toned | 500 ml · 26 | Nandini Toned Fresh Milk \| Pouch | 500 ml · 27 | the search ranks UHT "Goodlife" first: must filter "Fresh/Pouch" |
| NAN-SM500 Nandini Shubham | 500 ml · 30 | Nandini Standardized Fresh Milk | 500 ml · 32 | brand sub-name "Shubham" not in Zepto name |
| AMU-TZ500 Amul Taaza | 500 ml · 28 | Amul Taaza Toned Fresh Milk \| Pouch | 500 ml · 28 (30) | exact |
| NAN-CRD200 Nandini Curd | 200 g · 22 | Nandini Curd Pouch | 200 g · 15 | price differs a lot (our seed price is high) |
| AMU-BUT100 Amul Butter | 100 g · 58 | Amul Salted Butter | 200 g · 135 / 500 g · 325 | **"amul butter" search ranks a fat spread first**; 100 g salted not listed (only unsalted cooking 100 g · 70) |
| AMU-PAN200 Amul Paneer | 200 g · 95 | Amul Fresh Malai Paneer | 200 g · 105 (110) | exact pack |
| BRI-GDC100 Good Day Cashew | 100 g · 30 | Britannia Good Day Cashew Cookies | 82.7 g · 19 (20) / 200 g · 44 | **shrinkflation packs**: compare ₹/100 g |
| BRI-GDB100 Good Day Butter | 100 g · 25 | Good Day Butter Cookies | 150 g · 24 (25) | pack differs |
| PAR-G80 Parle-G | 80 g · 10 | Parle-G Original Gluco | 250 g · 30 | small packs not sold online |
| BRI-BOU100 Bourbon | 100 g · 30 | Britannia The Original Bourbon | 120 g · 15 (35) / 150 g · 35 | big discounts on MRP |
| SUN-DF75 Dark Fantasy | 75 g · 40 | Original Choco Fills | 69 g · 39 (40) | product renamed ("Original Choco Fills By Sunfeast Dark Fantasy") |
| PAR-MON120 Monaco | 120 g · 30 | Parle Monaco Classic Salty | 185.6 g · 32 (35) | pack differs |
| TAT-SALT1 Tata Salt | 1 kg · 28 | Tata Salt (Vacuum Evaporated) | 1 kg · 31 (34) | many Tata Salt variants (Lite, Crystal, Iron) at very different prices |

### Mapping rules this implies (implemented in the plan for `qcommerce.match`)

1. **Search with brand + core name**, not our full name (e.g. `amul taaza milk`, `good day cashew`).
2. **Filter by brand** (first word of `displayName`/`brand`) and by **form words** ("fresh", "pouch" for milk; reject "UHT", "spread", "combo", "x 6").
3. **Normalise pack** (`1 pack (82.7 g)`, `500 ml X 6`, `840 g or 900 g`) to grams/ml + multiplier; pick the variant with the
   smallest relative pack difference; break ties by price.
4. Compare **price per 100 g / 100 ml**, not pack price (Good Day 82.7 g ₹19 vs our 100 g ₹30 → ₹23 vs ₹30 per 100 g).
5. Show **MRP vs offer price**; Zepto/Instamart discount heavily on MRP.
6. Treat sub-brands as aliases (Nandini *Shubham* = *Standardized*; Dark Fantasy *Choco Fills* = *Original Choco Fills*).
7. Swiggy returns `variations[]` per product family (`parentProductId`): choose the variation, then use `spinId`/`skuId` (never cart).

## Turning it on (after the facilitator OKs it)

1. Log in once: `npx @modelcontextprotocol/inspector` → Streamable HTTP → URL above → complete the OTP in the browser.
2. In code: `mcp.client.auth.OAuthClientProvider` with redirect `http://localhost:<port>/callback`, token storage in a local file.
3. Offer only `search_products` (and `get_addresses` for Swiggy) to the host; **never** list cart/checkout tools to the model.
