"""P3.1 Generate Baseline Plan and P3.2 Compare Route Performance (FR06, FR07)."""
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.evaluation.baseline import BaselineInfeasible, build_baseline
from app.evaluation.models import BaselineRoute, BaselineStop, Comparison
from app.routing.metrics import distance_matrix, route_distance_km, route_minutes
from app.routing.adjustment import original_routes
from app.routing.models import RoutePlan

DISTANCE_TARGET_PCT = 10.0  # BO01
TIME_TARGET_PCT = 15.0  # BO02


class ComparisonError(Exception):
    pass


@dataclass
class PlanInputs:
    """The plan's own snapshot, so the baseline uses the same data, fleet and matrix (BRULE03)."""

    points: list[tuple[float, float]]
    codes: list[str]
    demands: list[float]
    vehicle_codes: list[str]
    capacities: list[float]


def plan_inputs(plan: RoutePlan) -> PlanInputs:
    stops = sorted((s for r in original_routes(plan) for s in r.stops), key=lambda s: s.store_code)
    vehicles = sorted(plan.vehicles, key=lambda v: v.vehicle_code)
    return PlanInputs(
        points=[(plan.warehouse_latitude, plan.warehouse_longitude)] + [(s.latitude, s.longitude) for s in stops],
        codes=[plan.warehouse_code] + [s.store_code for s in stops],
        demands=[0.0] + [s.demand_kg for s in stops],
        vehicle_codes=[v.vehicle_code for v in vehicles],
        capacities=[v.capacity_kg for v in vehicles],
    )


def reduction_pct(baseline: float, optimised: float) -> float:
    """BRULE04: (Baseline - Optimised) / Baseline x 100%."""
    return (baseline - optimised) / baseline * 100


def _next_id(db: Session) -> str:
    highest = db.scalar(select(func.max(Comparison.comparison_id))) or "SS0000"
    return f"SS{int(highest[2:]) + 1:04d}"


def compare(db: Session, plan: RoutePlan, user_id: str) -> tuple[Comparison, bool]:
    """Return the comparison for `plan`, creating it if needed. The flag is True when created."""
    existing = db.scalar(select(Comparison).where(Comparison.plan_id == plan.plan_id))
    if existing:
        return existing, False

    inputs = plan_inputs(plan)
    matrix = distance_matrix(inputs.points)
    try:
        sequences = build_baseline(inputs.points, inputs.codes, inputs.demands, inputs.capacities, matrix)
    except BaselineInfeasible as error:
        left = ", ".join(inputs.codes[n] for n in error.unassigned)
        raise ComparisonError(
            "Không lập được baseline theo quy tắc gán hiện tại: đã xét hết các xe nhưng còn cửa hàng "
            f"chưa được gán ({left}). Không tính KPI cho lần so sánh này."
        ) from None

    comparison = Comparison(comparison_id=_next_id(db), plan_id=plan.plan_id, created_at=datetime.now(UTC), created_by=user_id)
    for number, sequence in enumerate(sequences, start=1):
        distance = route_distance_km(matrix, sequence.nodes)
        vehicle = inputs.vehicle_codes[sequence.vehicle_index]
        comparison.routes.append(BaselineRoute(
            vehicle_code=vehicle,
            route_number=number,
            load_kg=sum(inputs.demands[n] for n in sequence.nodes),
            distance_km=distance,
            duration_min=route_minutes(distance, len(sequence.nodes)),
            stops=[BaselineStop(vehicle_code=vehicle, sequence=i, store_code=inputs.codes[n]) for i, n in enumerate(sequence.nodes, start=1)],
        ))

    comparison.baseline_total_km = sum(r.distance_km for r in comparison.routes)
    comparison.baseline_longest_min = max(r.duration_min for r in comparison.routes)
    original = original_routes(plan)  # FR04 decision Q4: KPI compares the original proposal (DD 5.1.5)
    comparison.optimised_total_km = sum(r.distance_km for r in original)
    comparison.optimised_longest_min = max(r.duration_min for r in original)
    comparison.distance_reduction_pct = reduction_pct(comparison.baseline_total_km, comparison.optimised_total_km)
    comparison.time_reduction_pct = reduction_pct(comparison.baseline_longest_min, comparison.optimised_longest_min)
    comparison.kpi_met = (
        comparison.distance_reduction_pct >= DISTANCE_TARGET_PCT and comparison.time_reduction_pct >= TIME_TARGET_PCT
    )
    db.add(comparison)
    db.commit()
    return comparison, True
