"""P4.1 Receive Temperature Data (FR09, BRULE06; Data Dictionary 3.2a and 5.2.2).

Standard record (NFR07), whatever the source:  {"ma_xe": str, "nhiet_do": number, "thoi_diem": ISO 8601}
The record carries no trip code. The trip is found from D4 by vehicle code (F-4.1-2): the trip of
that vehicle for the shift ("ca", one delivery day in Vietnam time, as decided in Step 5) that
contains the recording time. Invalid records are rejected, written to the log and not stored.

Every transport (HTTP route, MQTT listener, a real sensor later) calls `ingest`; nothing after
this point depends on where the record came from (NFR07, TC46). Storing the reading, classifying
it (P4.2) and creating its alerts (P5.1) happen in one transaction under SQLite's write lock.
"""
import json
import logging
import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import Enum
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.alerts.service import sync_trip_alerts
from app.config import settings
from app.distribution.models import Vehicle
from app.distribution.rules import CODE_PATTERN
from app.routing.models import Trip
from app.routing.trips import VIETNAM
from app.telemetry import no_data
from app.telemetry.classification import reclassify_from
from app.telemetry.models import MAX_TEMPERATURE_C, MIN_TEMPERATURE_C, TemperatureReading

FIELDS = ("ma_xe", "nhiet_do", "thoi_diem")
# A sensor clock may run slightly fast; anything further ahead is treated as a wrong timestamp.
CLOCK_TOLERANCE = timedelta(minutes=2)

logger = logging.getLogger("freshtrack.telemetry")


class Result(str, Enum):
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    REJECTED = "rejected"
    ERROR = "error"  # system failure: nothing stored, logged in telemetry_errors.jsonl


class Reason(str, Enum):
    MISSING_FIELD = "Thiếu trường"
    BAD_FORMAT = "Sai định dạng"
    OUT_OF_RANGE = "Nhiệt độ ngoài dải đo"
    FUTURE_TIME = "Thời điểm ở tương lai"
    UNKNOWN_VEHICLE = "Xe không tồn tại"
    NO_TRIP = "Xe không có chuyến trong ca"
    CONFLICTING_DUPLICATE = "Trùng thời điểm nhưng khác nhiệt độ"


@dataclass
class Outcome:
    result: Result
    reason: Reason | None = None
    detail: str = ""
    trip_code: str | None = None
    vehicle_code: str | None = None
    recorded_at: datetime | None = None
    # FR10 result, kept for FR11 (alerts, a later step): the status given to this reading, the
    # status of the trip's reading just before it, and how many later readings were recomputed.
    status: str | None = None
    previous_status: str | None = None
    later_changed: int = 0
    # FR11: alerts created, and existing alerts marked as recomputed, by this record.
    alerts_created: list[str] = field(default_factory=list)
    alerts_recomputed: list[str] = field(default_factory=list)
    # FR12: this reading resumed the transport of an open No Data period / made the data current again.
    transport_resumed: bool = False
    no_data_ended: bool = False


class _Rejected(Exception):
    def __init__(self, reason: Reason, detail: str):
        self.reason, self.detail = reason, detail


def _parse(payload: object) -> tuple[str, float, datetime]:
    if not isinstance(payload, dict):
        raise _Rejected(Reason.BAD_FORMAT, "Bản ghi phải là một đối tượng JSON.")
    for field in FIELDS:
        if payload.get(field) in (None, ""):
            raise _Rejected(Reason.MISSING_FIELD, f"Thiếu trường {field}.")
    vehicle, temperature, stamp = (payload[f] for f in FIELDS)
    if not isinstance(vehicle, str) or not re.fullmatch(CODE_PATTERN, vehicle):
        raise _Rejected(Reason.BAD_FORMAT, "Trường ma_xe không đúng định dạng mã.")
    if isinstance(temperature, bool) or not isinstance(temperature, int | float) or not math.isfinite(temperature):
        raise _Rejected(Reason.BAD_FORMAT, "Trường nhiet_do phải là số.")
    if not isinstance(stamp, str):
        raise _Rejected(Reason.BAD_FORMAT, "Trường thoi_diem phải là chuỗi ISO 8601.")
    try:
        recorded = datetime.fromisoformat(stamp)
    except ValueError:
        raise _Rejected(Reason.BAD_FORMAT, "Trường thoi_diem không đúng định dạng ISO 8601.") from None
    if recorded.tzinfo is None:
        raise _Rejected(Reason.BAD_FORMAT, "Trường thoi_diem phải có múi giờ, ví dụ 2026-11-12T08:00:00+07:00.")
    if not MIN_TEMPERATURE_C <= temperature <= MAX_TEMPERATURE_C:
        raise _Rejected(Reason.OUT_OF_RANGE, f"Nhiệt độ {temperature} °C nằm ngoài dải hợp lệ −30 đến 50 °C.")
    recorded = recorded.astimezone(UTC)
    if recorded > datetime.now(UTC) + CLOCK_TOLERANCE:
        raise _Rejected(Reason.FUTURE_TIME, "Thời điểm ghi nhận ở tương lai so với đồng hồ hệ thống.")
    return vehicle, float(temperature), recorded


def _trip_for(db: Session, vehicle: str, recorded: datetime) -> Trip:
    if db.get(Vehicle, vehicle) is None:
        raise _Rejected(Reason.UNKNOWN_VEHICLE, f"Xe {vehicle} không có trong dữ liệu phương tiện.")
    shift = recorded.astimezone(VIETNAM).date()
    trip = db.scalar(select(Trip).where(Trip.vehicle_code == vehicle, Trip.shift_date == shift))
    if trip is None:
        raise _Rejected(Reason.NO_TRIP, f"Xe {vehicle} không có chuyến đã chốt trong ca ngày {shift:%d/%m/%Y}.")
    return trip


def _log_rejection(outcome: Outcome, payload: object, source: str) -> None:
    entry = {
        "logged_at": datetime.now(UTC).isoformat(),
        "source": source,
        "reason": outcome.reason.value if outcome.reason else None,
        "detail": outcome.detail,
        "payload": payload if isinstance(payload, dict | list | str | int | float | bool) or payload is None else repr(payload),
    }
    logger.warning("Rejected temperature record from %s: %s", source, outcome.detail)
    path = Path(settings.telemetry_log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


def reject(payload: object, source: str, reason: Reason, detail: str) -> Outcome:
    outcome = Outcome(Result.REJECTED, reason, detail)
    _log_rejection(outcome, payload, source)
    return outcome


def _lock_for_write(db: Session) -> None:
    """Take SQLite's write lock before reading anything (NFR07: MQTT and HTTP may write at once).

    The previous status, the duplicate check and the next alert code are then read and written
    by one writer at a time, so two sources can never compute from the same stale state.
    Other writers wait (sqlite3 busy timeout, 5 s) instead of failing.
    """
    if db.get_bind().dialect.name != "sqlite":
        return
    if db.connection().connection.dbapi_connection.in_transaction:
        raise RuntimeError("ingest() must start its own transaction (the session already has one open).")
    db.execute(text("BEGIN IMMEDIATE"))


def ingest(db: Session, payload: object, source: str, now: datetime | None = None) -> Outcome:
    """Store one record, classify it (FR10) and create its alerts (FR11) in one atomic transaction."""
    try:
        vehicle, temperature, recorded = _parse(payload)
    except _Rejected as error:
        return reject(payload, source, error.reason, error.detail)

    try:
        _lock_for_write(db)
        try:
            trip = _trip_for(db, vehicle, recorded)
        except _Rejected as error:
            db.rollback()
            return reject(payload, source, error.reason, error.detail)

        existing = db.get(TemperatureReading, (vehicle, recorded))
        if existing is not None:
            db.rollback()
            if math.isclose(existing.temperature_c, temperature, abs_tol=1e-9):
                # Same record sent again (e.g. an MQTT redelivery): keep one copy, nothing to log,
                # no status recomputed and no alert created.
                return Outcome(Result.DUPLICATE, trip_code=existing.trip_code, vehicle_code=vehicle, recorded_at=recorded,
                               status=existing.temperature_status)
            return reject(payload, source, Reason.CONFLICTING_DUPLICATE,
                          f"Xe {vehicle} đã có bản ghi {existing.temperature_c} °C tại thời điểm này.")

        received = now.astimezone(UTC) if now is not None else datetime.now(UTC)
        reading = TemperatureReading(vehicle_code=vehicle, recorded_at=recorded, trip_code=trip.trip_code,
                                     temperature_c=temperature, received_at=received)
        db.add(reading)
        db.flush()
        # P4.2 (FR10): readings after this one in the trip are recomputed too when it arrives late.
        result = reclassify_from(db, trip.trip_code, recorded)
        # P5.1 (FR11): alerts for the status changes of the part just classified.
        alerts = sync_trip_alerts(db, trip.trip_code, recorded, now)
        # P4.3 (FR12): recovery points of an open No Data period of this trip.
        recovery = no_data.on_reading_stored(db, trip.trip_code, recorded, received)
        db.commit()
    except Exception as error:  # noqa: BLE001 - every failure is rolled back, logged and reported
        db.rollback()
        return _system_error(payload, source, error)
    return Outcome(
        Result.ACCEPTED, trip_code=trip.trip_code, vehicle_code=vehicle, recorded_at=recorded,
        status=result.first.status.value,
        previous_status=result.previous.status.value if result.previous else None,
        later_changed=result.changed - 1,
        alerts_created=alerts.created,
        alerts_recomputed=alerts.recomputed,
        transport_resumed=recovery.transport_resumed,
        no_data_ended=recovery.data_current,
    )


def error_log_path() -> Path:
    # Next to the rejection log, so tests (which move that log) never write into the real logs/.
    return Path(settings.telemetry_log_path).with_name("telemetry_errors.jsonl")


def _system_error(payload: object, source: str, error: Exception) -> Outcome:
    """A failure that is not the record's fault. Nothing was stored; the record is kept in the log."""
    detail = f"{type(error).__name__}: {error}"[:500]
    logger.error("System error while storing a temperature record from %s: %s", source, detail, exc_info=error)
    entry = {
        "logged_at": datetime.now(UTC).isoformat(),
        "source": source,
        "error": detail,
        "stored": False,
        "payload": payload if isinstance(payload, dict | list | str | int | float | bool) or payload is None else repr(payload),
    }
    path = error_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    return Outcome(Result.ERROR, detail="Lỗi hệ thống, bản ghi chưa được lưu: " + detail)


def _read_log(path: Path, limit: int) -> list[dict]:
    if not path.exists():
        return []
    entries = []
    for line in reversed(path.read_text(encoding="utf-8").splitlines()[-limit:]):
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


def recent_errors(limit: int) -> list[dict]:
    return _read_log(error_log_path(), limit)


def recent_rejections(limit: int) -> list[dict]:
    return _read_log(Path(settings.telemetry_log_path), limit)
