"""Builds API views of a stored plan from its own snapshot, never from current D1-D3 data."""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.config import settings
from app.routing.cvrp import BALANCE_METRES_PER_MINUTE
from app.routing.metrics import AVERAGE_SPEED_KMH, ROAD_FACTOR, SERVICE_MINUTES_PER_STORE, travel_minutes
from app.routing.adjustment import effective_routes, original_routes
from app.routing.models import Route, RoutePlan, RouteVersion, Trip, TripDriver, TripProgress, TripProgressStatus, TripStatus
from app.routing.schemas import (
    ConfirmationOut,
    MethodOut,
    PlanOut,
    PointOut,
    RouteOut,
    StopOut,
    TripDriverOut,
    TripOut,
    TripRefOut,
)


def as_utc(value: datetime) -> datetime:
    # SQLite drops the time zone; values are always written in UTC, so mark them as UTC again.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _display_name(db: Session, user_id: str) -> str:
    user = db.get(User, user_id)
    return user.display_name if user else user_id


def _stops(route: Route) -> list[StopOut]:
    return [
        StopOut(sequence=s.sequence, code=s.store_code, latitude=s.latitude, longitude=s.longitude, demand_kg=s.demand_kg)
        for s in route.stops
    ]


def route_out(route: Route, capacities: dict[str, float], trips: dict[str, Trip] | None = None) -> RouteOut:
    trip = (trips or {}).get(route.route_id)
    return RouteOut(
        route_id=route.route_id,
        version=route.version.value,
        vehicle_code=route.vehicle_code,
        capacity_kg=capacities[route.vehicle_code],
        load_kg=route.load_kg,
        distance_km=route.distance_km,
        travel_min=travel_minutes(route.distance_km),
        duration_min=route.duration_min,
        stops=_stops(route),
        status=(trip.status if trip else TripStatus.NOT_CONFIRMED).value,
        trip_code=trip.trip_code if trip else None,
    )


def plan_out(db: Session, plan: RoutePlan, version: RouteVersion | None = None) -> PlanOut:
    """`version=None` shows the effective version (FR04: adjusted if any, else original), the one confirmed
    into trips. `RouteVersion.ORIGINAL` shows the original proposal, used by the KPI views (FR07, decision Q4)."""
    capacities = {v.vehicle_code: v.capacity_kg for v in plan.vehicles}
    trips = {t.route_id: t for t in db.scalars(select(Trip).where(Trip.plan_id == plan.plan_id).order_by(Trip.vehicle_code))}
    shown = original_routes(plan) if version is RouteVersion.ORIGINAL else effective_routes(plan)
    routes = [route_out(route, capacities, trips) for route in shown]
    used = {route.vehicle_code for route in routes}
    confirmation = plan.confirmation
    return PlanOut(
        plan_id=plan.plan_id,
        created_at=as_utc(plan.created_at),
        created_by=_display_name(db, plan.created_by),
        solver_seconds=plan.solver_seconds,
        warehouse=PointOut(code=plan.warehouse_code, latitude=plan.warehouse_latitude, longitude=plan.warehouse_longitude),
        routes=routes,
        unused_vehicles=[code for code in capacities if code not in used],
        total_distance_km=sum(r.distance_km for r in routes),
        longest_duration_min=max((r.duration_min for r in routes), default=0.0),
        total_load_kg=sum(r.load_kg for r in routes),
        adjusted=any(r.version == RouteVersion.ADJUSTED.value for r in routes),
        method=MethodOut(
            road_factor=ROAD_FACTOR,
            average_speed_kmh=AVERAGE_SPEED_KMH,
            service_minutes_per_store=SERVICE_MINUTES_PER_STORE,
            balance_metres_per_minute=BALANCE_METRES_PER_MINUTE,
            time_limit_seconds=settings.solver_time_limit_seconds,
        ),
        confirmation=ConfirmationOut(
            shift_date=confirmation.shift_date,
            confirmed_at=as_utc(confirmation.confirmed_at),
            confirmed_by=_display_name(db, confirmation.confirmed_by),
            trips=[TripRefOut(trip_code=t.trip_code, route_id=t.route_id, vehicle_code=t.vehicle_code, status=t.status.value) for t in trips.values()],
        ) if confirmation else None,
    )


def _driver(db: Session, trip_code: str) -> TripDriverOut | None:
    assignment = db.get(TripDriver, trip_code)
    if assignment is None:
        return None
    return TripDriverOut(user_id=assignment.driver_user_id, display_name=_display_name(db, assignment.driver_user_id),
                         assigned_at=as_utc(assignment.assigned_at), assigned_by=_display_name(db, assignment.assigned_by))


def progress_status(progress: TripProgress | None) -> TripProgressStatus:
    if progress is None:
        return TripProgressStatus.NOT_STARTED
    return TripProgressStatus.COMPLETED if progress.completed_at is not None else TripProgressStatus.IN_PROGRESS


def trip_out(db: Session, trip: Trip) -> TripOut:
    progress = db.get(TripProgress, trip.trip_code)
    route = db.get(Route, trip.route_id)
    plan = db.get(RoutePlan, trip.plan_id)
    capacities = {v.vehicle_code: v.capacity_kg for v in plan.vehicles}
    return TripOut(
        trip_code=trip.trip_code,
        status=trip.status.value,
        shift_date=trip.shift_date,
        plan_id=trip.plan_id,
        route_id=trip.route_id,
        vehicle_code=trip.vehicle_code,
        capacity_kg=capacities[trip.vehicle_code],
        load_kg=route.load_kg,
        distance_km=route.distance_km,
        duration_min=route.duration_min,
        warehouse=PointOut(code=plan.warehouse_code, latitude=plan.warehouse_latitude, longitude=plan.warehouse_longitude),
        stops=_stops(route),
        confirmed_at=as_utc(plan.confirmation.confirmed_at),
        confirmed_by=_display_name(db, plan.confirmation.confirmed_by),
        driver=_driver(db, trip.trip_code),
        progress=progress_status(progress).value,
        started_at=as_utc(progress.started_at) if progress else None,
        completed_at=as_utc(progress.completed_at) if progress and progress.completed_at else None,
    )
