from datetime import date, datetime

from pydantic import BaseModel


class PointOut(BaseModel):
    code: str
    latitude: float
    longitude: float


class StopOut(PointOut):
    sequence: int
    demand_kg: float | None


class RouteOut(BaseModel):
    route_id: str
    version: str
    vehicle_code: str
    capacity_kg: float
    load_kg: float
    distance_km: float
    travel_min: float
    duration_min: float
    stops: list[StopOut]
    status: str = "Chưa chốt"
    trip_code: str | None = None


class TripRefOut(BaseModel):
    trip_code: str
    route_id: str
    vehicle_code: str
    status: str


class ConfirmationOut(BaseModel):
    shift_date: date
    confirmed_at: datetime
    confirmed_by: str
    trips: list[TripRefOut]


class MethodOut(BaseModel):
    road_factor: float
    average_speed_kmh: float
    service_minutes_per_store: float
    balance_metres_per_minute: int
    time_limit_seconds: int


class PlanOut(BaseModel):
    plan_id: str
    created_at: datetime
    created_by: str
    solver_seconds: float
    warehouse: PointOut
    routes: list[RouteOut]
    unused_vehicles: list[str]
    total_distance_km: float
    longest_duration_min: float
    total_load_kg: float
    adjusted: bool = False  # FR04: the routes shown are the "Đã điều chỉnh" version
    method: MethodOut
    confirmation: ConfirmationOut | None = None


class AdjustRouteIn(BaseModel):
    """One vehicle of an adjusted layout: its stores in delivery order. An empty list leaves the vehicle unused."""

    vehicle_code: str
    stops: list[str]


class AdjustmentIn(BaseModel):
    """FR04 (F-2.3-1): the full layout of the plan after the Coordinator's changes."""

    routes: list[AdjustRouteIn]


class VersionOut(BaseModel):
    """One version of a plan's routes (Data Dictionary 2.2 "Loại phiên bản tuyến")."""

    version: str
    routes: list[RouteOut]
    unused_vehicles: list[str]
    total_distance_km: float
    longest_duration_min: float
    total_load_kg: float


class AdjustmentPreviewOut(VersionOut):
    """Recomputed layout, not saved. `overloads` lists the BRULE01 (1) warnings; `can_save` is False if any."""

    plan_id: str
    overloads: list[str]
    can_save: bool


class PlanVersionsOut(BaseModel):
    """AC 04-3 / TC10: both versions side by side. `effective` is the version that confirmation uses."""

    plan_id: str
    confirmed: bool
    effective: str
    original: VersionOut
    adjusted: VersionOut | None


class LatestPlanOut(BaseModel):
    plan: PlanOut | None


class ConfirmIn(BaseModel):
    shift_date: date


class ReadinessOut(BaseModel):
    shift_date: date
    ready: bool
    conflicts: list[str]
    problems: list[str]


class TripDriverOut(BaseModel):
    user_id: str
    display_name: str
    assigned_at: datetime
    assigned_by: str


class DriverOptionOut(BaseModel):
    user_id: str
    display_name: str


class AssignDriverIn(BaseModel):
    driver_user_id: str


class TripOut(BaseModel):
    trip_code: str
    status: str
    shift_date: date
    plan_id: str
    route_id: str
    vehicle_code: str
    capacity_kg: float
    load_kg: float
    distance_km: float
    duration_min: float
    warehouse: PointOut
    stops: list[StopOut]
    confirmed_at: datetime
    confirmed_by: str
    driver: TripDriverOut | None = None  # FR17 (P2.6): the driver assigned to the trip
    # Operational status (Step 13): "Đã chốt" (not started) -> "Đang giao" -> "Hoàn thành", set by the driver.
    progress: str = "Đã chốt"
    started_at: datetime | None = None
    completed_at: datetime | None = None
