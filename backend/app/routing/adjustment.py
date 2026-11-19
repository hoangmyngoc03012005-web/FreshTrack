"""P2.3 Adjust Delivery Route (FR04, US04; Data Dictionary 5.1.5 step 4). Approved decisions (Step 11.4):

- Q1: an overloaded layout exists only as a preview result and is never saved. Confirmation re-checks BRULE01.
- Q2: per plan, one "Đề xuất gốc" version (never modified) and at most one "Đã điều chỉnh" version; a
  new adjustment replaces the previous adjusted version as a whole.
- Q3: no adjuster / adjustment time / history table (not in the Data Dictionary).
- Q4: KPI (FR07) stays on the original version.
- Q5: a vehicle may be left without stores (it then has no route); a route with no stores is never stored.
- Q6: no separate undo; submitting the original layout again restores it as the adjusted version.
- Q7: route-adjustment notifications to drivers are not part of FR04 (a confirmed plan cannot be adjusted).

An adjustment is the full layout of the plan (every store, by vehicle, in delivery order). Distances and
times are recomputed from the plan's own snapshot with the BRULE02 rules used by the optimiser.
"""
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.routing.metrics import road_km, route_minutes
from app.routing.models import Route, RoutePlan, RouteStop, RouteVersion


class AdjustmentInvalid(Exception):
    """The layout breaks a rule (HTTP 422). `problems` holds the reasons shown to the coordinator."""

    def __init__(self, problems: list[str]):
        super().__init__(" ".join(problems))
        self.problems = problems


class AdjustmentConflict(Exception):
    """The plan is confirmed, so it cannot be adjusted (AC 05-2, HTTP 409)."""


def original_routes(plan: RoutePlan) -> list[Route]:
    return [r for r in plan.routes if r.version is RouteVersion.ORIGINAL]


def adjusted_routes(plan: RoutePlan) -> list[Route]:
    return [r for r in plan.routes if r.version is RouteVersion.ADJUSTED]


def effective_routes(plan: RoutePlan) -> list[Route]:
    """The single version used for confirmation and display: the adjusted one if it exists, else the original."""
    return adjusted_routes(plan) or original_routes(plan)


def adjusted_route_id(plan_id: str, number: int) -> str:
    return f"{plan_id}-DC{number:02d}"


def _kg(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", ".") + " kg"


def build(plan: RoutePlan, layout: list[tuple[str, list[str]]]) -> list[Route]:
    """Validate a layout [(vehicle code, [store codes in order])] and return unsaved adjusted routes.

    Structural problems (unknown or repeated vehicle or store, store left out) raise AdjustmentInvalid.
    Overload is NOT raised here: the preview must still show it (see `overloads`).
    """
    capacities = {v.vehicle_code: v.capacity_kg for v in plan.vehicles}
    snapshot = {s.store_code: s for r in original_routes(plan) for s in r.stops}
    problems: list[str] = []

    vehicles = [code for code, _ in layout]
    repeated_vehicles = sorted({c for c in vehicles if vehicles.count(c) > 1})
    if repeated_vehicles:
        problems.append(f"Xe được khai báo nhiều lần: {', '.join(repeated_vehicles)}.")
    unknown_vehicles = sorted({c for c in vehicles if c not in capacities})
    if unknown_vehicles:
        problems.append(f"Xe không thuộc đội xe của phương án {plan.plan_id}: {', '.join(unknown_vehicles)}.")

    stores = [code for _, codes in layout for code in codes]
    repeated = sorted({c for c in stores if stores.count(c) > 1})
    if repeated:
        problems.append(f"Cửa hàng xuất hiện nhiều lần (mỗi cửa hàng do đúng một xe phục vụ): {', '.join(repeated)}.")
    unknown = sorted({c for c in stores if c not in snapshot})
    if unknown:
        problems.append(f"Cửa hàng không thuộc phương án {plan.plan_id}: {', '.join(unknown)}.")
    missing = sorted(snapshot.keys() - set(stores))
    if missing:
        problems.append(f"Cửa hàng chưa được phân cho xe nào: {', '.join(missing)}.")
    if problems:
        raise AdjustmentInvalid(problems)

    warehouse = (plan.warehouse_latitude, plan.warehouse_longitude)
    routes = []
    used = sorted(((code, codes) for code, codes in layout if codes), key=lambda item: item[0])
    for number, (vehicle, codes) in enumerate(used, start=1):
        points = [warehouse, *[(snapshot[c].latitude, snapshot[c].longitude) for c in codes], warehouse]
        distance = sum(road_km(a, b) for a, b in zip(points, points[1:]))
        routes.append(Route(
            route_id=adjusted_route_id(plan.plan_id, number),
            plan_id=plan.plan_id,
            version=RouteVersion.ADJUSTED,
            vehicle_code=vehicle,
            load_kg=sum(snapshot[c].demand_kg for c in codes),
            distance_km=distance,
            duration_min=route_minutes(distance, len(codes)),
            stops=[
                RouteStop(sequence=i, store_code=c, latitude=snapshot[c].latitude,
                          longitude=snapshot[c].longitude, demand_kg=snapshot[c].demand_kg)
                for i, c in enumerate(codes, start=1)
            ],
        ))
    return routes


def overloads(plan: RoutePlan, routes: list[Route]) -> list[str]:
    """BRULE01 (1): one warning per route whose load exceeds its vehicle's capacity."""
    capacities = {v.vehicle_code: v.capacity_kg for v in plan.vehicles}
    return [
        f"Xe {r.vehicle_code} vượt tải: tải sử dụng {_kg(r.load_kg)} > tải trọng {_kg(capacities[r.vehicle_code])}."
        for r in routes
        if r.load_kg > capacities[r.vehicle_code] + 1e-9
    ]


def _ensure_open(plan: RoutePlan) -> None:
    if plan.confirmation is not None:
        raise AdjustmentConflict(f"Phương án {plan.plan_id} đã được chốt, không thể điều chỉnh (FR05).")


def preview(plan: RoutePlan, layout: list[tuple[str, list[str]]]) -> tuple[list[Route], list[str]]:
    """Recompute without saving. Returns the routes and the overload warnings (empty when it can be saved)."""
    _ensure_open(plan)
    routes = build(plan, layout)
    return routes, overloads(plan, routes)


def save(db: Session, plan: RoutePlan, layout: list[tuple[str, list[str]]]) -> None:
    """Replace the adjusted version with this layout. The original version is never touched."""
    _ensure_open(plan)
    routes = build(plan, layout)
    warnings = overloads(plan, routes)
    if warnings:
        raise AdjustmentInvalid(["Cảnh báo vượt tải, không lưu phiên bản điều chỉnh:", *warnings])
    for old in adjusted_routes(plan):
        plan.routes.remove(old)  # delete-orphan: removes the route and its stops
    db.flush()  # free the adjusted route ids before they are reused
    plan.routes.extend(routes)
    try:
        db.commit()
    except IntegrityError:  # confirmed in the meantime: the FR05 lock triggers refuse the change
        db.rollback()
        raise AdjustmentConflict(
            f"Phương án {plan.plan_id} vừa được chốt ở nơi khác, không thể điều chỉnh. Không có thay đổi nào được lưu."
        ) from None
    db.refresh(plan)
