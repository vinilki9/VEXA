from app.demand_forecast_api import confidence_level, estimate_drivers_needed


def test_driver_need_uses_service_time_and_capacity_buffer():
    assert estimate_drivers_needed(4.0, 30.0) == 3
    assert estimate_drivers_needed(0.0, 30.0) == 0
    assert estimate_drivers_needed(4.0, 0.0) == 0


def test_forecast_confidence_reflects_history_depth_and_volume():
    assert confidence_level(8, 20) == "high"
    assert confidence_level(4, 5) == "medium"
    assert confidence_level(2, 20) == "low"
