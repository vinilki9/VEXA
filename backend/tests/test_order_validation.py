"""Order validation tests for the authenticated preview-then-create workflow."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.main import create_order, get_price_preview_approval_status, preview_order_price
from app.dispatcher_automation_api import (
    AutomationModeUpdate, PriceApprovalDecision,
    decide_dynamic_pricing_approval, update_automation_mode,
)
from app.models import (
    Branch, City, DispatcherAutomationSettings, DispatcherProfile,
    DynamicPricingApproval, Order, Tariff, User,
)
from app.routing import RouteResult, RoutingError
from app.pricing import FareResult
from app.schemas import OrderCreate


class TestOrderValidation:
    def setup_method(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                               poolclass=StaticPool)
        Base.metadata.create_all(engine)
        self.engine = engine
        self.Session = sessionmaker(bind=engine)
        self.db = self.Session()
        self.city = City(code="obolensk", name="Оболенск", is_active=True)
        self.db.add(self.city)
        self.db.flush()
        self.branch = Branch(city_id=self.city.id, name="Основной", is_active=True)
        self.db.add(self.branch)
        self.db.flush()
        self.tariff = Tariff(
            city_id=self.city.id, code="economy", name="Эконом",
            vehicle_class="economy", base_price_kopecks=5000,
            price_per_km_kopecks=600, price_per_minute_kopecks=300,
            is_active=True,
        )
        self.passenger = User(username="passenger-validation", phone="79990000000", is_active=True)
        self.db.add_all([self.tariff, self.passenger])
        self.db.commit()
        self.payload = OrderCreate(
            city_code="obolensk",
            tariff_id=self.tariff.id,
            customer_name="Тест",
            customer_phone="79990000000",
            pickup_address="Улица 1",
            destination_address="Улица 2",
            pickup_latitude=54.9,
            pickup_longitude=37.4,
            destination_latitude=54.91,
            destination_longitude=37.41,
            payment_method="cash",
            price_rub=1,
        )

    def teardown_method(self):
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def assert_order_rejected(self, payload, expected_status):
        with pytest.raises(HTTPException) as error:
            create_order(payload=payload, idempotency_key="validation-key",
                         passenger=self.passenger, db=self.db)
        assert error.value.status_code == expected_status

    def route_quote(self):
        route = RouteResult(distance_meters=Decimal("2500"), duration_seconds=Decimal("600"))
        fare = FareResult(
            base_price_kopecks=5000,
            distance_price_kopecks=15000,
            time_price_kopecks=1000,
            fare_limit_adjustment_kopecks=0,
            total_price_kopecks=21000,
            included_km=Decimal("0"),
            included_minutes=Decimal("0"),
            charged_distance_km=Decimal("2.5"),
            charged_duration_minutes=Decimal("10"),
        )
        return SimpleNamespace(route=route, fare=fare, provider_name="test-router")

    def dynamic_quote(self, multiplier="1"):
        return {
            "total_multiplier": Decimal(str(multiplier)),
            "settings_id": None,
            "driver_distance_km": None,
            "breakdown": {},
        }

    def test_client_price_is_ignored(self):
        with patch("app.main.calculate_order_route_price", return_value=self.route_quote()) as route:
            with patch("app.main.calculate_order_dynamic_pricing", return_value=self.dynamic_quote()):
                result = preview_order_price(self.payload, passenger=self.passenger, db=self.db)
        assert result["price_kopecks"] == 21000
        assert result["price_rub"] == 210
        route.assert_called_once()

    def test_manual_mode_holds_dynamic_price_until_dispatcher_approval(self):
        self.db.add(DispatcherAutomationSettings(
            city_id=self.city.id,
            branch_id=self.branch.id,
            enabled=False,
        ))
        self.db.commit()
        with patch("app.main.calculate_order_route_price", return_value=self.route_quote()):
            with patch("app.main.calculate_order_dynamic_pricing", return_value=self.dynamic_quote("1.25")):
                result = preview_order_price(self.payload, passenger=self.passenger, db=self.db)

        assert result["status"] == "pending_approval"
        assert result["approval_id"]
        assert "price_quote_token" not in result
        approval = self.db.get(DynamicPricingApproval, result["approval_id"])
        assert approval.status == "pending"
        assert Decimal(str(approval.quote["dynamic_pricing_multiplier"])) == Decimal("1.25")
        assert "customer_phone" not in approval.request_fingerprint
        assert "customer_name" not in approval.request_fingerprint

    def test_automation_mode_records_system_approval_in_signed_quote(self):
        with patch("app.main.calculate_order_route_price", return_value=self.route_quote()):
            with patch("app.main.calculate_order_dynamic_pricing", return_value=self.dynamic_quote("1.25")):
                result = preview_order_price(self.payload, passenger=self.passenger, db=self.db)

        assert result["dynamic_pricing_approval"]["decision_source"] == "automation"
        assert result["price_quote_token"]
        approval = self.db.scalar(select(DynamicPricingApproval))
        assert approval.status == "approved"
        assert approval.decision_source == "automation"
        assert approval.price_quote_token == result["price_quote_token"]
        assert approval.quote["dynamic_pricing_breakdown"]["approval"]["decision_source"] == "automation"

    def test_dispatcher_approval_returns_signed_quote_to_passenger(self):
        self.db.add(DispatcherAutomationSettings(
            city_id=self.city.id,
            branch_id=self.branch.id,
            enabled=False,
        ))
        self.db.commit()
        with patch("app.main.calculate_order_route_price", return_value=self.route_quote()):
            with patch("app.main.calculate_order_dynamic_pricing", return_value=self.dynamic_quote("1.25")):
                pending = preview_order_price(self.payload, passenger=self.passenger, db=self.db)

        dispatcher_user = User(username="chief-approval", is_active=True)
        self.db.add(dispatcher_user)
        self.db.flush()
        self.db.add(DispatcherProfile(
            user_id=dispatcher_user.id,
            branch_id=None,
            role="chief_dispatcher",
            is_active=True,
        ))
        self.db.commit()

        decision = decide_dynamic_pricing_approval(
            approval_id=pending["approval_id"],
            payload=PriceApprovalDecision(decision="approve"),
            dispatcher=dispatcher_user,
            db=self.db,
        )
        assert decision["status"] == "approved"

        response = get_price_preview_approval_status(
            approval_id=pending["approval_id"],
            passenger=self.passenger,
            db=self.db,
        )
        assert response["status"] == "approved"
        assert response["quote"]["price_quote_token"]
        assert response["quote"]["dynamic_pricing_approval"]["decision_source"] == "dispatcher"
        assert response["quote"]["dynamic_pricing_breakdown"]["approval"]["decision_source"] == "dispatcher"

    def test_enabling_automation_resolves_pending_quotes_automatically(self):
        self.db.add(DispatcherAutomationSettings(
            city_id=self.city.id,
            branch_id=self.branch.id,
            enabled=False,
        ))
        self.db.commit()
        with patch("app.main.calculate_order_route_price", return_value=self.route_quote()):
            with patch("app.main.calculate_order_dynamic_pricing", return_value=self.dynamic_quote("1.25")):
                pending = preview_order_price(self.payload, passenger=self.passenger, db=self.db)

        dispatcher_user = User(username="chief-automation", is_active=True)
        self.db.add(dispatcher_user)
        self.db.flush()
        self.db.add(DispatcherProfile(
            user_id=dispatcher_user.id,
            branch_id=None,
            role="chief_dispatcher",
            is_active=True,
        ))
        self.db.commit()

        update_automation_mode(
            payload=AutomationModeUpdate(enabled=True),
            city_id=self.city.id,
            branch_id=self.branch.id,
            dispatcher=dispatcher_user,
            db=self.db,
        )
        approval = self.db.get(DynamicPricingApproval, pending["approval_id"])
        assert approval.status == "approved"
        assert approval.decision_source == "automation"
        assert approval.decided_by_user_id is None
        assert approval.quote["dynamic_pricing_breakdown"]["approval"]["decision_source"] == "automation"

        response = get_price_preview_approval_status(
            approval_id=pending["approval_id"],
            passenger=self.passenger,
            db=self.db,
        )
        assert response["status"] == "approved"
        assert response["quote"]["price_quote_token"]

    def test_inactive_city_is_rejected(self):
        self.city.is_active = False
        self.db.commit()
        self.assert_order_rejected(self.payload, 400)

    def test_inactive_tariff_is_rejected(self):
        self.tariff.is_active = False
        self.db.commit()
        self.assert_order_rejected(self.payload, 400)

    def test_missing_active_branch_is_rejected(self):
        self.branch.is_active = False
        self.db.commit()
        self.assert_order_rejected(self.payload, 503)

    def test_missing_destination_coordinates_are_rejected(self):
        payload = self.payload.model_copy(update={"destination_latitude": None, "destination_longitude": None})
        with pytest.raises(HTTPException) as error:
            preview_order_price(payload, passenger=self.passenger, db=self.db)
        assert error.value.status_code == 400

    def test_missing_tariff_is_rejected(self):
        payload = self.payload.model_copy(update={"tariff_id": None})
        self.assert_order_rejected(payload, 400)

    def test_multiple_active_branches_are_rejected(self):
        self.db.add(Branch(city_id=self.city.id, name="Второй", is_active=True))
        self.db.commit()
        self.assert_order_rejected(self.payload, 409)

    def test_routing_failure_does_not_create_order(self):
        with patch("app.main.calculate_order_route_price", side_effect=RoutingError("offline")):
            with pytest.raises(HTTPException) as error:
                preview_order_price(self.payload, passenger=self.passenger, db=self.db)
        assert error.value.status_code == 503
        assert self.db.scalar(select(Order)) is None

    def test_valid_coordinates_are_passed_to_router(self):
        with patch("app.main.calculate_order_route_price", return_value=self.route_quote()) as route:
            with patch("app.main.calculate_order_dynamic_pricing", return_value=self.dynamic_quote()):
                preview_order_price(self.payload, passenger=self.passenger, db=self.db)
        kwargs = route.call_args.kwargs
        assert kwargs["pickup_latitude"] == 54.9
        assert kwargs["pickup_longitude"] == 37.4
        assert kwargs["destination_latitude"] == 54.91
        assert kwargs["destination_longitude"] == 37.41
