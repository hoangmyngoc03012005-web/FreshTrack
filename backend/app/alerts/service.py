"""P5.1 Create alerts (FR11) and P5.2 handle and escalate them (FR13, BRULE08).

Status-change event (Data Dictionary 5.2.3 d steps 6-8): a reading of a trip whose status is
Warning or Critical and differs from the status of the trip's previous reading. The first reading
of a trip has no previous status, so an abnormal first reading is an event too (approved). In D6
this is exactly "status since == recording time", which the Step 7 algorithm guarantees.

Each event has at most one alert (trip + triggering reading + level, unique in D7). When a late
reading changes the trip's history, the events of the recomputed part are compared with the alerts
already there: missing events get a new alert, alerts whose event no longer exists are kept as they
are and only marked with `recomputed_at`. Nothing is deleted and no handling data is touched.

Escalation (BRULE08, Data Dictionary 5.2.6 with the approved boundary): a Critical alert still
"Mới" more than 10 minutes after it was raised is reported to the Operations manager once, by
writing `escalated_at`. Exactly 10 minutes is still on time. The handling status does not change.
"""
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.alerts.models import Alert, AlertLevel, AlertStatus, AlertType
from app.routing.presenter import as_utc
from app.telemetry.classification import last_break_before
from app.telemetry.models import TemperatureReading, TemperatureStatus

ESCALATION_AFTER = timedelta(minutes=10)
ABNORMAL = (TemperatureStatus.WARNING.value, TemperatureStatus.CRITICAL.value)


class AlertError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class AlertNotFound(AlertError):
    pass


class AlertConflict(AlertError):
    """The alert is not in the state the action needs (e.g. acknowledging twice)."""


class AlertInvalid(AlertError):
    """The submitted handling data is incomplete."""


def now_utc() -> datetime:
    return datetime.now(UTC)


def _utc(value: datetime | None) -> datetime:
    """SQLite keeps no time zone, so every stored time must be UTC (a +07:00 value would be stored
    as its wall-clock time and compare wrongly with the rest)."""
    if value is None:
        return now_utc()
    if value.tzinfo is None:
        raise ValueError("Thời điểm phải có múi giờ.")
    return value.astimezone(UTC)


def is_event(reading: TemperatureReading) -> bool:
    return (
        reading.temperature_status in ABNORMAL
        and reading.status_since is not None
        and as_utc(reading.status_since) == as_utc(reading.recorded_at)
    )


def event_matches(alert: Alert, reading: TemperatureReading | None) -> bool:
    """Does the status change that raised the alert still exist in D6? "Mất kết nối" alerts (FR12)
    record a real-time event, not a status change of a reading, so they always match."""
    if alert.alert_type == AlertType.CONNECTION_LOST.value or alert.reading_recorded_at is None:
        return True
    return reading is not None and is_event(reading) and reading.temperature_status == alert.level


def _next_code(db: Session) -> str:
    highest = db.scalar(select(func.max(Alert.alert_code)))
    return f"CB{int(highest[2:]) + 1 if highest else 1:05d}"


def _escalated_from(db: Session, trip_code: str, recorded_at: datetime) -> str | None:
    """The latest Warning alert of the same abnormal period (no Normal reading and no declared
    No Data period in between, rule B3)."""
    last_normal = db.scalar(
        select(func.max(TemperatureReading.recorded_at)).where(
            TemperatureReading.trip_code == trip_code,
            TemperatureReading.temperature_status == TemperatureStatus.NORMAL.value,
            TemperatureReading.recorded_at < recorded_at,
        )
    )
    query = select(Alert.alert_code).where(
        Alert.trip_code == trip_code,
        Alert.alert_type == AlertType.THRESHOLD.value,
        Alert.level == AlertLevel.WARNING.value,
        Alert.reading_recorded_at < recorded_at,
    )
    if last_normal is not None:
        query = query.where(Alert.reading_recorded_at > last_normal)
    restart = last_break_before(db, trip_code, recorded_at)
    if restart is not None:
        query = query.where(Alert.reading_recorded_at >= restart)
    return db.scalar(query.order_by(Alert.reading_recorded_at.desc()).limit(1))


@dataclass
class SyncResult:
    created: list[str] = field(default_factory=list)
    recomputed: list[str] = field(default_factory=list)


def sync_trip_alerts(db: Session, trip_code: str, start: datetime, now: datetime | None = None) -> SyncResult:
    """Bring D7 in line with the trip's status events at or after `start` (the part just classified).

    Runs inside the caller's transaction and does not commit, so the reading, its status and its
    alerts are stored together or not at all.
    """
    now = _utc(now)
    db.flush()
    readings = db.scalars(
        select(TemperatureReading)
        .where(TemperatureReading.trip_code == trip_code, TemperatureReading.recorded_at >= start)
        .order_by(TemperatureReading.recorded_at)
    )
    events = {(as_utc(r.recorded_at), r.temperature_status): r for r in readings if is_event(r)}
    existing = {
        (as_utc(a.reading_recorded_at), a.level): a
        for a in db.scalars(select(Alert).where(
            Alert.trip_code == trip_code,
            Alert.alert_type == AlertType.THRESHOLD.value,
            Alert.reading_recorded_at >= start,
        ))
    }
    result = SyncResult()
    for key in sorted(events.keys() - existing.keys()):
        recorded_at, level = key
        reading = events[key]
        alert = Alert(
            alert_code=_next_code(db),
            alert_type=AlertType.THRESHOLD.value,
            level=level,
            vehicle_code=reading.vehicle_code,
            trip_code=trip_code,
            reading_recorded_at=recorded_at,
            temperature_c=reading.temperature_c,
            raised_at=now,
            status=AlertStatus.NEW.value,
            related_alert_code=_escalated_from(db, trip_code, recorded_at) if level == AlertLevel.CRITICAL.value else None,
        )
        db.add(alert)
        db.flush()
        result.created.append(alert.alert_code)
    for key, alert in existing.items():
        if key not in events and alert.recomputed_at is None:
            alert.recomputed_at = now
            result.recomputed.append(alert.alert_code)
    return result


# --- P5.2: lifecycle ---------------------------------------------------------------------------


def acknowledge(db: Session, code: str, user_id: str, now: datetime | None = None) -> Alert:
    now = _utc(now)
    done = db.execute(
        update(Alert).where(Alert.alert_code == code, Alert.status == AlertStatus.NEW.value)
        .values(status=AlertStatus.ACKNOWLEDGED.value, acknowledged_by=user_id, acknowledged_at=now)
    )
    if done.rowcount == 0:
        db.rollback()
        alert = db.get(Alert, code)
        if alert is None:
            raise AlertNotFound("Không tìm thấy cảnh báo.")
        raise AlertConflict(f"Cảnh báo {code} đang ở trạng thái “{alert.status}”; chỉ xác nhận được cảnh báo Mới.")
    db.commit()
    return db.get(Alert, code)


def resolve(db: Session, code: str, user_id: str, action: str, note: str | None, now: datetime | None = None) -> Alert:
    now = _utc(now)
    alert = db.get(Alert, code)
    if alert is None:
        raise AlertNotFound("Không tìm thấy cảnh báo.")
    if alert.status == AlertStatus.NEW.value:
        raise AlertConflict(f"Cảnh báo {code} chưa được xác nhận tiếp nhận; cần xác nhận trước khi ghi kết quả xử lý.")
    if alert.status == AlertStatus.RESOLVED.value:
        raise AlertConflict(f"Cảnh báo {code} đã được xử lý.")
    action, note = (action or "").strip(), (note or "").strip() or None
    if not action:
        raise AlertInvalid("Cần nhập hành động xử lý.")
    if alert.level == AlertLevel.CRITICAL.value and not note:
        raise AlertInvalid("Cảnh báo Critical chỉ được đóng khi đã ghi nội dung xử lý (BRULE08).")
    done = db.execute(
        update(Alert).where(Alert.alert_code == code, Alert.status == AlertStatus.ACKNOWLEDGED.value)
        .values(status=AlertStatus.RESOLVED.value, handled_by=user_id, handled_at=max(now, as_utc(alert.acknowledged_at)),
                action_taken=action, handling_note=note)
    )
    if done.rowcount == 0:  # someone else closed it in the meantime
        db.rollback()
        raise AlertConflict(f"Cảnh báo {code} đã được xử lý.")
    db.commit()
    db.expire_all()
    return db.get(Alert, code)


def driver_acknowledge(db: Session, code: str, driver_id: str, now: datetime | None = None) -> Alert:
    """FR17 / P5.3: the driver assigned to the alert's trip confirms receipt of a Critical alert, once.

    Only the alert's D7 driver fields change; its handling status is untouched (BRULE08 lifecycle).
    An alert that is not a Critical alert of one of the driver's trips is reported as not found.
    """
    from app.routing.models import TripDriver  # local import: routing does not depend on alerts

    now = _utc(now)
    mine = select(TripDriver.trip_code).where(TripDriver.driver_user_id == driver_id)
    done = db.execute(update(Alert).where(
        Alert.alert_code == code, Alert.level == AlertLevel.CRITICAL.value, Alert.trip_code.in_(mine),
        Alert.driver_ack_by.is_(None),
    ).values(driver_ack_by=driver_id, driver_ack_at=now))
    if done.rowcount == 0:
        db.rollback()
        alert = db.get(Alert, code)
        if alert is None or alert.level != AlertLevel.CRITICAL.value or db.scalar(
                select(TripDriver.driver_user_id).where(TripDriver.trip_code == alert.trip_code)) != driver_id:
            raise AlertNotFound("Không tìm thấy thông báo cảnh báo của chuyến được giao cho bạn.")
        raise AlertConflict(f"Bạn đã xác nhận nhận thông báo {code}.")
    db.commit()
    db.expire_all()
    return db.get(Alert, code)


def escalate_overdue(db: Session, now: datetime | None = None) -> list[str]:
    """Report Critical alerts still "Mới" more than 10 minutes after they were raised. Idempotent."""
    now = _utc(now)
    cutoff = now - ESCALATION_AFTER
    candidates = list(db.scalars(select(Alert.alert_code).where(
        Alert.level == AlertLevel.CRITICAL.value,
        Alert.status == AlertStatus.NEW.value,
        Alert.escalated_at.is_(None),
        Alert.raised_at < cutoff,
    )))
    escalated = []
    for code in candidates:
        # Conditions repeated in the UPDATE, so a concurrent check or acknowledgement can never
        # lead to a second report or to escalating an alert that was just acknowledged.
        done = db.execute(update(Alert).where(
            Alert.alert_code == code,
            Alert.status == AlertStatus.NEW.value,
            Alert.escalated_at.is_(None),
            Alert.raised_at < cutoff,
        ).values(escalated_at=now))
        if done.rowcount:
            escalated.append(code)
    db.commit()
    return escalated


def overdue(alert: Alert, now: datetime) -> bool:
    return (
        alert.level == AlertLevel.CRITICAL.value
        and alert.status == AlertStatus.NEW.value
        and now - as_utc(alert.raised_at) > ESCALATION_AFTER
    )
