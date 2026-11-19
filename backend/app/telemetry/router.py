"""F4.1 Receive Temperature Data (FR09) and F4.2 status (FR10): HTTP intake and read-only views.

Viewing follows F4 in BRULE07: Coordinator, Cold chain monitor and Operations manager have "Xem".
A driver's "Xem xe của mình" needs a driver assigned to the trip (FR17, not built yet), so drivers
are not given access here; the System administrator has no access to F4.
"""
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alerts.models import Alert, AlertStatus
from app.auth.deps import require
from app.auth.permissions import Function, Level
from app.db import get_db
from app.routing.models import Trip
from app.routing.presenter import as_utc
from app.telemetry import no_data
from app.telemetry.no_data import NoDataInfo
from app.telemetry.device_auth import require_device
from app.telemetry.ingest import Reason, Result, ingest, recent_errors, recent_rejections, reject
from app.telemetry.models import TemperatureReading, TemperatureThreshold

router = APIRouter(prefix="/api/telemetry", tags=["telemetry"])
can_view = require(Function.F4, Level.VIEW)
_MAX_BODY_BYTES = 10_000


class TripSummaryOut(BaseModel):
    trip_code: str
    vehicle_code: str
    shift_date: str
    plan_id: str
    reading_count: int
    last_temperature_c: float | None
    last_recorded_at: str | None
    # FR10: the trip's current status is the status of its latest reading (None: no reading yet);
    # FR12: "No Data" (since the period's start) while the trip has an open No Data period.
    current_status: str | None
    current_status_since: str | None
    open_alert_count: int  # FR11 alerts of the trip not yet "Đã xử lý"
    no_data: NoDataInfo | None = None


class ReadingOut(BaseModel):
    recorded_at: str
    temperature_c: float
    status: str | None
    status_since: str | None


class ThresholdOut(BaseModel):
    threshold_code: str
    product_group: str
    normal_min_c: float
    normal_max_c: float
    warning_min_c: float
    warning_max_c: float
    warning_to_critical_minutes: int
    source: str


def _iso(value) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


@router.post("/readings", dependencies=[Depends(require_device)])
async def receive_reading(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    raw = await request.body()
    if len(raw) > _MAX_BODY_BYTES:
        outcome = reject(raw[:200].decode("utf-8", "replace"), "http", Reason.BAD_FORMAT, "Bản ghi quá lớn.")
    else:
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            outcome = reject(raw.decode("utf-8", "replace"), "http", Reason.BAD_FORMAT, "Nội dung không phải JSON.")
        else:
            outcome = ingest(db, payload, "http")
    if outcome.result is Result.ERROR:
        # Not the device's fault and nothing was stored; the record is kept in telemetry_errors.jsonl.
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, outcome.detail)
    if outcome.result is Result.REJECTED:
        code = status.HTTP_409_CONFLICT if outcome.reason is Reason.CONFLICTING_DUPLICATE else status.HTTP_422_UNPROCESSABLE_CONTENT
        raise HTTPException(code, f"{outcome.reason.value}: {outcome.detail}")
    response.status_code = status.HTTP_201_CREATED if outcome.result is Result.ACCEPTED else status.HTTP_200_OK
    return {"result": outcome.result.value, "trip_code": outcome.trip_code}


@router.get("/trips", response_model=list[TripSummaryOut], dependencies=[Depends(can_view)])
def trips_with_readings(db: Session = Depends(get_db)) -> list[TripSummaryOut]:
    stats = {
        row.trip_code: row
        for row in db.execute(
            select(TemperatureReading.trip_code, func.count().label("n"), func.max(TemperatureReading.recorded_at).label("last"))
            .group_by(TemperatureReading.trip_code)
        )
    }
    open_alerts = dict(db.execute(
        select(Alert.trip_code, func.count()).where(Alert.status != AlertStatus.RESOLVED.value).group_by(Alert.trip_code)
    ).all())
    summaries = []
    trips = list(db.scalars(select(Trip).order_by(Trip.shift_date.desc(), Trip.vehicle_code)))
    periods = no_data.open_periods(db, [t.trip_code for t in trips])
    for trip in trips:
        row = stats.get(trip.trip_code)
        last = db.get(TemperatureReading, (trip.vehicle_code, row.last)) if row else None
        period = periods.get(trip.trip_code)
        summaries.append(TripSummaryOut(
            trip_code=trip.trip_code,
            vehicle_code=trip.vehicle_code,
            shift_date=trip.shift_date.isoformat(),
            plan_id=trip.plan_id,
            reading_count=row.n if row else 0,
            last_temperature_c=last.temperature_c if last else None,
            last_recorded_at=as_utc(last.recorded_at).isoformat() if last else None,
            current_status=no_data.current_status(last.temperature_status if last else None, period),
            current_status_since=_iso(period.started_at) if period else (_iso(last.status_since) if last else None),
            open_alert_count=open_alerts.get(trip.trip_code, 0),
            no_data=no_data.info(db, period),
        ))
    return summaries


@router.get("/trips/{trip_code}/readings", response_model=list[ReadingOut], dependencies=[Depends(can_view)])
def trip_readings(trip_code: str, limit: int = 1440, db: Session = Depends(get_db)) -> list[ReadingOut]:
    if db.get(Trip, trip_code) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy chuyến.")
    rows = list(db.scalars(
        select(TemperatureReading).where(TemperatureReading.trip_code == trip_code)
        .order_by(TemperatureReading.recorded_at.desc()).limit(max(1, min(limit, 10_000)))
    ))
    return [
        ReadingOut(recorded_at=as_utc(r.recorded_at).isoformat(), temperature_c=r.temperature_c,
                   status=r.temperature_status, status_since=_iso(r.status_since))
        for r in reversed(rows)
    ]


@router.get("/thresholds", response_model=list[ThresholdOut], dependencies=[Depends(can_view)])
def thresholds(db: Session = Depends(get_db)) -> list[ThresholdOut]:
    """D9, read-only (BRULE05). There is deliberately no endpoint that changes it (FR15 is not built)."""
    rows = db.scalars(select(TemperatureThreshold).order_by(TemperatureThreshold.threshold_code))
    return [ThresholdOut.model_validate(row, from_attributes=True) for row in rows]


@router.get("/rejections", dependencies=[Depends(can_view)])
def rejections(limit: int = 30) -> list[dict]:
    return recent_rejections(max(1, min(limit, 200)))


@router.get("/errors", dependencies=[Depends(can_view)])
def system_errors(limit: int = 30) -> list[dict]:
    """Records that could not be stored because of a system error (not stored, not recovered)."""
    return recent_errors(max(1, min(limit, 200)))


@router.get("/status", dependencies=[Depends(can_view)])
def intake_status(request: Request) -> dict:
    listener = getattr(request.app.state, "mqtt", None)
    mqtt = dict(listener.status) if listener else {"enabled": False, "connected": False}
    return {"mqtt": mqtt, "http": {"enabled": True}}
