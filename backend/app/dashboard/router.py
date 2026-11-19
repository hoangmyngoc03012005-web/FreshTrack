"""F6.1 Monitor Trip Status: the Dashboard (FR16, US14, TC27). Read-only.

One screen with the three groups of flow F-6.1-4 (Data Dictionary 3.2d), for the trips of one shift:
- routes and trips (F-6.1-1, D4): trip, vehicle, warehouse and ordered stops from the plan snapshot;
- current temperature (F-6.1-2, D6): the trip's latest reading by recording time, with the status
  already computed by P4.2 (Step 7);
- open alerts (F-6.1-3, D7): alerts of those trips not yet "Đã xử lý".
Everything is matched by trip code (AC 14-2), never by vehicle code alone.

Permissions: F6 "Xem" (Coordinator, Cold chain monitor, Operations manager; BRD Table 18).

Read-only by construction: all reads run in one read transaction (one consistent snapshot) that is
rolled back at the end, and nothing here writes. "Overdue" is computed from the time, exactly as
the Step 8 rule; writing escalated_at stays with the escalation check of Step 8.
No GPS (out of the MVP scope): the map shows planned routes, not vehicle positions.
"""
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select, text, tuple_
from sqlalchemy.orm import Session, selectinload

from app.alerts import service as alert_service
from app.alerts.models import Alert, AlertLevel, AlertStatus, AlertType
from app.auth.deps import require
from app.auth.permissions import Function, Level
from app.db import get_db
from app.routing.models import Route, RoutePlan, Trip
from app.routing.presenter import _stops, as_utc
from app.routing.schemas import PointOut, StopOut
from app.routing.trips import today_in_vietnam
from app.telemetry import no_data
from app.telemetry.no_data import NoDataInfo
from app.telemetry.models import TemperatureReading

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])
can_view = require(Function.F6, Level.VIEW)


class LatestReadingOut(BaseModel):
    temperature_c: float
    status: str | None
    recorded_at: str
    status_since: str | None


class DashboardTripOut(BaseModel):
    trip_code: str
    vehicle_code: str
    plan_id: str
    route_id: str
    load_kg: float
    distance_km: float
    warehouse: PointOut
    stops: list[StopOut]
    latest: LatestReadingOut | None  # None: no reading yet ("Chưa có dữ liệu")
    open_alert_count: int
    # FR12: "No Data" while the trip has an open No Data period, otherwise the latest reading's status.
    current_status: str | None = None
    no_data: NoDataInfo | None = None


class DashboardAlertOut(BaseModel):
    alert_code: str
    alert_type: str
    level: str | None
    vehicle_code: str
    trip_code: str
    temperature_c: float | None
    reading_recorded_at: str | None
    raised_at: str
    status: str
    escalated_at: str | None
    related_alert_code: str | None
    recomputed_at: str | None
    event_matches: bool
    acknowledge_deadline: str | None
    overdue: bool
    no_data: NoDataInfo | None = None  # FR12: the No Data period of a "Mất kết nối" alert


class NoDataCountsOut(BaseModel):
    """FR12, over the selected shift. Kept apart from `counts` (alert levels), whose shape is unchanged."""

    no_data_trips: int  # trips with an open No Data period
    connection_lost_open: int  # "Mất kết nối" alerts not yet "Đã xử lý"


class CountsOut(BaseModel):
    """Counted over the selected shift only, in alert records (not incidents)."""

    trips: int
    warning_open: int
    critical_open: int
    critical_overdue: int


class DashboardOut(BaseModel):
    today: str
    shift_date: str | None  # None only when no trip exists at all
    shift_dates: list[str]  # days that have trips, newest first
    generated_at: str
    counts: CountsOut
    trips: list[DashboardTripOut]
    alerts: list[DashboardAlertOut]
    other_shifts_open_alerts: int  # open alerts of trips on other days (not in the counts above)
    no_data_counts: NoDataCountsOut | None = None


def default_shift(dates: list[date], today: date) -> date | None:
    """Today if it has trips, otherwise the day with trips closest to today (the earlier one on a tie)."""
    if not dates:
        return None
    if today in dates:
        return today
    return min(dates, key=lambda d: (abs((d - today).days), d > today))


def _iso(value) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


def _begin_snapshot(db: Session) -> None:
    # pysqlite does not open a transaction for SELECTs; without one, each statement could see a
    # different state (a reading arriving between two queries). BEGIN (deferred) makes them share one.
    if db.get_bind().dialect.name == "sqlite" and not db.connection().connection.dbapi_connection.in_transaction:
        db.execute(text("BEGIN"))


@router.get("", response_model=DashboardOut, dependencies=[Depends(can_view)])
def dashboard(shift_date: date | None = None, db: Session = Depends(get_db)) -> DashboardOut:
    try:
        _begin_snapshot(db)
        return _build(db, shift_date)
    finally:
        db.rollback()  # read-only: nothing to keep


def _build(db: Session, requested: date | None) -> DashboardOut:
    now = alert_service.now_utc()
    today = today_in_vietnam()
    dates = list(db.scalars(select(Trip.shift_date).distinct().order_by(Trip.shift_date.desc())))
    shift = requested or default_shift(dates, today)

    trips = list(db.scalars(select(Trip).where(Trip.shift_date == shift).order_by(Trip.vehicle_code, Trip.trip_code))) if shift else []
    codes = [t.trip_code for t in trips]
    routes = {r.route_id: r for r in db.scalars(
        select(Route).where(Route.route_id.in_([t.route_id for t in trips])).options(selectinload(Route.stops)))}
    plans = {p.plan_id: p for p in db.scalars(select(RoutePlan).where(RoutePlan.plan_id.in_({t.plan_id for t in trips})))}

    # Latest reading of each trip by recording time (one grouped query, then one fetch).
    last_times = select(TemperatureReading.trip_code, func.max(TemperatureReading.recorded_at).label("last")) \
        .where(TemperatureReading.trip_code.in_(codes)).group_by(TemperatureReading.trip_code).subquery()
    latest = {r.trip_code: r for r in db.scalars(select(TemperatureReading).join(
        last_times,
        (TemperatureReading.trip_code == last_times.c.trip_code) & (TemperatureReading.recorded_at == last_times.c.last),
    ))}

    open_ = Alert.status != AlertStatus.RESOLVED.value
    alerts = list(db.scalars(select(Alert).where(open_, Alert.trip_code.in_(codes))
                             .order_by(Alert.raised_at.desc(), Alert.alert_code.desc())))
    other_open = db.scalar(select(func.count()).select_from(Alert).where(open_, Alert.trip_code.not_in(codes))) or 0
    # Triggering readings, to tell whether each alert's status change still exists (recomputed_at).
    keys = [(a.vehicle_code, a.reading_recorded_at) for a in alerts if a.reading_recorded_at is not None]
    triggers = {
        (r.vehicle_code, as_utc(r.recorded_at)): r
        for r in (db.scalars(select(TemperatureReading).where(
            tuple_(TemperatureReading.vehicle_code, TemperatureReading.recorded_at).in_(keys))) if keys else [])
    }

    def matches(alert: Alert) -> bool:
        if alert.reading_recorded_at is None:
            return True
        return alert_service.event_matches(alert, triggers.get((alert.vehicle_code, as_utc(alert.reading_recorded_at))))

    open_periods = no_data.open_periods(db, codes)
    alert_periods = no_data.periods_by_alert(db, [a.alert_code for a in alerts if a.alert_type == AlertType.CONNECTION_LOST.value])

    alert_out = [
        DashboardAlertOut(
            alert_code=a.alert_code, alert_type=a.alert_type, level=a.level, vehicle_code=a.vehicle_code,
            trip_code=a.trip_code, temperature_c=a.temperature_c, reading_recorded_at=_iso(a.reading_recorded_at),
            raised_at=_iso(a.raised_at), status=a.status, escalated_at=_iso(a.escalated_at),
            related_alert_code=a.related_alert_code, recomputed_at=_iso(a.recomputed_at), event_matches=matches(a),
            acknowledge_deadline=_iso(as_utc(a.raised_at) + alert_service.ESCALATION_AFTER) if a.level == AlertLevel.CRITICAL.value else None,
            overdue=alert_service.overdue(a, now),
            no_data=no_data.info(db, alert_periods.get(a.alert_code)),
        )
        for a in alerts
    ]
    per_trip: dict[str, int] = {}
    for a in alerts:
        per_trip[a.trip_code] = per_trip.get(a.trip_code, 0) + 1

    trip_out = []
    for trip in trips:
        route, plan, reading = routes[trip.route_id], plans[trip.plan_id], latest.get(trip.trip_code)
        trip_out.append(DashboardTripOut(
            trip_code=trip.trip_code, vehicle_code=trip.vehicle_code, plan_id=trip.plan_id, route_id=trip.route_id,
            load_kg=route.load_kg, distance_km=route.distance_km,
            warehouse=PointOut(code=plan.warehouse_code, latitude=plan.warehouse_latitude, longitude=plan.warehouse_longitude),
            stops=_stops(route),
            latest=LatestReadingOut(
                temperature_c=reading.temperature_c, status=reading.temperature_status,
                recorded_at=_iso(reading.recorded_at), status_since=_iso(reading.status_since),
            ) if reading else None,
            open_alert_count=per_trip.get(trip.trip_code, 0),
            current_status=no_data.current_status(reading.temperature_status if reading else None, open_periods.get(trip.trip_code)),
            no_data=no_data.info(db, open_periods.get(trip.trip_code)),
        ))

    return DashboardOut(
        today=today.isoformat(),
        shift_date=shift.isoformat() if shift else None,
        shift_dates=[d.isoformat() for d in dates],
        generated_at=now.isoformat(),
        counts=CountsOut(
            trips=len(trips),
            warning_open=sum(a.level == AlertLevel.WARNING.value for a in alerts),
            critical_open=sum(a.level == AlertLevel.CRITICAL.value for a in alerts),
            critical_overdue=sum(o.overdue for o in alert_out),
        ),
        trips=trip_out,
        alerts=alert_out,
        other_shifts_open_alerts=other_open,
        no_data_counts=NoDataCountsOut(
            no_data_trips=len(open_periods),
            connection_lost_open=sum(a.alert_type == AlertType.CONNECTION_LOST.value for a in alerts),
        ),
    )



