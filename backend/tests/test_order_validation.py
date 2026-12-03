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
from app.main import create_order, preview_order_price
from app.models import Branch, City, Order, Tariff, User
from app.routing import RouteResult, RoutingError
from app.pricing import FareResult
from app.schemas import OrderCreate


class OrderValidationTests:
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
        self.passenger = User(username="passenger-validation", phone="+79990000000", is_active=True)
        self.db.add_all([self.tariff, self.passenger])
        self.db.commit()
        self.payload = OrderCreate(
            city_code="obolensk",
            tariff_id=self.tariff.id,
            customer_name="Тест",
            customer_phone="+79990000000",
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

    def dynamic_quote(self):
        return {
            "total_multiplier": Decimal("1"),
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
