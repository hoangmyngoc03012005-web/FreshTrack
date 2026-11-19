"""Data store D5: baseline plan and comparison result (Data Dictionary 4.1, 4.2).

The optimised plan is not copied here; it stays in D4 and only its KPI totals are recorded.
"""
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Comparison(Base):
    __tablename__ = "comparisons"

    comparison_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(20), ForeignKey("route_plans.plan_id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(String(20), ForeignKey("users.user_id"))
    baseline_total_km: Mapped[float] = mapped_column(Float)
    optimised_total_km: Mapped[float] = mapped_column(Float)
    distance_reduction_pct: Mapped[float] = mapped_column(Float)
    baseline_longest_min: Mapped[float] = mapped_column(Float)
    optimised_longest_min: Mapped[float] = mapped_column(Float)
    time_reduction_pct: Mapped[float] = mapped_column(Float)
    kpi_met: Mapped[bool] = mapped_column(Boolean)

    routes: Mapped[list["BaselineRoute"]] = relationship(order_by="BaselineRoute.route_number", cascade="all, delete-orphan")


class BaselineRoute(Base):
    __tablename__ = "baseline_routes"
    __table_args__ = (CheckConstraint("load_kg >= 0", name="ck_baseline_load"),)

    comparison_id: Mapped[str] = mapped_column(String(20), ForeignKey("comparisons.comparison_id", ondelete="CASCADE"), primary_key=True)
    vehicle_code: Mapped[str] = mapped_column(String(20), ForeignKey("vehicles.vehicle_code"), primary_key=True)
    route_number: Mapped[int] = mapped_column(Integer)
    load_kg: Mapped[float] = mapped_column(Float)
    distance_km: Mapped[float] = mapped_column(Float)
    duration_min: Mapped[float] = mapped_column(Float)

    stops: Mapped[list["BaselineStop"]] = relationship(order_by="BaselineStop.sequence", cascade="all, delete-orphan")


class BaselineStop(Base):
    __tablename__ = "baseline_stops"
    __table_args__ = (
        ForeignKeyConstraint(
            ["comparison_id", "vehicle_code"],
            ["baseline_routes.comparison_id", "baseline_routes.vehicle_code"],
            ondelete="CASCADE",
        ),
        CheckConstraint("sequence >= 1", name="ck_baseline_sequence"),
    )

    comparison_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    vehicle_code: Mapped[str] = mapped_column(String(20), primary_key=True)
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_code: Mapped[str] = mapped_column(String(20), ForeignKey("stores.store_code"))
