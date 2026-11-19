"""Builds a proposed plan from D1-D3 (Data Dictionary 5.1.5, steps 1 and 2)."""
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.distribution.models import Store, StoreDemand, Vehicle, Warehouse
from app.routing import cvrp
from app.routing.metrics import distance_matrix, route_distance_km, route_minutes
from app.routing.models import PlanVehicle, Route, RoutePlan, RouteStop, RouteVersion


class PlanningError(Exception):
    """No valid plan can be produced. `problems` holds the reasons shown to the coordinator."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass
class _Inputs:
    warehouse: Warehouse | None
    stores: list[Store]
    demands: dict[str, float]
    vehicles: list[Vehicle]


def _kg(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", ".") + " kg"


def _load(db: Session) -> _Inputs:
    return _Inputs(
        warehouse=db.scalar(select(Warehouse)),
        stores=list(db.scalars(select(Store).order_by(Store.store_code))),
        demands={d.store_code: d.demand_kg for d in db.scalars(select(StoreDemand))},
        vehicles=list(db.scalars(select(Vehicle).order_by(Vehicle.vehicle_code))),
    )


def check_inputs(inputs: _Inputs) -> list[str]:
    """Pre-checks from Data Dictionary 5.1.3 and 5.1.5 step 1."""
    problems = []
    if inputs.warehouse is None:
        problems.append("Chưa có kho trung tâm.")
    if not inputs.stores:
        problems.append("Chưa có cửa hàng nào.")
    if not inputs.vehicles:
        problems.append("Chưa có phương tiện nào.")
    missing = [s.store_code for s in inputs.stores if s.store_code not in inputs.demands]
    if missing:
        problems.append(f"Cửa hàng chưa có nhu cầu: {', '.join(missing)}.")
    if problems:
        return problems
    total_demand = sum(inputs.demands[s.store_code] for s in inputs.stores)
    total_capacity = sum(v.capacity_kg for v in inputs.vehicles)
    if total_demand > total_capacity:
        problems.append(
            f"Tổng nhu cầu {_kg(total_demand)} vượt tổng tải trọng {_kg(total_capacity)} của {len(inputs.vehicles)} xe."
        )
    largest = max(v.capacity_kg for v in inputs.vehicles)
    too_big = [s.store_code for s in inputs.stores if inputs.demands[s.store_code] > largest]
    if too_big:
        problems.append(f"Nhu cầu của {', '.join(too_big)} vượt tải trọng lớn nhất của một xe ({_kg(largest)}).")
    return problems


def _next_plan_id(db: Session) -> str:
    highest = db.scalar(select(func.max(RoutePlan.plan_id))) or "PA0000"
    return f"PA{int(highest[2:]) + 1:04d}"


def create_plan(db: Session, user_id: str) -> RoutePlan:
    inputs = _load(db)
    problems = check_inputs(inputs)
    if problems:
        raise PlanningError(problems)

    points = [(inputs.warehouse.latitude, inputs.warehouse.longitude)]
    points += [(s.latitude, s.longitude) for s in inputs.stores]
    matrix = distance_matrix(points)
    demands = [0.0] + [inputs.demands[s.store_code] for s in inputs.stores]
    capacities = [v.capacity_kg for v in inputs.vehicles]

    started = time.perf_counter()
    result = cvrp.solve(matrix, demands, capacities, settings.solver_time_limit_seconds)
    elapsed = time.perf_counter() - started
    if result.outcome is cvrp.Outcome.PROVEN_INFEASIBLE:
        raise PlanningError([
            f"Không có cách phân bổ {len(inputs.stores)} cửa hàng vào {len(capacities)} xe mà không vượt tải trọng "
            "(đã kiểm tra toàn bộ các cách phân bổ). Cần thêm xe, tăng tải trọng hoặc giảm nhu cầu."
        ])
    if result.outcome is cvrp.Outcome.NOT_FOUND:
        raise PlanningError([
            f"Không tìm được phương án trong thời gian cho phép ({settings.solver_time_limit_seconds} giây). "
            "Hãy thử chạy lại."
        ])
    routes = result.routes
    broken = cvrp.violations(routes, demands, capacities)
    if broken:
        raise RuntimeError(f"Solver result breaks BRULE01: {broken}")

    plan = RoutePlan(
        plan_id=_next_plan_id(db),
        created_at=datetime.now(UTC),
        created_by=user_id,
        warehouse_code=inputs.warehouse.warehouse_code,
        warehouse_latitude=inputs.warehouse.latitude,
        warehouse_longitude=inputs.warehouse.longitude,
        solver_seconds=elapsed,
        vehicles=[PlanVehicle(vehicle_code=v.vehicle_code, capacity_kg=v.capacity_kg) for v in inputs.vehicles],
    )
    used = [(vehicle, nodes) for vehicle, nodes in zip(inputs.vehicles, routes) if nodes]
    for number, (vehicle, nodes) in enumerate(used, start=1):
        distance = route_distance_km(matrix, nodes)
        plan.routes.append(Route(
            route_id=f"{plan.plan_id}-{number:02d}",
            version=RouteVersion.ORIGINAL,
            vehicle_code=vehicle.vehicle_code,
            load_kg=sum(demands[n] for n in nodes),
            distance_km=distance,
            duration_min=route_minutes(distance, len(nodes)),
            stops=[
                RouteStop(
                    sequence=i,
                    store_code=inputs.stores[n - 1].store_code,
                    latitude=inputs.stores[n - 1].latitude,
                    longitude=inputs.stores[n - 1].longitude,
                    demand_kg=demands[n],
                )
                for i, n in enumerate(nodes, start=1)
            ],
        ))
    db.add(plan)
    db.commit()
    return plan
