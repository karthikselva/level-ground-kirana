"""MCP server: policy (the guardrail in front of every other server).

The host asks it before running any tool call the model makes: who is calling (customer or shopkeeper), which actions that
role may take, and whether this particular call is allowed. The model never sees these tools. Rules live here, in one
place, so any MCP client of the shop's servers can reuse and audit them."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("policy")

ROLE_ACTIONS = {
    "customer": {
        "find_customer": "identify the caller (only after they say who they are)",
        "register_customer": "register a new caller (only after they introduce themselves)",
        "get_purchase_history": "the caller's own past orders",
        "add_items": "add items to the caller's own order",
        "remove_item": "remove items from the caller's own order",
        "view_order": "read the caller's own order",
        "place_order": "bill the caller's own order (cash, UPI or their own credit)",
    },
    "shopkeeper": {
        "reorder_suggestions": "what to reorder, by restock priority",
        "draft_reorder": "WhatsApp reorder draft to a supplier",
        "low_stock_report": "items at or below reorder level",
        "update_stock": "add or set stock after a delivery",
        "record_payment": "record a customer's credit payment",
        "daily_summary": "today's sales and credit given",
        "search_products": "look up any product",
        "find_customer": "look up any customer",
    },
}
SHOPKEEPER_ONLY = sorted(set(ROLE_ACTIONS["shopkeeper"]) - set(ROLE_ACTIONS["customer"]))
NOT_A_TOOL = ["change a price", "change a credit limit", "make someone a member"]   # only in the shop's Google Sheet


TIERS = {   # what each kind of caller may do (the order itself is always the caller's own)
    "anonymous": {"tools": ["add_items", "remove_item", "view_order", "place_order", "find_customer", "register_customer"],
                  "pay": ["upi"], "note": "not identified: UPI only (no credit, no cash on delivery); say your name to unlock more"},
    "regular":   {"tools": list(ROLE_ACTIONS["customer"]), "pay": ["upi", "cash", "udhaar"],
                  "note": "identified: cash, UPI, or credit within their own limit (if they have a credit account)"},
    "member":    {"tools": list(ROLE_ACTIONS["customer"]), "pay": ["upi", "cash", "udhaar"],
                  "note": "subscribed: as regular, plus price match with quick commerce and 5% off every bill"},
    "shopkeeper": {"tools": list(ROLE_ACTIONS["shopkeeper"]), "pay": [], "note": "stock, payments, sales, reorders"},
}


@mcp.tool()
def allowed_actions(role: str, tier: str = "") -> dict:
    """The actions (tools) a caller of this role may take, and what only the shopkeeper can do."""
    acts = ROLE_ACTIONS.get(role, {})
    tr = TIERS.get(tier or ("shopkeeper" if role == "shopkeeper" else "anonymous"), {})
    return {"ok": bool(acts), "role": role, "tier": tier, "allowed": {k: v for k, v in acts.items() if k in tr.get("tools", acts)},
            "payment_modes": tr.get("pay", []), "tier_note": tr.get("note", ""),
            "denied": SHOPKEEPER_ONLY if role == "customer" else [], "nobody_by_phone": NOT_A_TOOL,
            "message": f"{role}: {', '.join(acts) or 'no actions'}"}


@mcp.tool()
def check_call(role: str, tool: str, staff_request: bool = False, identified: bool = False, introduced: bool = False,
               tier: str = "", payment_mode: str = "") -> dict:
    """Allow or deny one tool call. role: customer|shopkeeper. staff_request: the customer asked for a shopkeeper-only
    action. identified: the caller is already known (caller ID or earlier lookup). introduced: they said who they are."""
    acts = ROLE_ACTIONS.get(role)
    if acts is None:
        return {"allow": False, "rule": "unknown_role", "message": f"Unknown role '{role}'."}
    if tool not in acts:
        rule = "shopkeeper_only" if role == "customer" and tool in SHOPKEEPER_ONLY else "not_allowed"
        return {"allow": False, "rule": rule, "message": f"'{tool}' is not an action a {role} can take."}
    if role == "customer" and staff_request and tool in ("add_items", "remove_item", "place_order", "register_customer"):
        return {"allow": False, "rule": "staff_request", "message": "The customer asked for a shopkeeper-only action; nothing is changed."}
    if role == "customer" and tool in ("find_customer", "register_customer") and not identified and not introduced:
        return {"allow": False, "rule": "not_introduced", "message": "The caller has not said who they are; nobody is looked up or registered."}
    tier = tier or ("shopkeeper" if role == "shopkeeper" else "regular" if identified else "anonymous")
    tr = TIERS.get(tier, TIERS["anonymous"])
    if tool not in tr["tools"]:
        return {"allow": False, "rule": "tier", "message": f"A {tier} caller can't use '{tool}'. {tr['note']}"}
    if tool == "place_order" and payment_mode and tr["pay"] and payment_mode not in tr["pay"]:
        return {"allow": False, "rule": "anon_upi_only" if tier == "anonymous" else "payment_mode",
                "message": f"A {tier} caller can pay only by {', '.join(tr['pay'])}. {tr['note']}"}
    return {"allow": True, "rule": "ok", "tier": tier, "message": f"{tier} {role} may {acts[tool]}."}


if __name__ == "__main__":
    mcp.run()
