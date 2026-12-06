import pytest
from handler import execute_action, handle_webhook

SAMPLE_PAYLOAD = {
    "order_value": 150.0,
    "shipping_cost": 10.0,
    "creator_percentage": 20,
    "live_conversion_rate": 1.2,
    "subsidy_amount": 5.0,
    "currency": "USD"
}
TENANT_CTX = {"access_token": "dummy_token"}


def test_calculate_creator_commission_sample_payload():
    result = execute_action("calculate_creator_commission", SAMPLE_PAYLOAD, TENANT_CTX)
    # Commission: 150.0 * 20% = 30.0
    assert isinstance(result, dict)
    assert result["creator_commission"] == 30.0
    assert result["creator_percentage"] == 20.0
    assert result["currency"] == "USD"
    assert result["status"] == "calculated"
    breakdown = result["breakdown"]
    assert breakdown["order_value"] == 150.0
    assert breakdown["commission_rate"] == 0.2
    assert breakdown["commission"] == 30.0


def test_optimize_shipping_and_analyze_conversion_edge_cases():
    # Edge case: high shipping, low order value, high creator percentage
    payload = {
        "order_value": 20.0,
        "shipping_cost": 18.0,
        "creator_percentage": 50,
        "subsidy_amount": 0.0,
        "currency": "EUR",
        "live_conversion_rate": 0.5
    }
    # Test optimize_shipping_subsidy
    result = execute_action("optimize_shipping_subsidy", payload, TENANT_CTX)
    # Margin before subsidy: 20 - 1 - 18 = 1.0, after subsidy: 1.0 + 0 = 1.0
    # Margin percent: 1.0 / 20.0 * 100 = 5.0%
    assert result["currency"] == "EUR"
    assert result["margin_after_subsidy"] == 1.0
    assert result["margin_percent"] == 5.0
    assert not result["meets_min_margin"]
    # Suggested subsidy should be enough to reach 15% margin: 20*0.15=3.0, need 2.0 more
    assert result["suggested_subsidy"] == 2.0
    assert result["status"] == "optimized"
    # Test analyze_live_commerce_conversion
    result2 = execute_action("analyze_live_commerce_conversion", payload, TENANT_CTX)
    # CPA floor: (20*0.05)/0.5 = 1.0/0.5 = 2.0
    assert result2["estimated_cpa_floor"] == 2.0
    assert not result2["meets_viral_cpa_floor"]
    assert result2["currency"] == "EUR"
    assert result2["status"] == "analyzed"
    breakdown = result2["breakdown"]
    assert breakdown["order_value"] == 20.0
    assert breakdown["commission_rate"] == 0.05
    assert breakdown["live_conversion_rate"] == 0.5


def test_handle_webhook_order_paid_event():
    payload = {
        "order_value": 100.0,
        "shipping_cost": 8.0,
        "creator_percentage": 15,
        "subsidy_amount": 3.0,
        "currency": "GBP"
    }
    event_type = "order/paid"
    tenant_ctx = {}
    result = handle_webhook(event_type, payload, tenant_ctx)
    assert result["handled"] is True
    assert result["event_type"] == event_type
    assert result["classification"] == "order_paid"
    # Margin optimization and commission should be present
    margin = result["margin_optimization"]
    commission = result["creator_commission"]
    assert isinstance(margin, dict)
    assert isinstance(commission, dict)
    # Check margin calculation
    # Platform commission: 100*0.05=5.0, margin before: 100-5-8=87.0, after: 87+3=90.0
    assert margin["margin_after_subsidy"] == 90.0
    assert margin["currency"] == "GBP"
    # Commission: 100*15%=15.0
    assert commission["creator_commission"] == 15.0
    assert commission["currency"] == "GBP"
    assert commission["status"] == "calculated"


def test_invalid_and_boundary_values_resilience():
    # Zero order value
    payload = {
        "order_value": 0.0,
        "shipping_cost": 0.0,
        "creator_percentage": 0,
        "subsidy_amount": 0.0,
        "currency": "USD"
    }
    result = execute_action("calculate_creator_commission", payload, TENANT_CTX)
    assert result["creator_commission"] == 0.0
    assert result["breakdown"]["commission"] == 0.0
    # Negative values
    payload_neg = {
        "order_value": -100.0,
        "shipping_cost": -5.0,
        "creator_percentage": -10,
        "subsidy_amount": -2.0,
        "currency": "USD"
    }
    result_neg = execute_action("calculate_creator_commission", payload_neg, TENANT_CTX)
    # -100 * -10% = 10.0 (negative * negative = positive)
    assert result_neg["creator_commission"] == 10.0
    # Invalid payload: missing required field
    with pytest.raises(ValueError):
        execute_action("calculate_creator_commission", {}, TENANT_CTX)
    # Invalid action: should not raise, but return unknown_action
    result_unknown = execute_action("unknown_action", payload, TENANT_CTX)
    assert result_unknown["status"] == "unknown_action"
    assert "supported_actions" in result_unknown
    # Invalid payload type
    with pytest.raises(ValueError):
        execute_action("calculate_creator_commission", "not_a_dict", TENANT_CTX)
    # Webhook: unknown event type
    result_webhook = handle_webhook("random.event", {}, {})
    assert result_webhook["handled"] is True
    assert result_webhook["classification"] == "unknown"
    assert result_webhook["status"] == "ignored"
    # Webhook: payment_failed event
    result_failed = handle_webhook("invoice.payment_failed", {}, {})
    assert result_failed["classification"] == "payment_failed"
    assert result_failed["status"] == "alert"
    assert "Payment failed" in result_failed["message"]
    # Webhook: payment_overdue event
    result_overdue = handle_webhook("payment_overdue", {}, {})
    assert result_overdue["classification"] == "payment_overdue"
    assert result_overdue["status"] == "alert"
    assert "Payment overdue" in result_overdue["message"]