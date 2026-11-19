from pydantic import BaseModel, ConfigDict, Field

from app.distribution.rules import CODE_PATTERN, LATITUDE_RANGE, LONGITUDE_RANGE

_STRICT = ConfigDict(allow_inf_nan=False)
_Code = Field(pattern=CODE_PATTERN)
_Latitude = Field(ge=LATITUDE_RANGE[0], le=LATITUDE_RANGE[1])
_Longitude = Field(ge=LONGITUDE_RANGE[0], le=LONGITUDE_RANGE[1])


class CoordinatesIn(BaseModel):
    model_config = _STRICT
    latitude: float = _Latitude
    longitude: float = _Longitude


class WarehouseIn(CoordinatesIn):
    warehouse_code: str = _Code


class StoreCreate(CoordinatesIn):
    store_code: str = _Code


class DemandIn(BaseModel):
    model_config = _STRICT
    demand_kg: float = Field(ge=0)


class VehicleUpdate(BaseModel):
    model_config = _STRICT
    capacity_kg: float = Field(gt=0)


class VehicleCreate(VehicleUpdate):
    vehicle_code: str = _Code


class WarehouseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    warehouse_code: str
    latitude: float
    longitude: float


class StoreOut(BaseModel):
    store_code: str
    latitude: float
    longitude: float
    demand_kg: float | None


class VehicleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    vehicle_code: str
    capacity_kg: float


class DistributionOut(BaseModel):
    warehouse: WarehouseOut | None
    stores: list[StoreOut]
    vehicles: list[VehicleOut]
