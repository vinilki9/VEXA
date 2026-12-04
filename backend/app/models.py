
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    text,
    Boolean,
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    JSON,
    LargeBinary,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import Uuid

from app.database import Base


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# ============================================================
# CITIES
# ============================================================

class City(Base):
    __tablename__ = "cities"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    code: Mapped[str] = mapped_column(
        String(80),
        unique=True,
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Europe/Moscow",
        server_default="Europe/Moscow",
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
# USERS
# Единая учётная запись для разных ролей
# ============================================================

class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    username: Mapped[str | None] = mapped_column(
        String(80),
        unique=True,
        nullable=True,
    )

    phone: Mapped[str | None] = mapped_column(
        String(40),
        unique=True,
        nullable=True,
    )

    password_hash: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
# BRANCHES
# ============================================================

class Branch(Base):
    __tablename__ = "branches"

    __table_args__ = (
        UniqueConstraint(
            "city_id",
            "name",
            name="uq_branches_city_name",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
# TARIFFS
# ============================================================

class Tariff(Base):
    __tablename__ = "tariffs"

    __table_args__ = (
        UniqueConstraint(
            "city_id",
            "code",
            name="uq_tariffs_city_code",
        ),
        CheckConstraint(
            "base_price_kopecks >= 0",
            name="tariffs_base_price_nonnegative",
        ),
        CheckConstraint(
            "price_per_km_kopecks >= 0",
            name="tariffs_price_per_km_nonnegative",
        ),
        CheckConstraint(
            "price_per_minute_kopecks >= 0",
            name="tariffs_price_per_minute_nonnegative",
        ),
        CheckConstraint("included_km >= 0", name="tariffs_included_km_nonnegative"),
        CheckConstraint("included_minutes >= 0", name="tariffs_included_minutes_nonnegative"),
        CheckConstraint("free_wait_minutes >= 0", name="tariffs_free_wait_nonnegative"),
        CheckConstraint("waiting_price_per_minute_kopecks >= 0", name="tariffs_wait_price_nonnegative"),
        CheckConstraint("stop_price_kopecks >= 0", name="tariffs_stop_price_nonnegative"),
        CheckConstraint(
            "minimum_fare_kopecks IS NULL OR minimum_fare_kopecks >= 0",
            name="tariffs_minimum_fare_nonnegative",
        ),
        CheckConstraint(
            "maximum_fare_kopecks IS NULL OR maximum_fare_kopecks >= 0",
            name="tariffs_maximum_fare_nonnegative",
        ),
        CheckConstraint(
            """
            minimum_fare_kopecks IS NULL
            OR maximum_fare_kopecks IS NULL
            OR maximum_fare_kopecks >= minimum_fare_kopecks
            """,
            name="tariffs_maximum_fare_gte_minimum",
        ),
        CheckConstraint(
            "child_seat_surcharge_kopecks >= 0",
            name="tariffs_child_seat_surcharge_nonnegative",
        ),
        CheckConstraint(
            "animal_transport_surcharge_kopecks >= 0",
            name="tariffs_animal_surcharge_nonnegative",
        ),
        CheckConstraint(
            "cargo_loader_price_per_person_kopecks >= 0",
            name="tariffs_cargo_loader_price_nonnegative",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id"),
        nullable=False,
        index=True,
    )

    code: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
    )

    name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    vehicle_class: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
    )

    base_price_kopecks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    price_per_km_kopecks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    price_per_minute_kopecks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    # Included route distance/minutes are deducted before per-unit pricing.
    # Numeric values avoid floating-point money calculation drift.
    included_km: Mapped[Decimal] = mapped_column(
        Numeric(9, 3), nullable=False, default=Decimal("0"), server_default="0"
    )
    included_minutes: Mapped[Decimal] = mapped_column(
        Numeric(9, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    # Operational charges are configured but not collected automatically until
    # verified trip events are implemented end-to-end.
    free_wait_minutes: Mapped[Decimal] = mapped_column(
        Numeric(9, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    waiting_price_per_minute_kopecks: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    stop_price_kopecks: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )

    minimum_fare_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    maximum_fare_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    child_seat_surcharge_kopecks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=10_000,
    )

    animal_transport_surcharge_kopecks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=10_000,
    )

    cargo_vehicle_surcharges: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )

    cargo_loader_price_per_person_kopecks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
# PASSENGER PROFILES
# ============================================================

class PassengerProfile(Base):
    __tablename__ = "passenger_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        primary_key=True,
    )

    display_name: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
# DRIVER PROFILES
# ============================================================

class DriverProfile(Base):
    __tablename__ = "driver_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        primary_key=True,
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id"),
        nullable=False,
        index=True,
    )

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id"),
        nullable=True,
        index=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    is_online: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    rating: Mapped[Decimal] = mapped_column(
        Numeric(3, 2),
        default=Decimal("5.00"),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
class DriverShift(Base):
    __tablename__ = "driver_shifts"
    __table_args__ = (
        CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name="driver_shifts_end_after_start",
        ),
        Index(
            "uq_driver_shifts_one_open_per_driver",
            "driver_user_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
            sqlite_where=text("ended_at IS NULL"),
        ),
        Index("ix_driver_shifts_city_started", "city_id", "started_at"),
        Index("ix_driver_shifts_branch_started", "branch_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )
    driver_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("driver_profiles.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id"),
        nullable=True,
        index=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
    )


# ============================================================

# DEMAND FORECAST SNAPSHOTS
# Почасовой прогноз спроса и обеспеченности водителями.
# ============================================================

class DemandForecastSnapshot(Base):
    __tablename__ = "demand_forecast_snapshots"
    __table_args__ = (
        CheckConstraint("forecast_orders >= 0", name="demand_forecast_orders_nonnegative"),
        CheckConstraint("forecast_drivers_needed >= 0", name="demand_forecast_need_nonnegative"),
        CheckConstraint("forecast_drivers_available >= 0", name="demand_forecast_supply_nonnegative"),
        CheckConstraint("forecast_shortage >= 0", name="demand_forecast_shortage_nonnegative"),
        CheckConstraint(
            "sample_days >= 0 AND sampled_orders >= 0",
            name="demand_forecast_samples_nonnegative",
        ),
        Index("ix_demand_forecast_scope_target", "city_id", "branch_id", "target_hour"),
        Index("ix_demand_forecast_scope_generated", "city_id", "branch_id", "generated_at"),
        Index("ix_demand_forecast_pending_evaluation", "target_hour", "evaluated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("cities.id", ondelete="CASCADE"), nullable=False
    )
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=True
    )
    target_hour: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    forecast_orders: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    forecast_drivers_needed: Mapped[int] = mapped_column(Integer, nullable=False)
    forecast_drivers_available: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    forecast_shortage: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_days: Mapped[int] = mapped_column(Integer, nullable=False)
    sampled_orders: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    service_minutes: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    service_time_source: Mapped[str] = mapped_column(String(32), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    actual_orders: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_drivers_available: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# DRIVER PUBLIC PROFILE
# ============================================================

class DriverPublicProfile(Base):
    """Passenger-facing name and photo, served only by authorized endpoints."""
    __tablename__ = "driver_public_profiles"

    driver_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("driver_profiles.user_id", ondelete="CASCADE"),
        primary_key=True,
    )
    jpeg: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(80), nullable=True)


# ============================================================
# DRIVER LOCATIONS
# Последнее известное местоположение водителя
# ============================================================

class DriverLocation(Base):
    __tablename__ = "driver_locations"

    __table_args__ = (
        CheckConstraint(
            "latitude >= -90 AND latitude <= 90",
            name="driver_locations_latitude_range",
        ),
        CheckConstraint(
            "longitude >= -180 AND longitude <= 180",
            name="driver_locations_longitude_range",
        ),
        CheckConstraint(
            "accuracy_meters IS NULL OR accuracy_meters >= 0",
            name="driver_locations_accuracy_nonnegative",
        ),
        Index(
            "ix_driver_locations_recorded_at",
            "recorded_at",
        ),
    )

    driver_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "driver_profiles.user_id",
            ondelete="CASCADE",
        ),
        primary_key=True,
        nullable=False,
    )

    latitude: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    longitude: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    accuracy_meters: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(

        DateTime(timezone=True),
        nullable=False,
    )


# ============================================================
# DISPATCHER PROFILES
# ============================================================

class DispatcherProfile(Base):
    __tablename__ = "dispatcher_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        primary_key=True,
    )

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id"),
        nullable=True,
        index=True,
    )

    role: Mapped[str] = mapped_column(
        String(40),
        default="dispatcher",
        nullable=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
# VEHICLES
# ============================================================

class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    driver_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("driver_profiles.user_id"),
        nullable=False,
        index=True,
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id"),
        nullable=False,
        index=True,
    )

    make: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
    )

    model: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
    )

    color: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    license_plate: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        unique=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
# CITY ORDER COUNTERS
# ============================================================

class CityOrderCounter(Base):
    __tablename__ = "city_order_counters"

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id"),
        primary_key=True,
    )

    last_number: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        onupdate=now_utc,
        nullable=False,
    )


# ============================================================
# ORDERS
# ============================================================

class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint(
            "city_id",
            "idempotency_key",
            name="uq_orders_city_idempotency",
        ),
        UniqueConstraint(
            "public_number",
            name="uq_orders_public_number",
        ),
        CheckConstraint(
            "price_rub IS NULL OR price_rub >= 0",
            name="orders_price_rub_nonnegative",
        ),
        CheckConstraint(
            "price_kopecks IS NULL OR price_kopecks >= 0",
            name="orders_price_kopecks_nonnegative",
        ),
        CheckConstraint(
            "cargo_loaders >= 0 AND cargo_loaders <= 4",
            name="orders_cargo_loaders_range",
        ),
        CheckConstraint(
            """
            (
                fare_base_price_kopecks IS NULL
                AND fare_distance_price_kopecks IS NULL
                AND fare_time_price_kopecks IS NULL
                AND fare_limit_adjustment_kopecks IS NULL
                AND child_seat_surcharge_kopecks IS NULL
                AND animal_transport_surcharge_kopecks IS NULL
                AND cargo_vehicle_surcharge_kopecks IS NULL
                AND cargo_loaders_surcharge_kopecks IS NULL
                AND fare_dynamic_adjustment_kopecks IS NULL
            )
            OR
            (
                fare_base_price_kopecks IS NOT NULL
                AND fare_dynamic_adjustment_kopecks IS NOT NULL
                AND fare_distance_price_kopecks IS NOT NULL
                AND fare_time_price_kopecks IS NOT NULL
                AND fare_limit_adjustment_kopecks IS NOT NULL
                AND child_seat_surcharge_kopecks IS NOT NULL
                AND animal_transport_surcharge_kopecks IS NOT NULL
                AND cargo_vehicle_surcharge_kopecks IS NOT NULL
                AND cargo_loaders_surcharge_kopecks IS NOT NULL
                AND price_kopecks IS NOT NULL
                AND fare_dynamic_adjustment_kopecks >= 0
                AND fare_base_price_kopecks >= 0
                AND fare_distance_price_kopecks >= 0
                AND fare_time_price_kopecks >= 0
                AND child_seat_surcharge_kopecks >= 0
                AND animal_transport_surcharge_kopecks >= 0
                AND cargo_vehicle_surcharge_kopecks >= 0
                AND cargo_loaders_surcharge_kopecks >= 0
                AND price_kopecks =
                    fare_base_price_kopecks
                    + fare_dynamic_adjustment_kopecks
                    + fare_distance_price_kopecks
                    + fare_time_price_kopecks
                    + fare_limit_adjustment_kopecks
                    + child_seat_surcharge_kopecks
                    + animal_transport_surcharge_kopecks
                    + cargo_vehicle_surcharge_kopecks
                    + cargo_loaders_surcharge_kopecks
            )
            """,
            name="orders_fare_breakdown_consistent",
        ),
        Index("ix_orders_passenger_created_id", "passenger_user_id", "created_at", "id"),
        Index("ix_orders_passenger_active_created", "passenger_user_id", "created_at", "id",
              postgresql_where=text("status IN ('new','accepted','assigned','arrived','in_progress')"),
              sqlite_where=text("status IN ('new','accepted','assigned','arrived','in_progress')")),
        Index(
            "ix_orders_city_status_created",
            "city_id",
            "status",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    public_number: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id"),
        nullable=False,
        index=True,
    )

    tariff_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tariffs.id"),
        nullable=True,
        index=True,
    )

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id"),
        nullable=True,
        index=True,
    )

    passenger_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("passenger_profiles.user_id"),
    )

    driver_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("driver_profiles.user_id"),
        index=True,
    )

    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("vehicles.id"),
    )

    customer_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    customer_phone: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    pickup_address: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    destination_address: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    pickup_latitude: Mapped[float | None] = mapped_column(Float)
    pickup_longitude: Mapped[float | None] = mapped_column(Float)
    destination_latitude: Mapped[float | None] = mapped_column(Float)
    destination_longitude: Mapped[float | None] = mapped_column(Float)

    route_distance_meters: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    route_duration_seconds: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    routing_provider: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(40),
        default="new",
        nullable=False,
        index=True,
    )

    payment_method: Mapped[str] = mapped_column(
        String(30),
        default="cash",
        nullable=False,
    )

    price_rub: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    price_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    dynamic_pricing_settings_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "dynamic_pricing_settings.id",
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )

    dynamic_pricing_multiplier: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )

    dynamic_driver_distance_km: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2),
        nullable=True,
    )

    fare_dynamic_adjustment_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    dynamic_pricing_breakdown: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )
    fare_base_price_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    fare_distance_price_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    fare_time_price_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    fare_limit_adjustment_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    child_seat: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    animal_transport: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    cargo_vehicle: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )

    cargo_description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    cargo_loaders: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    child_seat_surcharge_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    animal_transport_surcharge_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    cargo_vehicle_surcharge_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    cargo_loaders_surcharge_kopecks: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    comment: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        onupdate=now_utc,
        nullable=False,
    )


# ============================================================
# ORDER STATUS HISTORY
# ============================================================

class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id"),
        nullable=False,
        index=True,
    )

    old_status: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )

    new_status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
# TARIFF CHANGE HISTORY
# Неизменяемый журнал изменений тарифов
# ============================================================

class TariffChangeHistory(Base):
    __tablename__ = "tariff_change_history"

    __table_args__ = (
        Index(
            "ix_tariff_history_city_changed",
            "city_id",
            "changed_at",
        ),
        Index(
            "ix_tariff_history_tariff_changed",
            "tariff_id",
            "changed_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    tariff_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tariffs.id", ondelete="RESTRICT"),
        nullable=False,
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id", ondelete="RESTRICT"),
        nullable=False,
    )

    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    action: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    old_values: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    new_values: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
    )

    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
        index=True,
    )


# ============================================================
# DYNAMIC PRICING SETTINGS
# Настройки динамического коэффициента по городу и филиалу
# ============================================================

class DynamicPricingSettings(Base):
    __tablename__ = "dynamic_pricing_settings"

    __table_args__ = (
        CheckConstraint(
            "max_multiplier >= 1.0",
            name="dynamic_pricing_max_multiplier_min",
        ),
        CheckConstraint(
            "driver_radius_km >= 0",
            name="dynamic_pricing_driver_radius_nonnegative",
        ),
        CheckConstraint(
            "driver_distance_start_multiplier >= 1.0",
            name="dynamic_pricing_driver_start_min",
        ),
        CheckConstraint(
            "driver_distance_threshold_km > driver_radius_km",
            name="dynamic_pricing_driver_threshold_gt_radius",
        ),
        CheckConstraint(
            "driver_distance_threshold_multiplier >= "
            "driver_distance_start_multiplier",
            name="dynamic_pricing_driver_threshold_multiplier_valid",
        ),
        CheckConstraint(
            "driver_distance_step_km > 0",
            name="dynamic_pricing_driver_step_km_positive",
        ),
        CheckConstraint(
            "driver_distance_step_multiplier >= 0",
            name="dynamic_pricing_driver_step_multiplier_nonnegative",
        ),
        UniqueConstraint(
            "city_id",
            "branch_id",
            name="uq_dynamic_pricing_city_branch",
        ),
        Index(
            "ix_dynamic_pricing_city_branch",
            "city_id",
            "branch_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    max_multiplier: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("2.50"),
        nullable=False,
    )

    driver_radius_km: Mapped[Decimal] = mapped_column(
        Numeric(6, 2),
        default=Decimal("4.00"),
        nullable=False,
    )

    driver_distance_start_multiplier: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("1.50"),
        nullable=False,
    )

    driver_distance_threshold_km: Mapped[Decimal] = mapped_column(
        Numeric(6, 2),
        default=Decimal("20.00"),
        nullable=False,
    )

    driver_distance_threshold_multiplier: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("2.00"),
        nullable=False,
    )

    driver_distance_step_km: Mapped[Decimal] = mapped_column(
        Numeric(6, 2),
        default=Decimal("3.00"),
        nullable=False,
    )

    driver_distance_step_multiplier: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.20"),
        nullable=False,
    )

    weather_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    weather_addition: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        nullable=False,
    )

    traffic_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    traffic_addition: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        nullable=False,
    )

    demand_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    demand_addition: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        nullable=False,
    )

    other_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    other_addition: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        nullable=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        onupdate=now_utc,
        nullable=False,
    )


# ============================================================
# DYNAMIC PRICING CHANGE HISTORY
# История изменений настроек динамического коэффициента
# ============================================================

class DynamicPricingChangeHistory(Base):
    __tablename__ = "dynamic_pricing_change_history"

    __table_args__ = (
        Index(
            "ix_dynamic_pricing_history_city_changed",
            "city_id",
            "changed_at",
        ),
        Index(
            "ix_dynamic_pricing_history_settings_changed",
            "settings_id",
            "changed_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    settings_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "dynamic_pricing_settings.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id", ondelete="RESTRICT"),
        nullable=False,
    )

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=True,
    )

    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    action: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    old_values: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    new_values: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
    )

    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
        index=True,
    )



# ============================================================
# DISPATCHER AUTOMATION MODE
# Единый режим автоматизации города/филиала
# ============================================================

class DispatcherAutomationSettings(Base):
    __tablename__ = "dispatcher_automation_settings"

    __table_args__ = (
        UniqueConstraint(
            "city_id",
            "branch_id",
            name="uq_dispatcher_automation_city_branch",
        ),
        Index(
            "ix_dispatcher_automation_city_branch",
            "city_id",
            "branch_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )
    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        server_default="true",
    )
    shadow_mode: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        server_default="false",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        onupdate=now_utc,
        nullable=False,
    )


class DispatcherAutomationChangeHistory(Base):
    __tablename__ = "dispatcher_automation_change_history"

    __table_args__ = (
        Index(
            "ix_dispatcher_automation_history_city_changed",
            "city_id",
            "changed_at",
        ),
        Index(
            "ix_dispatcher_automation_history_settings_changed",
            "settings_id",
            "changed_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )
    settings_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dispatcher_automation_settings.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=True,
    )
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    old_values: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    new_values: Mapped[dict] = mapped_column(JSON, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
        index=True,
    )



# ============================================================
# DYNAMIC PRICING APPROVALS
# Предложения динамического коэффициента и решения диспетчера
# ============================================================

class DynamicPricingApproval(Base):
    __tablename__ = "dynamic_pricing_approvals"

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired')",
            name="dynamic_pricing_approval_status_valid",
        ),
        Index(
            "ix_dynamic_pricing_approvals_scope_status",
            "city_id",
            "branch_id",
            "status",
            "expires_at",
        ),
        Index(
            "ix_dynamic_pricing_approvals_passenger_created",
            "passenger_user_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )
    passenger_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False,
    )
    # Price-affecting fingerprint only; deliberately excludes passenger PII.
    request_fingerprint: Mapped[dict] = mapped_column(JSON, nullable=False)
    quote: Mapped[dict] = mapped_column(JSON, nullable=False)
    decision_source: Mapped[str | None] = mapped_column(
        String(24),
        nullable=True,
    )
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    decision_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    price_quote_token: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    price_quote_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


# ============================================================
# DRIVER FINANCE TRANSACTIONS
# Неизменяемый журнал финансовых операций водителей
# ============================================================

class DriverFinanceTransaction(Base):
    __tablename__ = "driver_finance_transactions"

    __table_args__ = (
        UniqueConstraint(
            "order_id",
            "transaction_type",
            name="uq_driver_finance_order_type",
        ),
        CheckConstraint(
            "fare_kopecks >= 0",
            name="driver_finance_fare_nonnegative",
        ),
        CheckConstraint(
            "commission_rate_percent >= 0 "
            "AND commission_rate_percent <= 100",
            name="driver_finance_commission_rate_range",
        ),
        CheckConstraint(
            "commission_kopecks >= 0",
            name="driver_finance_commission_nonnegative",
        ),
        CheckConstraint(
            "driver_earning_kopecks >= 0",
            name="driver_finance_earning_nonnegative",
        ),
        Index(
            "ix_driver_finance_driver_created",
            "driver_user_id",
            "created_at",
        ),
        Index(
            "ix_driver_finance_city_created",
            "city_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    driver_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "driver_profiles.user_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )

    order_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "orders.id",
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "cities.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "branches.id",
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )

    transaction_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    payment_method: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    driver_rating: Mapped[Decimal | None] = mapped_column(
        Numeric(3, 2),
        nullable=True,
    )

    fare_kopecks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    commission_rate_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
    )

    commission_kopecks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    driver_earning_kopecks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    balance_change_kopecks: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
# DRIVER WALLETS
# Баланс водителя. Отрицательное значение означает долг перед VEXA.
# ============================================================

class DriverWallet(Base):
    __tablename__ = "driver_wallets"

    __table_args__ = (
        CheckConstraint(
            "reserved_kopecks >= 0",
            name="driver_wallet_reserved_nonnegative",
        ),
        CheckConstraint(
            "reserved_kopecks = 0 OR reserved_kopecks <= balance_kopecks",
            name="driver_wallet_reserved_lte_balance",
        ),
        Index(
            "ix_driver_wallets_city_branch",
            "city_id",
            "branch_id",
        ),
    )

    driver_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "driver_profiles.user_id",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )

    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    balance_kopecks: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
    )

    reserved_kopecks: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        onupdate=now_utc,
        nullable=False,
    )


# ============================================================
# DRIVER WALLET TRANSACTIONS
# Неизменяемый журнал изменения баланса и резерва
# ============================================================

class DriverWalletTransaction(Base):
    __tablename__ = "driver_wallet_transactions"

    __table_args__ = (
        UniqueConstraint(
            "driver_user_id",
            "idempotency_key",
            name="uq_driver_wallet_transaction_idempotency",
        ),
        CheckConstraint(
            "reserved_after_kopecks >= 0",
            name="driver_wallet_tx_reserved_after_nonnegative",
        ),
        Index(
            "ix_driver_wallet_tx_driver_created",
            "driver_user_id",
            "created_at",
        ),
        Index(
            "ix_driver_wallet_tx_order",
            "order_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    driver_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "driver_wallets.driver_user_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )

    order_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=True,
    )

    transaction_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    payment_method: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    balance_change_kopecks: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    reserved_change_kopecks: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
    )

    balance_after_kopecks: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    reserved_after_kopecks: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )


# ============================================================
# DRIVER PAYOUT METHODS
# Токенизированные реквизиты для выплат: карта или СБП
# Полные платёжные реквизиты здесь не хранятся.
# ============================================================

class DriverPayoutMethod(Base):
    __tablename__ = "driver_payout_methods"

    __table_args__ = (
        CheckConstraint(
            "method_type IN ('card', 'sbp')",
            name="driver_payout_method_type_valid",
        ),
        Index(
            "ix_driver_payout_methods_driver_active",
            "driver_user_id",
            "is_active",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    driver_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "driver_profiles.user_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )

    method_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    provider: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
    )

    provider_method_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    masked_details: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    display_label: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
    )

    is_default: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        onupdate=now_utc,
        nullable=False,
    )


# ============================================================
# DRIVER PAYOUT REQUESTS
# Заявки водителей на автоматический вывод средств
# ============================================================

class DriverPayoutRequest(Base):
    __tablename__ = "driver_payout_requests"

    __table_args__ = (
        CheckConstraint(
            "amount_kopecks >= 1000",
            name="driver_payout_amount_minimum",
        ),
        CheckConstraint(
            "status IN "
            "('pending', 'processing', 'completed', 'rejected', 'failed')",
            name="driver_payout_status_valid",
        ),
        UniqueConstraint(
            "provider",
            "provider_payout_id",
            name="uq_driver_payout_provider_reference",
        ),
        Index(
            "ix_driver_payout_driver_created",
            "driver_user_id",
            "created_at",
        ),
        Index(
            "ix_driver_payout_status_created",
            "status",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    driver_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "driver_profiles.user_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )

    payout_method_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "driver_payout_methods.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )

    amount_kopecks: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        index=True,
    )

    provider: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )

    provider_payout_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    failure_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        unique=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_utc,
        nullable=False,
    )

    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


# VEXA Wallet v0.3.43: status of the actual payee must be separate from the driver.
class DriverSettlementProfile(Base):
    __tablename__ = "driver_settlement_profiles"
    __table_args__ = (
        CheckConstraint("payment_type IN ('self_employed', 'sole_proprietor', 'fleet_driver')", name="ck_driver_settlement_type"),
        CheckConstraint("verification_status IN ('pending', 'verified', 'rejected')", name="ck_driver_settlement_verification"),
    )
    driver_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("driver_profiles.user_id", ondelete="RESTRICT"), primary_key=True)
    payment_type: Mapped[str] = mapped_column(String(32), nullable=False)
    fleet_organization_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    provider_recipient_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now_utc, onupdate=now_utc)


class TripPaymentConfirmation(Base):
    """A payment is recorded ONLY by a trusted provider adapter, not the Driver app."""
    __tablename__ = "trip_payment_confirmations"
    __table_args__ = (
        UniqueConstraint("provider", "provider_payment_id", name="uq_trip_payment_provider_ref"),
        CheckConstraint("amount_kopecks > 0", name="ck_trip_payment_positive"),
    )
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), primary_key=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_payment_id: Mapped[str] = mapped_column(String(128), nullable=False)
    amount_kopecks: Mapped[int] = mapped_column(BigInteger, nullable=False)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now_utc)


# Creating a DriverProfile in ORM also creates the zero-balance accounting wallet.
# Historical driver rows are backfilled by migration 0021.
from sqlalchemy import event

@event.listens_for(DriverProfile, "after_insert")
def create_wallet_for_new_driver(mapper, connection, target):
    connection.execute(
        DriverWallet.__table__.insert().values(
            driver_user_id=target.user_id, city_id=target.city_id,
            branch_id=target.branch_id, balance_kopecks=0,
            reserved_kopecks=0, created_at=now_utc(), updated_at=now_utc(),
        )
    )


# ============================================================
# DISPATCH SHADOW ASSIGNMENTS
# Безопасная оценка автоназначения без отправки предложения водителю
# ============================================================

class DispatchShadowDecision(Base):
    __tablename__ = "dispatch_shadow_decisions"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_dispatch_shadow_decisions_order"),
        Index("ix_dispatch_shadow_decisions_scope_evaluated", "city_id", "branch_id", "evaluated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    city_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    candidate_driver_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("driver_profiles.user_id", ondelete="SET NULL"),
        nullable=True,
    )
    candidate_vehicle_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("vehicles.id", ondelete="SET NULL"),
        nullable=True,
    )
    distance_meters: Mapped[int | None] = mapped_column(Integer, nullable=True)
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
    )
