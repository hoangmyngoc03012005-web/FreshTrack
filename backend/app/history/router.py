"""F6.2 Review Trip History (FR14, US13, TC26). Read-only.

Search the stored temperature history (D6) and alert history (D7) by vehicle, trip and time range
(flow F-6.2-1: (Mã xe) + (Mã chuyến) + (Thời điểm bắt đầu + Thời điểm kết thúc), all optional).

Rules of the search:
- Time range is half-open [from, to): a record exactly at `from` is included, one exactly at `to` is
  not, so consecutive ranges never lose or double-count a record. Times must carry a time zone (the
  screen sends Vietnam time, +07:00); they are compared in UTC, as stored.
- Temperature records are filtered on their recording time; alerts on Thời điểm phát sinh (raised_at),
  the time D7 keeps for them (flow F-6.2-3).
- Order is stable: temperature by (recording time, vehicle) - the D6 primary key, so no two records
  tie; alerts by (raised_at, alert code).
- The chart series is the same filter as the table, for ONE trip (a line never joins two trips).
- Trips are not marked "finished" in the MVP, so every stored record can be searched, including today's
  (AC 13-1 says "sau khi chuyến kết thúc"; searching earlier is allowed and covers that case).
Permissions: F6 "Xem" (Coordinator, Cold chain monitor, Operations manager; BRD Table 18).
Nothing here writes: reads run in one read transaction that is rolled back.
"""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select, text, tuple_
from sqlalchemy.orm import Session

from app.alerts import service as alert_service
from app.alerts.models import Alert
from app.auth.deps import require
from app.auth.models import User
from app.auth.permissions import Function, Level
from app.db import get_db
from app.distribution.models import Vehicle
from app.routing.models import Trip
from app.routing.presenter import as_utc
from app.telemetry import no_data
from app.telemetry.no_data import NoDataInfo
from app.telemetry.models import TemperatureReading

router = APIRouter(prefix="/api/history", tags=["history"])
can_view = require(Function.F6, Level.VIEW)
MAX_PAGE_SIZE = 200
MAX_CHART_POINTS = 10_000


class TripOption(BaseModel):
    trip_code: str
    vehicle_code: str
    shift_date: str


class OptionsOut(BaseModel):
    vehicles: list[str]
    trips: list[TripOption]


class ReadingRow(BaseModel):
    vehicle_code: str
    trip_code: str
    recorded_at: str
    temperature_c: float
    status: str | None
    status_since: str | None


class ReadingPage(BaseModel):
    total: int
    page: int
    page_size: int
    pages: int
    items: list[ReadingRow]


class SeriesOut(BaseModel):
    trip_code: str
    total: int
    items: list[ReadingRow]


class AlertRow(BaseModel):
    alert_code: str
    alert_type: str
    level: str | None
    vehicle_code: str
    trip_code: str
    temperature_c: float | None
    reading_recorded_at: str | None
    raised_at: str
    status: str
    acknowledged_by_name: str | None
    acknowledged_at: str | None
    handled_by_name: str | None
    handled_at: str | None
    action_taken: str | None
    handling_note: str | None
    escalated_at: str | None
    related_alert_code: str | None
    recomputed_at: str | None
    event_matches: bool
    no_data: NoDataInfo | None = None  # FR12: the No Data period of a "Mất kết nối" alert


class AlertPage(BaseModel):
    total: int
    page: int
    page_size: int
    pages: int
    items: list[AlertRow]


def _iso(value) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


def _instant(value: datetime | None, name: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Tham số {name} phải có múi giờ, ví dụ 2026-11-13T08:00:00+07:00.")
    return value.astimezone(UTC)


class Filters:
    """Shared, validated filter parameters."""

    def __init__(
        self,
        vehicle_code: str | None = Query(None, max_length=20),
        trip_code: str | None = Query(None, max_length=30),
        from_: datetime | None = Query(None, alias="from", description="Từ (bao gồm), có múi giờ"),
        to: datetime | None = Query(None, description="Đến trước (không bao gồm), có múi giờ"),
    ):
        self.vehicle_code = vehicle_code or None
        self.trip_code = trip_code or None
        self.start = _instant(from_, "from")
        self.end = _instant(to, "to")
        if self.end and self.end > datetime.now(UTC):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "Thời điểm “Đến trước” không được vượt quá thời điểm hiện tại.")
        if self.start and self.end and self.start >= self.end:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Khoảng thời gian không hợp lệ: thời điểm bắt đầu phải trước thời điểm kết thúc.")

    def readings(self, query):
        if self.vehicle_code:
            query = query.where(TemperatureReading.vehicle_code == self.vehicle_code)
        if self.trip_code:
            query = query.where(TemperatureReading.trip_code == self.trip_code)
        if self.start:
            query = query.where(TemperatureReading.recorded_at >= self.start)
        if self.end:
            query = query.where(TemperatureReading.recorded_at < self.end)
        return query

    def alerts(self, query):
        if self.vehicle_code:
            query = query.where(Alert.vehicle_code == self.vehicle_code)
        if self.trip_code:
            query = query.where(Alert.trip_code == self.trip_code)
        if self.start:
            query = query.where(Alert.raised_at >= self.start)
        if self.end:
            query = query.where(Alert.raised_at < self.end)
        return query


def _page_params(page: int = Query(1, ge=1, le=100_000), page_size: int = Query(MAX_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)) -> tuple[int, int]:
    return page, page_size


def _snapshot(db: Session) -> None:
    # One read transaction, so the count and the page come from the same state (pysqlite does not open
    # a transaction for SELECTs by itself). Rolled back at the end of the request.
    if db.get_bind().dialect.name == "sqlite" and not db.connection().connection.dbapi_connection.in_transaction:
        db.execute(text("BEGIN"))


def _row(r: TemperatureReading) -> ReadingRow:
    return ReadingRow(vehicle_code=r.vehicle_code, trip_code=r.trip_code, recorded_at=_iso(r.recorded_at),
                      temperature_c=r.temperature_c, status=r.temperature_status, status_since=_iso(r.status_since))


def _pages(total: int, size: int) -> int:
    return max(1, -(-total // size))


@router.get("/options", response_model=OptionsOut, dependencies=[Depends(can_view)])
def options(db: Session = Depends(get_db)) -> OptionsOut:
    try:
        _snapshot(db)
        vehicles = list(db.scalars(select(Vehicle.vehicle_code).order_by(Vehicle.vehicle_code)))
        trips = [TripOption(trip_code=t.trip_code, vehicle_code=t.vehicle_code, shift_date=t.shift_date.isoformat())
                 for t in db.scalars(select(Trip).order_by(Trip.shift_date.desc(), Trip.vehicle_code))]
        return OptionsOut(vehicles=vehicles, trips=trips)
    finally:
        db.rollback()


@router.get("/readings", response_model=ReadingPage, dependencies=[Depends(can_view)])
def readings(filters: Filters = Depends(), paging: tuple[int, int] = Depends(_page_params), db: Session = Depends(get_db)) -> ReadingPage:
    page, size = paging
    try:
        _snapshot(db)
        total = db.scalar(filters.readings(select(func.count()).select_from(TemperatureReading))) or 0
        rows = db.scalars(filters.readings(select(TemperatureReading))
                          .order_by(TemperatureReading.recorded_at, TemperatureReading.vehicle_code)
                          .offset((page - 1) * size).limit(size))
        return ReadingPage(total=total, page=page, page_size=size, pages=_pages(total, size), items=[_row(r) for r in rows])
    finally:
        db.rollback()


@router.get("/series", response_model=SeriesOut, dependencies=[Depends(can_view)])
def series(filters: Filters = Depends(), db: Session = Depends(get_db)) -> SeriesOut:
    """Every record of the filter for one trip, for the chart (same records as the table's pages)."""
    if not filters.trip_code:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Biểu đồ cần chọn một chuyến (không nối dữ liệu của nhiều chuyến).")
    try:
        _snapshot(db)
        total = db.scalar(filters.readings(select(func.count()).select_from(TemperatureReading))) or 0
        if total > MAX_CHART_POINTS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                f"Khoảng lọc có {total} bản ghi, vượt giới hạn biểu đồ {MAX_CHART_POINTS}. Hãy thu hẹp khoảng thời gian.")
        rows = db.scalars(filters.readings(select(TemperatureReading))
                          .order_by(TemperatureReading.recorded_at, TemperatureReading.vehicle_code))
        items = [_row(r) for r in rows]
        return SeriesOut(trip_code=filters.trip_code, total=total, items=items)
    finally:
        db.rollback()


@router.get("/alerts", response_model=AlertPage, dependencies=[Depends(can_view)])
def alerts(filters: Filters = Depends(), paging: tuple[int, int] = Depends(_page_params), db: Session = Depends(get_db)) -> AlertPage:
    page, size = paging
    try:
        _snapshot(db)
        total = db.scalar(filters.alerts(select(func.count()).select_from(Alert))) or 0
        rows = list(db.scalars(filters.alerts(select(Alert)).order_by(Alert.raised_at, Alert.alert_code)
                               .offset((page - 1) * size).limit(size)))
        users = {u.user_id: u.display_name for u in db.scalars(select(User).where(
            User.user_id.in_({a.acknowledged_by for a in rows} | {a.handled_by for a in rows})))}
        keys = [(a.vehicle_code, a.reading_recorded_at) for a in rows if a.reading_recorded_at is not None]
        triggers = {
            (r.vehicle_code, as_utc(r.recorded_at)): r
            for r in (db.scalars(select(TemperatureReading).where(
                tuple_(TemperatureReading.vehicle_code, TemperatureReading.recorded_at).in_(keys))) if keys else [])
        }

        def matches(a: Alert) -> bool:
            if a.reading_recorded_at is None:
                return True
            return alert_service.event_matches(a, triggers.get((a.vehicle_code, as_utc(a.reading_recorded_at))))

        periods = no_data.periods_by_alert(db, [a.alert_code for a in rows])

        items = [
            AlertRow(
                alert_code=a.alert_code, alert_type=a.alert_type, level=a.level, vehicle_code=a.vehicle_code,
                trip_code=a.trip_code, temperature_c=a.temperature_c, reading_recorded_at=_iso(a.reading_recorded_at),
                raised_at=_iso(a.raised_at), status=a.status,
                acknowledged_by_name=users.get(a.acknowledged_by), acknowledged_at=_iso(a.acknowledged_at),
                handled_by_name=users.get(a.handled_by), handled_at=_iso(a.handled_at),
                action_taken=a.action_taken, handling_note=a.handling_note, escalated_at=_iso(a.escalated_at),
                related_alert_code=a.related_alert_code, recomputed_at=_iso(a.recomputed_at), event_matches=matches(a),
                no_data=no_data.info(db, periods.get(a.alert_code)),
            )
            for a in rows
        ]
        return AlertPage(total=total, page=page, page_size=size, pages=_pages(total, size), items=items)
    finally:
        db.rollback()



