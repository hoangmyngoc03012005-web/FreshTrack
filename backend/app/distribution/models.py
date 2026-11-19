"""Data stores D1 (warehouse, stores), D2 (vehicles) and D3 (store demand). Units: degrees, kg."""
from sqlalchemy import DDL, CheckConstraint, Float, ForeignKey, String, event
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _coordinate_checks(prefix: str) -> tuple[CheckConstraint, CheckConstraint]:
    return (
        CheckConstraint("latitude BETWEEN -90 AND 90", name=f"ck_{prefix}_latitude"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name=f"ck_{prefix}_longitude"),
    )


class Warehouse(Base):
    __tablename__ = "warehouses"
    __table_args__ = _coordinate_checks("warehouse")

    warehouse_code: Mapped[str] = mapped_column(String(20), primary_key=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)


# The MVP has exactly one central warehouse (C02): a unique index on a constant allows one row.
event.listen(
    Warehouse.__table__,
    "after_create",
    DDL("CREATE UNIQUE INDEX uq_single_warehouse ON warehouses ((1))"),
)


class Store(Base):
    __tablename__ = "stores"
    __table_args__ = _coordinate_checks("store")

    store_code: Mapped[str] = mapped_column(String(20), primary_key=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)


class StoreDemand(Base):
    __tablename__ = "store_demands"
    __table_args__ = (CheckConstraint("demand_kg >= 0", name="ck_demand_not_negative"),)

    store_code: Mapped[str] = mapped_column(
        String(20), ForeignKey("stores.store_code", ondelete="RESTRICT"), primary_key=True
    )
    demand_kg: Mapped[float] = mapped_column(Float)


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (CheckConstraint("capacity_kg > 0", name="ck_capacity_positive"),)

    vehicle_code: Mapped[str] = mapped_column(String(20), primary_key=True)
    capacity_kg: Mapped[float] = mapped_column(Float)
