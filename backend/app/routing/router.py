"""F2.1 Optimize Delivery Route (FR02), F2.2 Calculate Route Distance and Time (FR03),
F2.3 Adjust Delivery Route (FR04) and F2.5 Confirm Delivery Trip (FR05)."""
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import require
from app.auth.models import User
from app.auth.permissions import Function, Level
from app.db import get_db
from app.routing import adjustment, trips
from app.auth.permissions import Role
from app.routing.models import Route, RoutePlan, RouteVersion, Trip, TripDriver
from app.routing.presenter import plan_out, route_out, trip_out
from app.routing.schemas import (
    AdjustmentIn,
    AdjustmentPreviewOut,
    AssignDriverIn,
    ConfirmIn,
    DriverOptionOut,
    LatestPlanOut,
    PlanOut,
    PlanVersionsOut,
    ReadinessOut,
    TripOut,
    VersionOut,
)
from app.routing.service import PlanningError, create_plan

router = APIRouter(prefix="/api/routing", tags=["routing"])
trips_router = APIRouter(prefix="/api/trips", tags=["trips"])

# Proposed plans and trips are for planning roles. A driver's "Xem chuyến của mình" (FR17) is served by
# the separate /api/driver routes, which only return the trips assigned to that driver.
can_view = require(Function.F2, Level.VIEW, Level.EDIT)
can_optimise = require(Function.F2, Level.EDIT)


def latest(db: Session) -> RoutePlan | None:
    return db.scalar(select(RoutePlan).order_by(RoutePlan.plan_id.desc()).limit(1))


def _plan_or_404(db: Session, plan_id: str) -> RoutePlan:
    plan = db.get(RoutePlan, plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy phương án tuyến.")
    return plan


@router.post("/plans", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def optimise(db: Session = Depends(get_db), user: User = Depends(can_optimise)) -> PlanOut:
    try:
        plan = create_plan(db, user.user_id)
    except PlanningError as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Không thể tạo phương án hợp lệ. " + " ".join(error.problems),
        ) from None
    return plan_out(db, plan)


@router.get("/plans/latest", response_model=LatestPlanOut, dependencies=[Depends(can_view)])
def latest_plan(db: Session = Depends(get_db)) -> LatestPlanOut:
    plan = latest(db)
    return LatestPlanOut(plan=plan_out(db, plan) if plan else None)


@router.get("/plans/{plan_id}/readiness", response_model=ReadinessOut, dependencies=[Depends(can_optimise)])
def readiness(plan_id: str, shift_date: date | None = None, db: Session = Depends(get_db)) -> ReadinessOut:
    plan = _plan_or_404(db, plan_id)
    day = shift_date or trips.today_in_vietnam()
    conflicts, problems = trips.check(db, plan, day)
    return ReadinessOut(shift_date=day, ready=not conflicts and not problems, conflicts=conflicts, problems=problems)


@router.post("/plans/{plan_id}/confirm", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def confirm_plan(plan_id: str, body: ConfirmIn, db: Session = Depends(get_db), user: User = Depends(can_optimise)) -> PlanOut:
    plan = _plan_or_404(db, plan_id)
    try:
        trips.confirm(db, plan, body.shift_date, user.user_id)
    except trips.ConfirmationConflict as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    except trips.ConfirmationInvalid as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    return plan_out(db, plan)


# --- P2.3 Adjust Delivery Route (FR04, Step 11.4) ------------------------------------------------


def _layout(body: AdjustmentIn) -> list[tuple[str, list[str]]]:
    return [(r.vehicle_code, list(r.stops)) for r in body.routes]


def _version_out(plan: RoutePlan, version: RouteVersion, routes: list[Route]) -> VersionOut:
    capacities = {v.vehicle_code: v.capacity_kg for v in plan.vehicles}
    used = {r.vehicle_code for r in routes}
    return VersionOut(
        version=version.value,
        routes=[route_out(r, capacities) for r in routes],
        unused_vehicles=[code for code in capacities if code not in used],
        total_distance_km=sum(r.distance_km for r in routes),
        longest_duration_min=max((r.duration_min for r in routes), default=0.0),
        total_load_kg=sum(r.load_kg for r in routes),
    )


def _adjustment_error(error: Exception) -> HTTPException:
    if isinstance(error, adjustment.AdjustmentConflict):
        return HTTPException(status.HTTP_409_CONFLICT, str(error))
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error))


@router.post("/plans/{plan_id}/adjustment/preview", response_model=AdjustmentPreviewOut)
def preview_adjustment(plan_id: str, body: AdjustmentIn, db: Session = Depends(get_db),
                       _: User = Depends(can_optimise)) -> AdjustmentPreviewOut:
    """Recompute load, distance and time of a layout without saving it (decision Q1: an overload stays here)."""
    plan = _plan_or_404(db, plan_id)
    try:
        routes, overloads = adjustment.preview(plan, _layout(body))
    except (adjustment.AdjustmentInvalid, adjustment.AdjustmentConflict) as error:
        raise _adjustment_error(error) from None
    view = _version_out(plan, RouteVersion.ADJUSTED, routes)
    return AdjustmentPreviewOut(**view.model_dump(), plan_id=plan.plan_id, overloads=overloads, can_save=not overloads)


@router.put("/plans/{plan_id}/adjustment", response_model=PlanOut)
def save_adjustment(plan_id: str, body: AdjustmentIn, db: Session = Depends(get_db),
                    _: User = Depends(can_optimise)) -> PlanOut:
    """Save the layout as the plan's "Đã điều chỉnh" version (replacing any earlier one). Overload: 422."""
    plan = _plan_or_404(db, plan_id)
    try:
        adjustment.save(db, plan, _layout(body))
    except (adjustment.AdjustmentInvalid, adjustment.AdjustmentConflict) as error:
        raise _adjustment_error(error) from None
    return plan_out(db, plan)


@router.get("/plans/{plan_id}/versions", response_model=PlanVersionsOut, dependencies=[Depends(can_view)])
def plan_versions(plan_id: str, db: Session = Depends(get_db)) -> PlanVersionsOut:
    """AC 04-3 / TC10: the original proposal and the adjusted version, for comparison."""
    plan = _plan_or_404(db, plan_id)
    adjusted = adjustment.adjusted_routes(plan)
    return PlanVersionsOut(
        plan_id=plan.plan_id,
        confirmed=plan.confirmation is not None,
        effective=(RouteVersion.ADJUSTED if adjusted else RouteVersion.ORIGINAL).value,
        original=_version_out(plan, RouteVersion.ORIGINAL, adjustment.original_routes(plan)),
        adjusted=_version_out(plan, RouteVersion.ADJUSTED, adjusted) if adjusted else None,
    )


@trips_router.get("", response_model=list[TripOut], dependencies=[Depends(can_view)])
def list_trips(shift_date: date | None = None, db: Session = Depends(get_db)) -> list[TripOut]:
    query = select(Trip).order_by(Trip.shift_date.desc(), Trip.vehicle_code)
    if shift_date:
        query = query.where(Trip.shift_date == shift_date)
    return [trip_out(db, trip) for trip in db.scalars(query)]


# --- P2.6 Assign the trip to a driver (FR17, Step 11.3) ------------------------------------------


@trips_router.get("/drivers", response_model=list[DriverOptionOut], dependencies=[Depends(can_optimise)])
def driver_options(db: Session = Depends(get_db)) -> list[DriverOptionOut]:
    """Accounts with the Tài xế role (D8), for the Coordinator's assignment."""
    users = db.scalars(select(User).where(User.role == Role.DRIVER).order_by(User.user_id))
    return [DriverOptionOut(user_id=u.user_id, display_name=u.display_name) for u in users]


@trips_router.put("/{trip_code}/driver", response_model=TripOut, status_code=status.HTTP_201_CREATED)
def assign_driver(trip_code: str, body: AssignDriverIn, user: User = Depends(can_optimise), db: Session = Depends(get_db)) -> TripOut:
    """P2.6: check the confirmed trip (D4) and the driver account (D8), then record the assignment."""
    trip = db.get(Trip, trip_code)
    if trip is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy chuyến.")
    driver = db.get(User, body.driver_user_id)
    if driver is None or driver.role != Role.DRIVER:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Tài khoản được chọn không có vai trò Tài xế.")
    if db.get(TripDriver, trip_code) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Chuyến {trip_code} đã được giao cho tài xế; việc đổi tài xế chưa được đặc tả.")
    db.add(TripDriver(trip_code=trip_code, driver_user_id=driver.user_id, assigned_by=user.user_id,
                      assigned_at=datetime.now(UTC)))
    try:
        db.commit()
    except IntegrityError:  # assigned by someone else at the same moment
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Chuyến {trip_code} đã được giao cho tài xế; việc đổi tài xế chưa được đặc tả.") from None
    return trip_out(db, trip)
