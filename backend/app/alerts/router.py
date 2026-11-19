"""F5 Manage Temperature Alerts: list, acknowledge, resolve (FR13) and escalations (BRULE08).

Permissions (BRD Table 18, BRULE07), enforced here and not only in the UI:
- Coordinator "Xem": view alerts.
- Cold chain monitor "Xử lý": view, acknowledge and resolve.
- Operations manager "Xem, nhận báo cáo quá hạn": view, and the overdue Critical alerts reported to them.
- Driver "Nhận thông báo & Xác nhận đã nhận" is FR17 (Should, a later step): no access yet.
- System administrator "Cấu hình ngưỡng (F5.4)" is FR15 (Could, not built): no access.

Every read first runs the escalation check, so an overdue alert is reported at the latest when
someone looks, even between two runs of the background check.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alerts import service
from app.alerts.models import Alert, AlertLevel, AlertStatus, AlertType
from app.auth.deps import require
from app.auth.models import User
from app.auth.permissions import Function, Level
from app.db import get_db
from app.routing.presenter import as_utc
from app.telemetry import no_data
from app.telemetry.no_data import NoDataInfo
from app.telemetry.models import TemperatureReading

router = APIRouter(prefix="/api/alerts", tags=["alerts"])
can_view = require(Function.F5, Level.VIEW, Level.PROCESS, Level.VIEW_AND_ESCALATION)
can_process = require(Function.F5, Level.PROCESS)
can_see_escalations = require(Function.F5, Level.VIEW_AND_ESCALATION)


class AlertOut(BaseModel):
    alert_code: str
    alert_type: str
    level: str | None
    vehicle_code: str
    trip_code: str
    temperature_c: float | None
    reading_recorded_at: str | None
    raised_at: str
    status: str
    acknowledged_by: str | None
    acknowledged_by_name: str | None
    acknowledged_at: str | None
    handled_by: str | None
    handled_by_name: str | None
    handled_at: str | None
    action_taken: str | None
    handling_note: str | None
    escalated_at: str | None
    related_alert_code: str | None
    recomputed_at: str | None
    # Live checks, not stored:
    event_matches: bool  # the triggering status change still exists in D6
    acknowledge_deadline: str | None  # Critical: raised + 10 minutes (on time up to and including it)
    overdue: bool  # Critical, still "Mới", more than 10 minutes after it was raised
    trip_current_status: str | None  # "No Data" while the trip has an open No Data period, else its latest reading's status
    no_data: NoDataInfo | None = None  # FR12: the No Data period of a "Mất kết nối" alert
    # FR17: confirmation by the driver of the alert's trip (Critical alerts only)
    driver_ack_by_name: str | None = None
    driver_ack_at: str | None = None


class SummaryOut(BaseModel):
    open: int
    new: int
    critical_open: int
    escalated_open: int


class ResolveIn(BaseModel):
    action_taken: str = Field(max_length=2000)
    handling_note: str | None = Field(default=None, max_length=4000)


def _iso(value: datetime | None) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


class _Presenter:
    def __init__(self, db: Session):
        self.db, self.now = db, service.now_utc()
        self._names: dict[str, str] = {}
        self._trip_status: dict[str, str | None] = {}

    def name(self, user_id: str | None) -> str | None:
        if user_id is None:
            return None
        if user_id not in self._names:
            user = self.db.get(User, user_id)
            self._names[user_id] = user.display_name if user else user_id
        return self._names[user_id]

    def trip_status(self, trip_code: str) -> str | None:
        if trip_code not in self._trip_status:
            latest = self.db.scalar(
                select(TemperatureReading.temperature_status).where(TemperatureReading.trip_code == trip_code)
                .order_by(TemperatureReading.recorded_at.desc()).limit(1)
            )
            self._trip_status[trip_code] = no_data.current_status(latest, no_data.open_periods(self.db, [trip_code]).get(trip_code))
        return self._trip_status[trip_code]

    def matches(self, alert: Alert) -> bool:
        if alert.alert_type == AlertType.CONNECTION_LOST.value or alert.reading_recorded_at is None:
            return True
        reading = self.db.scalar(select(TemperatureReading).where(
            TemperatureReading.vehicle_code == alert.vehicle_code,
            TemperatureReading.recorded_at == alert.reading_recorded_at,
        ))
        return service.event_matches(alert, reading)

    def no_data(self, alert: Alert) -> NoDataInfo | None:
        if alert.alert_type != AlertType.CONNECTION_LOST.value:
            return None
        return no_data.info(self.db, no_data.periods_by_alert(self.db, [alert.alert_code]).get(alert.alert_code))

    def out(self, alert: Alert) -> AlertOut:
        critical = alert.level == AlertLevel.CRITICAL.value
        return AlertOut(
            alert_code=alert.alert_code,
            alert_type=alert.alert_type,
            level=alert.level,
            vehicle_code=alert.vehicle_code,
            trip_code=alert.trip_code,
            temperature_c=alert.temperature_c,
            reading_recorded_at=_iso(alert.reading_recorded_at),
            raised_at=_iso(alert.raised_at),
            status=alert.status,
            acknowledged_by=alert.acknowledged_by,
            acknowledged_by_name=self.name(alert.acknowledged_by),
            acknowledged_at=_iso(alert.acknowledged_at),
            handled_by=alert.handled_by,
            handled_by_name=self.name(alert.handled_by),
            handled_at=_iso(alert.handled_at),
            action_taken=alert.action_taken,
            handling_note=alert.handling_note,
            escalated_at=_iso(alert.escalated_at),
            related_alert_code=alert.related_alert_code,
            recomputed_at=_iso(alert.recomputed_at),
            event_matches=self.matches(alert),
            acknowledge_deadline=_iso(as_utc(alert.raised_at) + service.ESCALATION_AFTER) if critical else None,
            overdue=service.overdue(alert, self.now),
            trip_current_status=self.trip_status(alert.trip_code),
            no_data=self.no_data(alert),
            driver_ack_by_name=self.name(alert.driver_ack_by),
            driver_ack_at=_iso(alert.driver_ack_at),
        )


def _check_escalations(db: Session) -> None:
    service.escalate_overdue(db)


@router.get("", response_model=list[AlertOut], dependencies=[Depends(can_view)])
def list_alerts(state: str = "open", trip_code: str | None = None, limit: int = 500, db: Session = Depends(get_db)) -> list[AlertOut]:
    if state not in ("open", "resolved", "all"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "state phải là open, resolved hoặc all.")
    _check_escalations(db)
    query = select(Alert)
    if state == "open":
        query = query.where(Alert.status != AlertStatus.RESOLVED.value)
    elif state == "resolved":
        query = query.where(Alert.status == AlertStatus.RESOLVED.value)
    if trip_code:
        query = query.where(Alert.trip_code == trip_code)
    presenter = _Presenter(db)
    rows = db.scalars(query.order_by(Alert.raised_at.desc(), Alert.alert_code.desc()).limit(max(1, min(limit, 2000))))
    return [presenter.out(alert) for alert in rows]


@router.get("/summary", response_model=SummaryOut, dependencies=[Depends(can_view)])
def summary(db: Session = Depends(get_db)) -> SummaryOut:
    _check_escalations(db)
    open_ = Alert.status != AlertStatus.RESOLVED.value

    def count(*conditions) -> int:
        return db.scalar(select(func.count()).select_from(Alert).where(*conditions)) or 0

    return SummaryOut(
        open=count(open_),
        new=count(Alert.status == AlertStatus.NEW.value),
        critical_open=count(open_, Alert.level == AlertLevel.CRITICAL.value),
        escalated_open=count(open_, Alert.escalated_at.is_not(None)),
    )


@router.get("/escalations", response_model=list[AlertOut], dependencies=[Depends(can_see_escalations)])
def escalations(db: Session = Depends(get_db)) -> list[AlertOut]:
    """Overdue Critical alerts reported to the Operations manager, kept in D7 (also after login later)."""
    _check_escalations(db)
    presenter = _Presenter(db)
    rows = db.scalars(select(Alert).where(Alert.escalated_at.is_not(None)).order_by(Alert.escalated_at.desc()))
    return [presenter.out(alert) for alert in rows]


@router.get("/{alert_code}", response_model=AlertOut, dependencies=[Depends(can_view)])
def get_alert(alert_code: str, db: Session = Depends(get_db)) -> AlertOut:
    _check_escalations(db)
    alert = db.get(Alert, alert_code)
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy cảnh báo.")
    return _Presenter(db).out(alert)


def _run(action):
    try:
        return action()
    except service.AlertNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, error.message) from None
    except service.AlertConflict as error:
        raise HTTPException(status.HTTP_409_CONFLICT, error.message) from None
    except service.AlertInvalid as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, error.message) from None


@router.post("/{alert_code}/acknowledge", response_model=AlertOut)
def acknowledge(alert_code: str, user: User = Depends(can_process), db: Session = Depends(get_db)) -> AlertOut:
    alert = _run(lambda: service.acknowledge(db, alert_code, user.user_id))
    return _Presenter(db).out(alert)


@router.post("/{alert_code}/resolve", response_model=AlertOut)
def resolve(alert_code: str, body: ResolveIn, user: User = Depends(can_process), db: Session = Depends(get_db)) -> AlertOut:
    alert = _run(lambda: service.resolve(db, alert_code, user.user_id, body.action_taken, body.handling_note))
    return _Presenter(db).out(alert)
