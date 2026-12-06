import math
import json
import hmac
import hashlib
import re
import datetime
import decimal
import statistics
from urllib.parse import urlencode

# --- Domain Constants ---
TIKTOK_SHOP_COMMISSION_RATE = decimal.Decimal('0.05')  # 5% platform commission
TIKTOK_SHOP_DEFAULT_SHIPPING_SUBSIDY = decimal.Decimal('5.00')
TIKTOK_SHOP_MIN_MARGIN_PERCENT = decimal.Decimal('0.15')  # 15% minimum target margin
TIKTOK_SHOP_VIRAL_CPA_FLOOR = decimal.Decimal('2.50')  # Minimum CPA for viral ads

# --- Helper Functions ---

def safe_decimal(val) -> decimal.Decimal:
    """Safely convert value to Decimal."""
    try:
        return decimal.Decimal(str(val))
    except Exception:
        raise ValueError(f"Invalid decimal value: {val}")

def calculate_creator_commission(order_value: float, creator_percentage: float, currency: str) -> dict:
    """
    Calculate the commission for a creator/affiliate.
    """
    order_value_dec = safe_decimal(order_value)
    creator_pct_dec = safe_decimal(creator_percentage) / 100
    commission = (order_value_dec * creator_pct_dec).quantize(decimal.Decimal('0.01'))
    return {
        "creator_commission": float(commission),
        "creator_percentage": float(creator_percentage),
        "currency": currency,
        "breakdown": {
            "order_value": float(order_value_dec),
            "commission_rate": float(creator_pct_dec),
            "commission": float(commission)
        },
        "status": "calculated"
    }

def optimize_shipping_subsidy(order_value: float, shipping_cost: float, subsidy_amount: float, currency: str) -> dict:
    """
    Optimize shipping subsidy to maximize margin while ensuring minimum margin threshold.
    """
    order_value_dec = safe_decimal(order_value)
    shipping_cost_dec = safe_decimal(shipping_cost)
    subsidy_amount_dec = safe_decimal(subsidy_amount)
    platform_commission = (order_value_dec * TIKTOK_SHOP_COMMISSION_RATE).quantize(decimal.Decimal('0.01'))
    margin_before_subsidy = order_value_dec - platform_commission - shipping_cost_dec
    margin_after_subsidy = margin_before_subsidy + subsidy_amount_dec
    margin_percent = (margin_after_subsidy / order_value_dec * 100).quantize(decimal.Decimal('0.01'))
    meets_min_margin = margin_after_subsidy / order_value_dec >= TIKTOK_SHOP_MIN_MARGIN_PERCENT

    # Suggest optimal subsidy if margin is below threshold
    optimal_subsidy = subsidy_amount_dec
    if not meets_min_margin:
        required_margin = order_value_dec * TIKTOK_SHOP_MIN_MARGIN_PERCENT
        optimal_subsidy = (required_margin - margin_before_subsidy).quantize(decimal.Decimal('0.01'))
        if optimal_subsidy < 0:
            optimal_subsidy = decimal.Decimal('0.00')

    return {
        "margin_after_subsidy": float(margin_after_subsidy),
        "margin_percent": float(margin_percent),
        "meets_min_margin": bool(meets_min_margin),
        "suggested_subsidy": float(optimal_subsidy),
        "currency": currency,
        "breakdown": {
            "order_value": float(order_value_dec),
            "platform_commission": float(platform_commission),
            "shipping_cost": float(shipping_cost_dec),
            "subsidy_amount": float(subsidy_amount_dec),
            "margin_before_subsidy": float(margin_before_subsidy)
        },
        "status": "optimized"
    }

def analyze_live_commerce_conversion(order_value: float, live_conversion_rate: float, currency: str) -> dict:
    """
    Analyze live-commerce conversion uplift and compute CPA floor.
    """
    order_value_dec = safe_decimal(order_value)
    conversion_rate_dec = safe_decimal(live_conversion_rate)
    # Estimate CPA (cost per acquisition) floor for viral ads
    cpa_floor = (order_value_dec * TIKTOK_SHOP_COMMISSION_RATE / conversion_rate_dec).quantize(decimal.Decimal('0.01'))
    meets_viral_cpa = cpa_floor >= TIKTOK_SHOP_VIRAL_CPA_FLOOR

    return {
        "estimated_cpa_floor": float(cpa_floor),
        "meets_viral_cpa_floor": bool(meets_viral_cpa),
        "currency": currency,
        "breakdown": {
            "order_value": float(order_value_dec),
            "commission_rate": float(TIKTOK_SHOP_COMMISSION_RATE),
            "live_conversion_rate": float(conversion_rate_dec)
        },
        "status": "analyzed"
    }

def verify_hmac_signature(payload: dict, secret: str, signature: str) -> bool:
    """
    Verify HMAC-SHA256 signature of payload.
    """
    payload_bytes = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode('utf-8')
    computed = hmac.new(secret.encode('utf-8'), payload_bytes, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, signature)

def classify_tiktok_event(event_type: str) -> str:
    """
    Classify TikTok webhook event type.
    """
    event_type = event_type.lower()
    if re.match(r'^invoice\.payment_failed$', event_type):
        return "payment_failed"
    if re.match(r'^payment_overdue$', event_type):
        return "payment_overdue"
    if re.match(r'^orders?/paid$', event_type):
        return "order_paid"
    if re.match(r'^orders?/created$', event_type):
        return "order_created"
    return "unknown"

def tiktok_api_get(endpoint: str, params: dict, tenant_ctx: dict) -> dict:
    """
    Perform authenticated GET request to TikTok API if access_token is present.
    """
    access_token = tenant_ctx.get("access_token")
    if not access_token:
        return {"error": "No access_token"}
    try:
        import httpx
    except ImportError:
        return {"error": "httpx not installed"}
    base_url = "https://open-api.tiktokglobalshop.com"
    headers = {"Authorization": f"Bearer {access_token}"}
    url = f"{base_url}{endpoint}?{urlencode(params)}"
    resp = httpx.get(url, headers=headers, timeout=5.0)
    return resp.json()

# --- Main Action Handler ---

def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """
    Execute a supported action with validated payload and tenant context.
    """
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a dict")
    action = action.lower()
    currency = payload.get("currency", "USD")
    try:
        if action == "calculate_creator_commission":
            order_value = float(payload["order_value"])
            creator_percentage = float(payload["creator_percentage"])
            return calculate_creator_commission(order_value, creator_percentage, currency)
        elif action == "optimize_shipping_subsidy":
            order_value = float(payload["order_value"])
            shipping_cost = float(payload["shipping_cost"])
            subsidy_amount = float(payload.get("subsidy_amount", TIKTOK_SHOP_DEFAULT_SHIPPING_SUBSIDY))
            return optimize_shipping_subsidy(order_value, shipping_cost, subsidy_amount, currency)
        elif action == "analyze_live_commerce_conversion":
            order_value = float(payload["order_value"])
            live_conversion_rate = float(payload["live_conversion_rate"])
            return analyze_live_commerce_conversion(order_value, live_conversion_rate, currency)
        else:
            # Unknown action: return status, do not raise
            return {
                "status": "unknown_action",
                "action": action,
                "supported_actions": [
                    "calculate_creator_commission",
                    "optimize_shipping_subsidy",
                    "analyze_live_commerce_conversion"
                ]
            }
    except (KeyError, TypeError, decimal.InvalidOperation, ValueError) as e:
        raise ValueError(f"Invalid payload for action '{action}': {e}")

# --- Webhook Handler ---

def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """
    Handle TikTok webhook events, classify, and process accordingly.
    """
    classification = classify_tiktok_event(event_type)
    result = {"handled": True, "event_type": event_type, "classification": classification}
    # Example: process order_paid or order_created events
    if classification in ("order_paid", "order_created"):
        # Extract order info for margin optimization
        order_value = float(payload.get("order_value", 0))
        shipping_cost = float(payload.get("shipping_cost", 0))
        creator_percentage = float(payload.get("creator_percentage", 0))
        subsidy_amount = float(payload.get("subsidy_amount", TIKTOK_SHOP_DEFAULT_SHIPPING_SUBSIDY))
        currency = payload.get("currency", "USD")
        # Run margin optimization
        margin_result = optimize_shipping_subsidy(order_value, shipping_cost, subsidy_amount, currency)
        commission_result = calculate_creator_commission(order_value, creator_percentage, currency)
        result.update({
            "margin_optimization": margin_result,
            "creator_commission": commission_result
        })
    elif classification == "payment_failed":
        result["status"] = "alert"
        result["message"] = "Payment failed. Please review order and retry."
    elif classification == "payment_overdue":
        result["status"] = "alert"
        result["message"] = "Payment overdue. Take action to avoid order cancellation."
    else:
        result["status"] = "ignored"
    return result