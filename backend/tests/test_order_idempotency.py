"""Order idempotency tests using authenticated passenger and signed server quotes."""
from decimal import Decimal
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.main import create_order, create_price_quote_token
from app.models import Branch, City, Order, Tariff, User
from app.schemas import OrderCreate


class OrderIdempotencyTests:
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
        self.branch = Branch(city_id=self.city.id, name="Оболенск", is_active=True)
        self.db.add(self.branch)
        self.db.flush()
        self.tariff = Tariff(
            city_id=self.city.id, code="economy", name="Эконом",
            vehicle_class="economy", base_price_kopecks=5000,
            price_per_km_kopecks=600, price_per_minute_kopecks=300,
            is_active=True,
        )
        self.passenger = User(username="passenger-idem", phone="+79990000000", is_active=True)
        self.db.add_all([self.tariff, self.passenger])
        self.db.commit()

        self.payload = OrderCreate(
            city_code="obolensk",
            tariff_id=self.tariff.id,
            customer_name="Тестовый пассажир",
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
        self.payload = self.with_server_quote(self.payload)

    def teardown_method(self):
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def with_server_quote(self, payload):
        quote = {
            "city_code": self.city.code,
            "tariff_id": str(self.tariff.id),
            "route_distance_meters": 2500,
            "route_duration_seconds": 600,
            "routing_provider": "test-router",
            "fare_base_price_kopecks": 5000,
            "fare_distance_price_kopecks": 15000,
            "fare_time_price_kopecks": 1000,
            "fare_limit_adjustment_kopecks": 0,
            "dynamic_pricing_settings_id": None,
            "dynamic_pricing_multiplier": "1",
            "dynamic_driver_distance_km": None,
            "fare_dynamic_adjustment_kopecks": 0,
            "dynamic_pricing_breakdown": {},
            "child_seat_surcharge_kopecks": 0,
            "animal_transport_surcharge_kopecks": 0,
            "cargo_vehicle_surcharge_kopecks": 0,
            "cargo_loaders_surcharge_kopecks": 0,
            "price_kopecks": 21000,
            "price_rub": 210,
        }
        token, _ = create_price_quote_token(
            passenger=self.passenger, city=self.city, branch=self.branch,
            payload=payload, quote=quote,
        )
        return payload.model_copy(update={"price_quote_token": token})

    def create(self, key, payload=None):
        return create_order(
            payload=payload or self.payload,
            idempotency_key=key,
            passenger=self.passenger,
            db=self.db,
        )

    def test_repeated_key_returns_existing_order_without_recalculation(self):
        first = self.create("idem-001")
        second = self.create("idem-001")
        assert first["id"] == second["id"]
        assert self.db.scalar(select(Order).where(Order.idempotency_key == "idem-001")) is not None
        assert self.db.scalar(select(Order).where(Order.idempotency_key == "idem-001")).price_kopecks == 21000

    def test_different_keys_create_separate_orders(self):
        first = self.create("idem-002")
        second = self.create("idem-003")
        assert first["id"] != second["id"]
        assert self.db.scalar(select(Order).where(Order.idempotency_key == "idem-002")) is not None
        assert self.db.scalar(select(Order).where(Order.idempotency_key == "idem-003")) is not None

    def test_database_rejects_duplicate_idempotency_key(self):
        self.create("idem-004")
        existing = self.db.scalar(select(Order).where(Order.idempotency_key == "idem-004"))
        duplicate = Order(
            public_number="OB-DUPLICATE",
            city_id=existing.city_id,
            tariff_id=existing.tariff_id,
            branch_id=existing.branch_id,
            passenger_user_id=existing.passenger_user_id,
            customer_name=existing.customer_name,
            customer_phone=existing.customer_phone,
            pickup_address=existing.pickup_address,
            destination_address=existing.destination_address,
            pickup_latitude=existing.pickup_latitude,
            pickup_longitude=existing.pickup_longitude,
            destination_latitude=existing.destination_latitude,
            destination_longitude=existing.destination_longitude,
            status="new",
            payment_method=existing.payment_method,
            price_rub=existing.price_rub,
            price_kopecks=existing.price_kopecks,
            idempotency_key=existing.idempotency_key,
        )
        self.db.add(duplicate)
        try:
            self.db.commit()
            raise AssertionError("Expected duplicate idempotency key to be rejected")
        except IntegrityError:
            self.db.rollback()
