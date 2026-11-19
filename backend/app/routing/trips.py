"""P2.5 Confirm Delivery Trip (FR05), Data Dictionary 5.1.5 step 5.

A plan is confirmed as a whole: every route that uses a vehicle becomes one trip with its own
code, bound to exactly one vehicle. Everything happens in one transaction, so a failure leaves
no confirmation and no trip behind.

"Ca" (BRULE01 (4)) is not defined in the documents. Demo assumption: a shift is one delivery day,
chosen by the coordinator when confirming, defaulting to today in Vietnam time.
"""
import math
from datetime import UTC, date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.distribution.models import Store, StoreDemand, Vehicle, Warehouse
from app.routing.adjustment import effective_routes, original_routes
from app.routing.models import PlanConfirmation, RoutePlan, Trip, TripStatus

VIETNAM = timezone(timedelta(hours=7))


class ConfirmationConflict(Exception):
    """Already confirmed, or a vehicle already has a trip in that shift (HTTP 409)."""


class ConfirmationInvalid(Exception):
    """The plan cannot be confirmed as it stands (HTTP 422)."""


def today_in_vietnam() -> date:
    return datetime.now(VIETNAM).date()


def trip_code(shift_date: date, vehicle_code: str) -> str:
    return f"CX{shift_date:%Y%m%d}-{vehicle_code}"


def _differs(a: float | None, b: float | None) -> bool:
    return a is None or b is None or not math.isclose(a, b, rel_tol=0, abs_tol=1e-9)


def stale_data(db: Session, plan: RoutePlan) -> list[str]:
    """Differences between the plan's snapshot and current D1-D3 data."""
    problems = []
    warehouse = db.scalar(select(Warehouse))
    if warehouse is None or warehouse.warehouse_code != plan.warehouse_code or _differs(
        warehouse.latitude, plan.warehouse_latitude
    ) or _differs(warehouse.longitude, plan.warehouse_longitude):
        problems.append("Kho trung tâm đã thay đổi.")

    planned = {s.store_code: s for r in original_routes(plan) for s in r.stops}  # the plan's snapshot
    stores = {s.store_code: s for s in db.scalars(select(Store))}
    demands = {d.store_code: d.demand_kg for d in db.scalars(select(StoreDemand))}
    added, removed = sorted(stores.keys() - planned.keys()), sorted(planned.keys() - stores.keys())
    if added:
        problems.append(f"Có cửa hàng mới chưa nằm trong phương án: {', '.join(added)}.")
    if removed:
        problems.append(f"Cửa hàng không còn trong dữ liệu: {', '.join(removed)}.")
    moved = [c for c in sorted(planned.keys() & stores.keys())
             if _differs(planned[c].latitude, stores[c].latitude) or _differs(planned[c].longitude, stores[c].longitude)]
    if moved:
        problems.append(f"Tọa độ đã thay đổi: {', '.join(moved)}.")
    changed = [c for c in sorted(planned.keys() & stores.keys()) if _differs(planned[c].demand_kg, demands.get(c))]
    if changed:
        problems.append(f"Nhu cầu đã thay đổi: {', '.join(changed)}.")

    fleet = {v.vehicle_code: v.capacity_kg for v in plan.vehicles}
    current = {v.vehicle_code: v.capacity_kg for v in db.scalars(select(Vehicle))}
    new_vehicles = sorted(current.keys() - fleet.keys())
    if new_vehicles:
        problems.append(f"Có phương tiện mới chưa được xét trong phương án: {', '.join(new_vehicles)}.")
    resized = [c for c in sorted(fleet.keys() & current.keys()) if _differs(fleet[c], current[c])]
    if resized:
        problems.append(f"Tải trọng đã thay đổi: {', '.join(resized)}.")
    return problems


def _route_problems(plan: RoutePlan) -> list[str]:
    """Re-check BRULE01 (1)-(3) on the effective routes (adjusted if any, FR04) before they become official."""
    problems = []
    routes = effective_routes(plan)
    if not routes:
        problems.append("Phương án không có tuyến nào.")
    capacities = {v.vehicle_code: v.capacity_kg for v in plan.vehicles}
    seen: set[str] = set()
    for route in routes:
        codes = [s.store_code for s in route.stops]
        if not codes:
            problems.append(f"Tuyến {route.route_id} không có cửa hàng.")
        if seen & set(codes):
            problems.append(f"Cửa hàng xuất hiện ở nhiều tuyến: {', '.join(sorted(seen & set(codes)))}.")
        seen |= set(codes)
        if sum(s.demand_kg for s in route.stops) > capacities.get(route.vehicle_code, 0) + 1e-9:
            problems.append(f"Tuyến {route.route_id} vượt tải trọng xe {route.vehicle_code}.")
    unserved = sorted({s.store_code for r in original_routes(plan) for s in r.stops} - seen)
    if unserved:  # BRULE01 (2): every store of the plan is served (only an adjusted version could miss one)
        problems.append(f"Cửa hàng chưa được phân cho xe nào: {', '.join(unserved)}.")
    return problems


def check(db: Session, plan: RoutePlan, shift_date: date) -> tuple[list[str], list[str]]:
    """Return (conflicts, problems). Both empty means the plan can be confirmed."""
    conflicts, problems = [], []
    if plan.confirmation is not None:
        conflicts.append(f"Phương án {plan.plan_id} đã được chốt cho ngày {plan.confirmation.shift_date:%d/%m/%Y}.")
        return conflicts, problems
    used = [r.vehicle_code for r in effective_routes(plan)]
    busy = list(db.scalars(
        select(Trip.vehicle_code).where(Trip.shift_date == shift_date, Trip.vehicle_code.in_(used)).order_by(Trip.vehicle_code)
    ))
    if busy:
        conflicts.append(f"Xe đã có chuyến trong ca ngày {shift_date:%d/%m/%Y}: {', '.join(busy)} (mỗi xe tối đa 1 chuyến/ca).")
    if shift_date < today_in_vietnam():
        problems.append(f"Ngày giao hàng {shift_date:%d/%m/%Y} đã qua.")
    problems += _route_problems(plan)
    stale = stale_data(db, plan)
    if stale:
        problems.append("Dữ liệu phân phối đã thay đổi sau khi lập phương án, cần tối ưu lại tuyến: " + " ".join(stale))
    return conflicts, problems


def confirm(db: Session, plan: RoutePlan, shift_date: date, user_id: str) -> list[Trip]:
    conflicts, problems = check(db, plan, shift_date)
    if conflicts:
        raise ConfirmationConflict(" ".join(conflicts))
    if problems:
        raise ConfirmationInvalid(" ".join(problems))
    db.add(PlanConfirmation(plan_id=plan.plan_id, shift_date=shift_date, confirmed_at=datetime.now(UTC), confirmed_by=user_id))
    trips = [
        Trip(
            trip_code=trip_code(shift_date, route.vehicle_code),
            plan_id=plan.plan_id,
            route_id=route.route_id,
            vehicle_code=route.vehicle_code,
            shift_date=shift_date,
            status=TripStatus.CONFIRMED,
        )
        for route in effective_routes(plan)
        if route.stops
    ]
    db.add_all(trips)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConfirmationConflict(
            "Không thể chốt vì dữ liệu vừa thay đổi (có thể đã được chốt ở nơi khác). Không có thay đổi nào được lưu."
        ) from None
    db.refresh(plan)
    return trips
