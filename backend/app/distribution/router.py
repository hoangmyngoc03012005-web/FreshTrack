"""F1 Manage Distribution Data (FR01). Permissions follow BRULE07 and CB1."""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import require, require_demand_editor
from app.auth.permissions import Function, Level
from app.db import get_db
from app.distribution import service
from app.distribution.csv_import import MAX_FILE_BYTES, ImportFileError, ImportKind, ImportResult, import_csv
from app.distribution.models import Store, StoreDemand, Vehicle, Warehouse
from app.distribution.schemas import (
    CoordinatesIn,
    DemandIn,
    DistributionOut,
    StoreCreate,
    StoreOut,
    VehicleCreate,
    VehicleOut,
    VehicleUpdate,
    WarehouseIn,
    WarehouseOut,
)

router = APIRouter(prefix="/api/distribution", tags=["distribution"])

can_view = require(Function.F1, Level.VIEW, Level.EDIT)
can_edit_locations_and_vehicles = require(Function.F1, Level.EDIT)


def _conflict(error: service.DataConflict) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(error))


def _store_out(store: Store, demand: StoreDemand | None) -> StoreOut:
    return StoreOut(
        store_code=store.store_code,
        latitude=store.latitude,
        longitude=store.longitude,
        demand_kg=demand.demand_kg if demand else None,
    )


@router.get("", response_model=DistributionOut, dependencies=[Depends(can_view)])
def read_distribution(db: Session = Depends(get_db)) -> DistributionOut:
    demands = {d.store_code: d for d in db.scalars(select(StoreDemand))}
    return DistributionOut(
        warehouse=db.scalar(select(Warehouse)),
        stores=[_store_out(s, demands.get(s.store_code)) for s in db.scalars(select(Store).order_by(Store.store_code))],
        vehicles=list(db.scalars(select(Vehicle).order_by(Vehicle.vehicle_code))),
    )


@router.put("/warehouse", response_model=WarehouseOut, dependencies=[Depends(can_edit_locations_and_vehicles)])
def save_warehouse(body: WarehouseIn, db: Session = Depends(get_db)) -> Warehouse:
    try:
        warehouse = service.save_warehouse(db, body.warehouse_code, body.latitude, body.longitude)
    except service.DataConflict as error:
        raise _conflict(error) from None
    db.commit()
    return warehouse


@router.post("/stores", response_model=StoreOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(can_edit_locations_and_vehicles)])
def create_store(body: StoreCreate, db: Session = Depends(get_db)) -> StoreOut:
    try:
        store = service.create_store(db, body.store_code, body.latitude, body.longitude)
    except service.DataConflict as error:
        raise _conflict(error) from None
    db.commit()
    return _store_out(store, None)


@router.patch("/stores/{store_code}", response_model=StoreOut, dependencies=[Depends(can_edit_locations_and_vehicles)])
def update_store(store_code: str, body: CoordinatesIn, db: Session = Depends(get_db)) -> StoreOut:
    store = db.get(Store, store_code)
    if store is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy cửa hàng.")
    store.latitude, store.longitude = body.latitude, body.longitude
    db.commit()
    return _store_out(store, db.get(StoreDemand, store_code))


@router.put("/stores/{store_code}/demand", response_model=StoreOut, dependencies=[Depends(require_demand_editor)])
def set_demand(store_code: str, body: DemandIn, db: Session = Depends(get_db)) -> StoreOut:
    store = db.get(Store, store_code)
    if store is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy cửa hàng.")
    demand = service.set_demand(db, store_code, body.demand_kg)
    db.commit()
    return _store_out(store, demand)


@router.post("/vehicles", response_model=VehicleOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(can_edit_locations_and_vehicles)])
def create_vehicle(body: VehicleCreate, db: Session = Depends(get_db)) -> Vehicle:
    try:
        vehicle = service.create_vehicle(db, body.vehicle_code, body.capacity_kg)
    except service.DataConflict as error:
        raise _conflict(error) from None
    db.commit()
    return vehicle


@router.patch("/vehicles/{vehicle_code}", response_model=VehicleOut, dependencies=[Depends(can_edit_locations_and_vehicles)])
def update_vehicle(vehicle_code: str, body: VehicleUpdate, db: Session = Depends(get_db)) -> Vehicle:
    vehicle = db.get(Vehicle, vehicle_code)
    if vehicle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy xe.")
    vehicle.capacity_kg = body.capacity_kg
    db.commit()
    return vehicle


async def _import(kind: ImportKind, file: UploadFile, db: Session) -> ImportResult:
    raw = await file.read(MAX_FILE_BYTES + 1)
    try:
        return import_csv(db, kind, raw)
    except ImportFileError as error:
        db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from None


@router.post("/import/kho-cua-hang", response_model=ImportResult, dependencies=[Depends(can_edit_locations_and_vehicles)])
async def import_locations(file: UploadFile = File(...), db: Session = Depends(get_db)) -> ImportResult:
    return await _import(ImportKind.LOCATIONS, file, db)


@router.post("/import/xe", response_model=ImportResult, dependencies=[Depends(can_edit_locations_and_vehicles)])
async def import_vehicles(file: UploadFile = File(...), db: Session = Depends(get_db)) -> ImportResult:
    return await _import(ImportKind.VEHICLES, file, db)


@router.post("/import/nhu-cau", response_model=ImportResult, dependencies=[Depends(require_demand_editor)])
async def import_demands(file: UploadFile = File(...), db: Session = Depends(get_db)) -> ImportResult:
    return await _import(ImportKind.DEMANDS, file, db)
