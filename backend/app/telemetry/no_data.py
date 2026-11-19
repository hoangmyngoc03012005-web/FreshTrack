"""P4.3 Detect Missing Temperature Data (FR12, US11, BRULE06; Data Dictionary 5.2.4, BPMN QT2 D1).

Rules approved for Step 11.2 (design A2 + B3 + R4):

- Scope: a trip is watched when its shift ("ca", one delivery day in Vietnam time, Step 5) is
  today and it already has at least one valid reading (TC21: "a vehicle that already sent
  readings"). Trips of other days are never examined, so a restart never raises alerts for past
  trips. Known limits G1-G6 (no trip end in the documents, FR09 shift = day) are reported, not fixed.
- Detection (R4, BRULE06 "không nhận được bản ghi hợp lệ trong >= 3 phút", BPMN D1 "Nhận được bản
  ghi trong 3 phút?"): now - latest reception time of a stored reading >= 3 minutes, and the trip
  has no open period. Readings stored before Step 11.2 have no reception time; their recording
  time is used instead. The timer runs on its own, independent of intake (Data Dictionary 5.2.4).
- Declaring No Data writes one no_data_periods row and one "Mất kết nối" alert (type "Mất kết
  nối", no level, status "Mới") in the same transaction. Duplicates are impossible: at most one
  open period per trip, one period per latest reading, one alert per period (unique indexes).
- Two recovery points (Step 11.2): transport resumed = first reading stored after the period
  opened (any recording time); data current again = first stored reading recorded after the
  anchor and less than 3 minutes old when received. Only the second closes the period, so a
  backlog of old buffered readings never shows stale data as the current status.
- A reading received regularly but recorded >= 3 minutes in the past (sensor clock behind, or a
  stream of backlog only) does not open a period (data is still being received) and does not
  close an open one (no current data). FR12 adds no other status or alert for it (known limit).
- The alert is never changed or closed automatically; it follows BRULE08 like any other alert.

Concurrency: the timer and intake both take SQLite's write lock (BEGIN IMMEDIATE) before reading,
so one always sees the other's committed result; the unique indexes are the final guard.
"""
import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import BaseModel
from sqlalchemy import DateTime, func, select, text
from sqlalchemy.orm import Session

from app.alerts.models import Alert, AlertStatus, AlertType
from app.alerts.service import _next_code
from app.db import SessionLocal
from app.routing.models import Trip
from app.routing.presenter import as_utc
from app.routing.trips import VIETNAM
from app.telemetry.classification import straddle
from app.telemetry.models import NO_DATA_AFTER, NoDataPeriod, TemperatureReading, TemperatureStatus

logger = logging.getLogger("freshtrack.no_data")


def _utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        raise ValueError("Thời điểm phải có múi giờ.")
    return value.astimezone(UTC)


def _as_datetime(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):  # aggregate results may come back as text from SQLite
        value = datetime.fromisoformat(value)
    return as_utc(value)


def _begin_write(db: Session) -> None:
    if db.get_bind().dialect.name != "sqlite":
        return
    if db.connection().connection.dbapi_connection.in_transaction:
        raise RuntimeError("check() must start its own transaction (the session already has one open).")
    db.execute(text("BEGIN IMMEDIATE"))


@dataclass(frozen=True)
class Declared:
    trip_code: str
    vehicle_code: str
    alert_code: str
    last_reading_at: datetime
    started_at: datetime


def check(db: Session, now: datetime | None = None) -> list[Declared]:
    """One run of the timer: declare No Data for watched trips silent for >= 3 minutes. Idempotent."""
    now = _utc(now)
    today = now.astimezone(VIETNAM).date()
    declared: list[Declared] = []
    try:
        _begin_write(db)
        reception = func.coalesce(TemperatureReading.received_at, TemperatureReading.recorded_at)
        rows = db.execute(
            select(
                Trip.trip_code, Trip.vehicle_code,
                func.max(TemperatureReading.recorded_at, type_=DateTime(timezone=True)).label("last_recorded"),
                func.max(reception, type_=DateTime(timezone=True)).label("last_received"),
            )
            .join(TemperatureReading, TemperatureReading.trip_code == Trip.trip_code)
            .where(Trip.shift_date == today)
            .group_by(Trip.trip_code, Trip.vehicle_code)
            .order_by(Trip.trip_code)
        ).all()
        open_trips = set(db.scalars(select(NoDataPeriod.trip_code).where(
            NoDataPeriod.ended_at.is_(None), NoDataPeriod.trip_code.in_([r.trip_code for r in rows]))))
        for row in rows:
            last_received = _as_datetime(row.last_received)
            if row.trip_code in open_trips or now - last_received < NO_DATA_AFTER:
                continue
            anchor = _as_datetime(row.last_recorded)
            if db.scalar(select(NoDataPeriod.period_id).where(
                    NoDataPeriod.trip_code == row.trip_code, NoDataPeriod.last_reading_at == anchor)) is not None:
                continue  # this loss of data was already declared (and has since been closed)
            alert = Alert(
                alert_code=_next_code(db), alert_type=AlertType.CONNECTION_LOST.value, level=None,
                vehicle_code=row.vehicle_code, trip_code=row.trip_code, reading_recorded_at=anchor,
                temperature_c=None, raised_at=now, status=AlertStatus.NEW.value,
            )
            db.add(alert)
            db.flush()
            started = last_received + NO_DATA_AFTER
            db.add(NoDataPeriod(
                vehicle_code=row.vehicle_code, trip_code=row.trip_code, last_reading_at=anchor,
                last_received_at=last_received, started_at=started, detected_at=now, alert_code=alert.alert_code,
            ))
            db.flush()
            declared.append(Declared(row.trip_code, row.vehicle_code, alert.alert_code, anchor, started))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return declared


@dataclass
class Recovery:
    transport_resumed: bool = False
    data_current: bool = False


def on_reading_stored(db: Session, trip_code: str, recorded_at: datetime, received_at: datetime) -> Recovery:
    """Called by intake inside its transaction, after the reading is stored and classified."""
    result = Recovery()
    period = db.scalar(select(NoDataPeriod).where(NoDataPeriod.trip_code == trip_code, NoDataPeriod.ended_at.is_(None)))
    if period is None:
        return result
    if period.transport_resumed_at is None:
        period.transport_resumed_at = received_at
        period.transport_resumed_reading_at = recorded_at
        result.transport_resumed = True
    # Current data: newer than the anchor and less than 3 minutes old when received
    # (min(recorded, received) > received - 3 min, i.e. recorded > received - 3 min).
    if recorded_at > as_utc(period.last_reading_at) and recorded_at > received_at - NO_DATA_AFTER:
        # Never before the declaration (a test clock or a slow intake could make received_at earlier).
        period.ended_at = max(received_at, as_utc(period.detected_at))
        period.recovered_reading_at = recorded_at
        result.data_current = True
    return result


# --- read side --------------------------------------------------------------------------------


class NoDataInfo(BaseModel):
    period_id: int
    last_reading_at: str
    started_at: str
    detected_at: str
    transport_resumed_at: str | None
    ended_at: str | None
    recovered_reading_at: str | None
    gap_filled: bool  # buffered readings sent later left no gap >= 3 minutes at the declared point (B3)


def _iso(value) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


def gap_filled(db: Session, period: NoDataPeriod) -> bool:
    previous, following = straddle(db, period.trip_code, as_utc(period.last_reading_at) + NO_DATA_AFTER)
    return previous is not None and following is not None and following - previous < NO_DATA_AFTER


def info(db: Session, period: NoDataPeriod | None) -> NoDataInfo | None:
    if period is None:
        return None
    return NoDataInfo(
        period_id=period.period_id, last_reading_at=_iso(period.last_reading_at), started_at=_iso(period.started_at),
        detected_at=_iso(period.detected_at), transport_resumed_at=_iso(period.transport_resumed_at),
        ended_at=_iso(period.ended_at), recovered_reading_at=_iso(period.recovered_reading_at),
        gap_filled=gap_filled(db, period),
    )


def open_periods(db: Session, trip_codes: list[str]) -> dict[str, NoDataPeriod]:
    if not trip_codes:
        return {}
    return {p.trip_code: p for p in db.scalars(select(NoDataPeriod).where(
        NoDataPeriod.ended_at.is_(None), NoDataPeriod.trip_code.in_(trip_codes)))}


def periods_by_alert(db: Session, alert_codes: list[str]) -> dict[str, NoDataPeriod]:
    if not alert_codes:
        return {}
    return {p.alert_code: p for p in db.scalars(select(NoDataPeriod).where(NoDataPeriod.alert_code.in_(alert_codes)))}


def current_status(latest_status: str | None, period: NoDataPeriod | None) -> str | None:
    """Status of the trip now: No Data while a period is open, otherwise its latest reading's status."""
    return TemperatureStatus.NO_DATA.value if period is not None else latest_status


# --- background timer -------------------------------------------------------------------------


def check_once() -> list[Declared]:
    with SessionLocal() as db:
        declared = check(db)
    for item in declared:
        logger.warning("No Data: trip %s received nothing since %s; alert %s raised",
                       item.trip_code, (item.started_at - NO_DATA_AFTER).isoformat(), item.alert_code)
    return declared


async def run_forever(interval_seconds: int, startup_grace_seconds: int) -> None:
    # Wait about one sampling cycle after startup, so readings buffered while the backend was down
    # can arrive before the first check (approved: 60 s).
    await asyncio.sleep(startup_grace_seconds)
    while True:
        try:
            await asyncio.to_thread(check_once)
        except Exception:  # noqa: BLE001 - keep checking; the error is in the backend log
            logger.exception("No Data check failed")
        await asyncio.sleep(interval_seconds)
