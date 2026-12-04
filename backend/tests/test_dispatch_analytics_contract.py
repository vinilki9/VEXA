"""Contract checks for the dispatcher pilot analytics endpoint and overview UI."""
import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_dispatch_analytics_endpoint_is_registered_and_scoped():
    source = (ROOT / "backend/app/dispatch_order_api.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "dispatch_analytics_summary"
    )
    decorators = [ast.unparse(node) for node in function.decorator_list]
    assert any("analytics/summary" in decorator for decorator in decorators)

    body = ast.unparse(function)
    assert "get_dispatcher_profile" in body
    assert "Order.city_id == city.id" in body
    assert "Order.created_at >= since" in body
    assert "Order.branch_id == profile.branch_id" in body
    assert "DriverLocation.recorded_at >= now - GPS_MAX_AGE" in body
    assert "legal_eligibility" in body
    assert "User.is_active.is_(True)" in body
    assert "Order.status.in_(ACTIVE_ORDER_STATUSES)" in body
    assert "DriverOrderOffer.status == 'pending'" in body
    assert "average_assignment_seconds" in body
    assert "cancellation_rate_percent" in body
    assert "available" in body
    assert "dispatch_eligible" in body
    assert "pending_offer" in body


def test_dispatcher_overview_consumes_pilot_analytics():
    source = (ROOT / "dispatcher/src/main.tsx").read_text(encoding="utf-8")
    assert "/api/v1/dispatch/analytics/summary" in source
    assert "Эффективность диспетчеризации" in source
    assert "Среднее назначение" in source
    assert "Свободно сейчас" in source
    assert "Принятие предложений" in source
    assert "analyticsPeriod === 24" in source
