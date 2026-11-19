from datetime import datetime

from pydantic import BaseModel

from app.routing.schemas import PlanOut, StopOut


class BaselineRouteOut(BaseModel):
    route_id: str
    vehicle_code: str
    capacity_kg: float
    load_kg: float
    distance_km: float
    travel_min: float
    duration_min: float
    stops: list[StopOut]


class KpiOut(BaseModel):
    baseline: float
    optimised: float
    reduction_pct: float
    target_pct: float
    met: bool


class ComparisonOut(BaseModel):
    comparison_id: str
    plan_id: str
    created_at: datetime
    created_by: str
    distance: KpiOut
    time: KpiOut
    kpi_met: bool
    baseline_routes: list[BaselineRouteOut]
    baseline_unused_vehicles: list[str]


class EvaluationOut(BaseModel):
    plan: PlanOut | None
    comparison: ComparisonOut | None
