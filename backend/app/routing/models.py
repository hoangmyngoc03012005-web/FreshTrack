"""Data store D4 (proposed routes). Trips (FR05) are added in a later step."""
from datetime import date, datetime
from enum import Enum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class RouteVersion(str, Enum):
    """Loại phiên bản tuyến (Data Dictionary 2.2). Adjusted versions come with FR04."""

    ORIGINAL = "Đề xuất gốc"
    ADJUSTED = "Đã điều chỉnh"


class RoutePlan(Base):
    """Groups the routes produced by one optimisation run. D4 has no such field, so it is added here.

    A plan keeps a snapshot of its inputs (warehouse position, every vehicle's capacity, each
    store's position and demand). Later edits to D1-D3 therefore never change a stored plan, and
    the baseline for a plan is built from exactly the same data (BRULE03).
    """

    __tablename__ = "route_plans"

    plan_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(String(20), ForeignKey("users.user_id"))
    warehouse_code: Mapped[str] = mapped_column(String(20), ForeignKey("warehouses.warehouse_code"))
    warehouse_latitude: Mapped[float] = mapped_column(Float)
    warehouse_longitude: Mapped[float] = mapped_column(Float)
    solver_seconds: Mapped[float] = mapped_column(Float)

    routes: Mapped[list["Route"]] = relationship(order_by="Route.route_id", cascade="all, delete-orphan")
    vehicles: Mapped[list["PlanVehicle"]] = relationship(order_by="PlanVehicle.vehicle_code", cascade="all, delete-orphan")
    confirmation: Mapped["PlanConfirmation | None"] = relationship(viewonly=True)


class PlanVehicle(Base):
    """The fleet available when the plan was made, including vehicles left unused."""

    __tablename__ = "plan_vehicles"
    __table_args__ = (CheckConstraint("capacity_kg > 0", name="ck_plan_vehicle_capacity"),)

    plan_id: Mapped[str] = mapped_column(String(20), ForeignKey("route_plans.plan_id", ondelete="CASCADE"), primary_key=True)
    vehicle_code: Mapped[str] = mapped_column(String(20), ForeignKey("vehicles.vehicle_code"), primary_key=True)
    capacity_kg: Mapped[float] = mapped_column(Float)


class Route(Base):
    __tablename__ = "routes"
    __table_args__ = (
        UniqueConstraint("plan_id", "vehicle_code", "version", name="uq_route_vehicle_per_plan"),
        CheckConstraint("load_kg >= 0", name="ck_route_load"),
        CheckConstraint("distance_km >= 0", name="ck_route_distance"),
        CheckConstraint("duration_min >= 0", name="ck_route_duration"),
        # Target of the trips foreign key, so a trip's plan and vehicle always match its route.
        Index("uq_route_identity", "route_id", "plan_id", "vehicle_code", unique=True),
    )

    route_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(20), ForeignKey("route_plans.plan_id", ondelete="CASCADE"))
    version: Mapped[RouteVersion] = mapped_column(
        SqlEnum(RouteVersion, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e])
    )
    vehicle_code: Mapped[str] = mapped_column(String(20), ForeignKey("vehicles.vehicle_code"))
    load_kg: Mapped[float] = mapped_column(Float)
    distance_km: Mapped[float] = mapped_column(Float)
    duration_min: Mapped[float] = mapped_column(Float)

    stops: Mapped[list["RouteStop"]] = relationship(order_by="RouteStop.sequence", cascade="all, delete-orphan")


class RouteStop(Base):
    __tablename__ = "route_stops"
    __table_args__ = (
        UniqueConstraint("route_id", "store_code", name="uq_store_once_per_route"),
        CheckConstraint("sequence >= 1", name="ck_stop_sequence"),
    )

    route_id: Mapped[str] = mapped_column(String(30), ForeignKey("routes.route_id", ondelete="CASCADE"), primary_key=True)
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_code: Mapped[str] = mapped_column(String(20), ForeignKey("stores.store_code"))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    demand_kg: Mapped[float] = mapped_column(Float)


class TripStatus(str, Enum):
    """Trạng thái chốt (Data Dictionary 2.2). A route without a trip is "Chưa chốt"."""

    NOT_CONFIRMED = "Chưa chốt"
    CONFIRMED = "Đã chốt"


class PlanConfirmation(Base):
    """Who confirmed a plan, when, and for which shift ("ca", BRULE01 (4))."""

    __tablename__ = "plan_confirmations"
    __table_args__ = (UniqueConstraint("plan_id", "shift_date", name="uq_confirmation_plan_shift"),)

    plan_id: Mapped[str] = mapped_column(String(20), ForeignKey("route_plans.plan_id"), primary_key=True)
    shift_date: Mapped[date] = mapped_column(Date)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[str] = mapped_column(String(20), ForeignKey("users.user_id"))


class Trip(Base):
    """D4 trip: Mã chuyến + Mã tuyến + Mã xe + Trạng thái chốt (FR05). The assigned driver (FR17) is in TripDriver."""

    __tablename__ = "trips"
    __table_args__ = (
        UniqueConstraint("route_id", name="uq_trip_per_route"),
        # Target of the temperature readings foreign key: a reading's vehicle must be the trip's vehicle.
        Index("uq_trip_identity", "trip_code", "vehicle_code", unique=True),
        # SQLAlchemy does not add a CHECK for Enum columns by default, so the closed list is enforced here.
        CheckConstraint("status IN ('Chưa chốt', 'Đã chốt')", name="ck_trip_status"),
        UniqueConstraint("vehicle_code", "shift_date", name="uq_one_trip_per_vehicle_per_shift"),
        ForeignKeyConstraint(
            ["route_id", "plan_id", "vehicle_code"],
            ["routes.route_id", "routes.plan_id", "routes.vehicle_code"],
            name="fk_trip_route",
        ),
        ForeignKeyConstraint(
            ["plan_id", "shift_date"],
            ["plan_confirmations.plan_id", "plan_confirmations.shift_date"],
            name="fk_trip_confirmation",
        ),
    )

    trip_code: Mapped[str] = mapped_column(String(30), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(20))
    route_id: Mapped[str] = mapped_column(String(30))
    vehicle_code: Mapped[str] = mapped_column(String(20), ForeignKey("vehicles.vehicle_code"))
    shift_date: Mapped[date] = mapped_column(Date)
    status: Mapped[TripStatus] = mapped_column(
        SqlEnum(TripStatus, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e])
    )


class TripDriver(Base):
    """D4 "Mã người dùng tài xế được giao chuyến" (FR17, P2.6; Data Dictionary 2.2 and 5.1.5 step 6).

    The Coordinator assigns a user whose role is Tài xế to a confirmed trip; P2.6 records it before the
    route is sent to the driver. Kept in its own table so the locked trip rows (FR05) are never updated.
    Approved for Step 11.3: a trip is assigned once (changing the driver is not specified: 409).
    A driver takes at most one trip per shift ("ca" = shift_date): checked by the API and, for concurrent
    requests, by the trigger trg_trip_drivers_one_per_shift (migrations.py). Trips on other shifts are allowed,
    and a driver is not tied to a vehicle. Route-adjustment confirmation fields belong to FR04/FR08.
    """

    __tablename__ = "trip_drivers"

    trip_code: Mapped[str] = mapped_column(String(30), ForeignKey("trips.trip_code"), primary_key=True)
    driver_user_id: Mapped[str] = mapped_column(String(20), ForeignKey("users.user_id"))
    assigned_by: Mapped[str] = mapped_column(String(20), ForeignKey("users.user_id"))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TripProgressStatus(str, Enum):
    """Operational status of a confirmed trip, derived from TripProgress: Đã chốt -> Đang giao -> Hoàn thành."""

    NOT_STARTED = "Đã chốt"
    IN_PROGRESS = "Đang giao"
    COMPLETED = "Hoàn thành"


class TripProgress(Base):
    """When the assigned driver started and completed the trip (one row per started trip, none before).

    Kept in its own table so the locked trip rows (FR05) are never updated. The row is inserted by "Bắt đầu
    chuyến" and completed once by "Hoàn thành chuyến"; no step can be skipped or undone. Besides the API checks,
    triggers (migrations.py) refuse a start by anyone but the assigned driver, any change after completion,
    a change of the start, and deletion.
    """

    __tablename__ = "trip_progress"
    __table_args__ = (
        CheckConstraint("(completed_at IS NULL) = (completed_by IS NULL)", name="ck_trip_progress_completed_pair"),
        CheckConstraint("completed_at IS NULL OR completed_at >= started_at", name="ck_trip_progress_order"),
    )

    trip_code: Mapped[str] = mapped_column(String(30), ForeignKey("trips.trip_code"), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_by: Mapped[str] = mapped_column(String(20), ForeignKey("users.user_id"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by: Mapped[str | None] = mapped_column(String(20), ForeignKey("users.user_id"), nullable=True)
