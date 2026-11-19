"""FR17 / US15 for the driver: their own trips (P2.6, F-2.6-2) and Critical alert notifications (P5.3).

Approved scope (Step 11.3):
- A driver sees only the trips assigned to them (D4 trip_drivers): delivery order and expected time
  (AC 15-1, TC28). Any other trip answers 404, so its existence is not revealed (AC 15-3).
- Notifications are the Critical alerts of their assigned trips (BRULE08, Data Dictionary 5.2.5 d:
  Warning and "Mất kết nối" are not sent to the driver). The driver confirms receipt; the
  confirmation is stored on the alert in D7 (F-5.3-4) and never changes its handling lifecycle.
- Route-adjustment notifications (F-2.6-3, F-2.6-4) are not built: FR04 only adjusts plans that are not yet
  confirmed (before any driver is assigned), and reopening a confirmed trip / FR08 is out of scope (Step 11.4 Q7).
- Shown in the web interface only (no SMS, e-mail or paid push service).
Permissions (BRD Table 18): F2 "Xem chuyến của mình" and F5 "Nhận thông báo & Xác nhận đã nhận",
which only the Driver role has.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts import service as alert_service
from app.alerts.models import Alert, AlertLevel
from app.auth.deps import require
from app.auth.models import User
from app.auth.permissions import Function, Level
from app.db import get_db
from app.routing.models import Trip, TripDriver
from app.routing.presenter import as_utc, trip_out
from app.routing.schemas import TripOut

router = APIRouter(prefix="/api/driver", tags=["driver"])
own_trips = require(Function.F2, Level.VIEW_OWN_TRIP)
notified = require(Function.F5, Level.NOTIFIED)
_NOT_YOURS = "Không tìm thấy chuyến được giao cho bạn."


class DriverNotificationOut(BaseModel):
    alert_code: str
    level: str
    vehicle_code: str
    trip_code: str
    temperature_c: float | None
    reading_recorded_at: str | None
    raised_at: str
    driver_ack_at: str | None  # "Xác nhận đã nhận thông báo" = Có when set


def _iso(value: datetime | None) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


def _my_trip_codes(db: Session, user: User):
    return select(TripDriver.trip_code).where(TripDriver.driver_user_id == user.user_id)


@router.get("/trips", response_model=list[TripOut])
def my_trips(user: User = Depends(own_trips), db: Session = Depends(get_db)) -> list[TripOut]:
    trips = db.scalars(select(Trip).where(Trip.trip_code.in_(_my_trip_codes(db, user)))
                       .order_by(Trip.shift_date.desc(), Trip.trip_code))
    return [trip_out(db, trip) for trip in trips]


@router.get("/trips/{trip_code}", response_model=TripOut)
def my_trip(trip_code: str, user: User = Depends(own_trips), db: Session = Depends(get_db)) -> TripOut:
    assignment = db.get(TripDriver, trip_code)
    if assignment is None or assignment.driver_user_id != user.user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_YOURS)
    return trip_out(db, db.get(Trip, trip_code))


def _notification(alert: Alert) -> DriverNotificationOut:
    return DriverNotificationOut(
        alert_code=alert.alert_code, level=alert.level, vehicle_code=alert.vehicle_code, trip_code=alert.trip_code,
        temperature_c=alert.temperature_c, reading_recorded_at=_iso(alert.reading_recorded_at),
        raised_at=_iso(alert.raised_at), driver_ack_at=_iso(alert.driver_ack_at),
    )


@router.get("/notifications", response_model=list[DriverNotificationOut])
def my_notifications(user: User = Depends(notified), db: Session = Depends(get_db)) -> list[DriverNotificationOut]:
    alerts = db.scalars(select(Alert).where(
        Alert.level == AlertLevel.CRITICAL.value, Alert.trip_code.in_(_my_trip_codes(db, user)),
    ).order_by(Alert.raised_at.desc(), Alert.alert_code.desc()))
    return [_notification(a) for a in alerts]


@router.post("/notifications/{alert_code}/ack", response_model=DriverNotificationOut)
def acknowledge(alert_code: str, user: User = Depends(notified), db: Session = Depends(get_db)) -> DriverNotificationOut:
    try:
        alert = alert_service.driver_acknowledge(db, alert_code, user.user_id)
    except alert_service.AlertNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, error.message) from error
    except alert_service.AlertConflict as error:
        raise HTTPException(status.HTTP_409_CONFLICT, error.message) from error
    return _notification(alert)
