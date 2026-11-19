"""Write rules for D1-D3 used by both the API and the CSV import."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.distribution.models import Store, StoreDemand, Vehicle, Warehouse


class DataConflict(Exception):
    """The value is valid on its own but conflicts with data already stored."""


def _ensure_not_warehouse(db: Session, code: str) -> None:
    if db.get(Warehouse, code):
        raise DataConflict(f"Mã {code} đang là mã kho trung tâm.")


def save_warehouse(db: Session, code: str, latitude: float, longitude: float) -> Warehouse:
    current = db.scalar(select(Warehouse))
    if current and current.warehouse_code != code:
        raise DataConflict(
            f"Hệ thống chỉ có một kho trung tâm ({current.warehouse_code}), không thể thêm kho {code}."
        )
    if db.get(Store, code):
        raise DataConflict(f"Mã {code} đang là mã cửa hàng.")
    warehouse = current or Warehouse(warehouse_code=code)
    warehouse.latitude, warehouse.longitude = latitude, longitude
    db.add(warehouse)
    return warehouse


def create_store(db: Session, code: str, latitude: float, longitude: float) -> Store:
    if db.get(Store, code):
        raise DataConflict(f"Cửa hàng {code} đã tồn tại.")
    _ensure_not_warehouse(db, code)
    store = Store(store_code=code, latitude=latitude, longitude=longitude)
    db.add(store)
    return store


def save_store(db: Session, code: str, latitude: float, longitude: float) -> Store:
    store = db.get(Store, code)
    if store is None:
        return create_store(db, code, latitude, longitude)
    store.latitude, store.longitude = latitude, longitude
    return store


def set_demand(db: Session, store_code: str, demand_kg: float) -> StoreDemand:
    if db.get(Store, store_code) is None:
        raise DataConflict(f"Cửa hàng {store_code} không tồn tại.")
    demand = db.get(StoreDemand, store_code) or StoreDemand(store_code=store_code)
    demand.demand_kg = demand_kg
    db.add(demand)
    return demand


def create_vehicle(db: Session, code: str, capacity_kg: float) -> Vehicle:
    if db.get(Vehicle, code):
        raise DataConflict(f"Xe {code} đã tồn tại.")
    vehicle = Vehicle(vehicle_code=code, capacity_kg=capacity_kg)
    db.add(vehicle)
    return vehicle


def save_vehicle(db: Session, code: str, capacity_kg: float) -> Vehicle:
    vehicle = db.get(Vehicle, code)
    if vehicle is None:
        return create_vehicle(db, code, capacity_kg)
    vehicle.capacity_kg = capacity_kg
    return vehicle
