"""P4.2 Classify Temperature Status (FR10, BRULE05; Data Dictionary 5.2.3).

Thresholds come from D9 (preloaded from BRULE05):
    Normal    0 <= T <= 5
    Warning   5 < T <= 8   or  -2 <= T < 0
    Critical  T > 8  or  T < -2  or  Warning lasting continuously >= 15 minutes

Algorithm 5.2.3 d, applied to each valid reading of a trip in time order:
    1. preliminary status from the thresholds;
    2. previous state = status and "status since" of the trip's previous reading;
       - no previous state (first reading of the trip) or previous "No Data": take the preliminary
         status, status since = this reading's time;
       - preliminary Critical: Critical;
       - preliminary Warning and (previous Critical, or previous Warning since >= 15 minutes):
         Critical (so Critical is kept through Warning readings and only ends at a Normal one);
       - otherwise: the preliminary status;
    3. when the status changes, status since = this reading's time.
Steps 6-8 of 5.2.3 d (creating alerts) belong to FR11 and are not done here.

Decisions confirmed for Step 7:
- the previous state is tracked per trip (vehicle + trip code), never carried across trips;
- the 15 minutes are checked only when a reading is processed (recorded time - status since),
  there is no timer; a gap between readings does not interrupt Warning;
- a late or out-of-order reading is placed by its recording time, and the readings after it in
  the same trip are recomputed. Only the two derived columns change; raw data is never touched.

Rule B3 (FR12, Step 11.2) - the "previous status = No Data" branch of 5.2.3 d step 3:
No Data is a status *declared* by P4.3 (no_data_periods), not any gap in the data. For each
declared period with anchor L (recording time of the trip's latest reading when it was declared)
let S = L + 3 minutes, fixed forever. Let (p, r) be the two consecutive readings of the trip around
S (p < S <= r). If r - p >= 3 minutes, r is classified as coming after No Data (preliminary status,
status since = r). Otherwise the declared gap has been filled by readings sent late and nothing
changes. Undeclared gaps keep the Step 7 behaviour, so trips without periods (all data stored
before Step 11.2) are classified exactly as before.
The result depends only on the stored readings and the anchors, never on arrival order: a period
is only created when no reading is recorded at or after its S, and a new reading is recomputed
together with every later reading of its trip.
"""
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.routing.presenter import as_utc
from app.telemetry.models import NO_DATA_AFTER, NoDataPeriod, TemperatureReading, TemperatureStatus, TemperatureThreshold

Status = TemperatureStatus


@dataclass(frozen=True)
class Thresholds:
    normal_min_c: float
    normal_max_c: float
    warning_min_c: float
    warning_max_c: float
    warning_to_critical: timedelta

    @classmethod
    def from_row(cls, row: TemperatureThreshold) -> "Thresholds":
        return cls(row.normal_min_c, row.normal_max_c, row.warning_min_c, row.warning_max_c,
                   timedelta(minutes=row.warning_to_critical_minutes))


# D9 preload: BRULE05 (BRD Table 17) and Data Dictionary 2.4 ("Thời lượng Warning chuyển Critical = 15").
BRULE05_ROW = {
    "threshold_code": "BRULE05",
    "product_group": "Rau củ và thịt tươi (bộ ngưỡng chung của MVP)",
    "normal_min_c": 0.0,
    "normal_max_c": 5.0,
    "warning_min_c": -2.0,
    "warning_max_c": 8.0,
    "warning_to_critical_minutes": 15,
    "source": "BRULE05 – BRD Bảng 17; Từ điển dữ liệu 2.4, 5.2.3",
}


@dataclass(frozen=True)
class State:
    status: Status
    since: datetime


def preliminary(temperature: float, limits: Thresholds) -> Status:
    """Step 1: status from the thresholds alone. Bounds are inclusive exactly as BRULE05 states."""
    if limits.normal_min_c <= temperature <= limits.normal_max_c:
        return Status.NORMAL
    if limits.warning_min_c <= temperature <= limits.warning_max_c:
        return Status.WARNING
    return Status.CRITICAL


def next_state(previous: State | None, temperature: float, recorded_at: datetime, limits: Thresholds) -> State:
    """Steps 2-5 of Data Dictionary 5.2.3 d for one reading."""
    first = preliminary(temperature, limits)
    if previous is None or previous.status is Status.NO_DATA:
        return State(first, recorded_at)
    if first is Status.CRITICAL:
        status = Status.CRITICAL
    elif first is Status.WARNING and (
        previous.status is Status.CRITICAL
        or (previous.status is Status.WARNING and recorded_at - previous.since >= limits.warning_to_critical)
    ):
        status = Status.CRITICAL
    else:
        status = first
    return State(status, previous.since if status is previous.status else recorded_at)


def breaks(previous_at: datetime | None, recorded_at: datetime, anchors: Iterable[datetime]) -> bool:
    """Rule B3: does the reading at `recorded_at` come right after a declared No Data period?"""
    if previous_at is None or recorded_at - previous_at < NO_DATA_AFTER:
        return False
    return any(previous_at < anchor <= recorded_at for anchor in anchors)


def classify_series(
    points: Iterable[tuple[datetime, float]], limits: Thresholds, previous: State | None = None,
    *, anchors: Iterable[datetime] = (), previous_at: datetime | None = None,
) -> list[State]:
    """Classify (recorded_at, temperature) points of one trip, which must be in time order.

    `anchors` are the fixed points S of the trip's declared No Data periods (rule B3).
    """
    anchors = list(anchors)
    states = []
    for recorded_at, temperature in points:
        base = State(Status.NO_DATA, recorded_at) if breaks(previous_at, recorded_at, anchors) else previous
        previous = next_state(base, temperature, recorded_at, limits)
        previous_at = recorded_at
        states.append(previous)
    return states


# --- D6 / D9 access -------------------------------------------------------------------------


def load_thresholds(db: Session) -> Thresholds:
    row = db.get(TemperatureThreshold, BRULE05_ROW["threshold_code"])
    if row is None:
        raise RuntimeError("Thiếu ngưỡng nhiệt độ BRULE05 trong D9; khởi động lại backend để nạp sẵn.")
    return Thresholds.from_row(row)


def seed_thresholds(db: Session) -> bool:
    """Preload D9 once. An existing row is never overwritten."""
    if db.get(TemperatureThreshold, BRULE05_ROW["threshold_code"]) is not None:
        return False
    db.add(TemperatureThreshold(**BRULE05_ROW))
    db.commit()
    return True


def _as_datetime(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):  # aggregate results may come back as text from SQLite
        value = datetime.fromisoformat(value)
    return as_utc(value)


def anchors(db: Session, trip_code: str) -> list[datetime]:
    """Fixed points S = L + 3 minutes of the trip's declared No Data periods (rule B3)."""
    return sorted(as_utc(at) + NO_DATA_AFTER for at in db.scalars(
        select(NoDataPeriod.last_reading_at).where(NoDataPeriod.trip_code == trip_code)))


def straddle(db: Session, trip_code: str, point: datetime) -> tuple[datetime | None, datetime | None]:
    """Recording times of the trip's consecutive readings p < point <= r (either may be missing)."""
    trip = TemperatureReading.trip_code == trip_code
    before = db.scalar(select(func.max(TemperatureReading.recorded_at)).where(trip, TemperatureReading.recorded_at < point))
    after = db.scalar(select(func.min(TemperatureReading.recorded_at)).where(trip, TemperatureReading.recorded_at >= point))
    return _as_datetime(before), _as_datetime(after)


def last_break_before(db: Session, trip_code: str, at: datetime) -> datetime | None:
    """Recording time of the latest reading at or before `at` classified as coming after No Data."""
    found = None
    for anchor in anchors(db, trip_code):
        if anchor > at:
            continue
        previous, following = straddle(db, trip_code, anchor)
        if previous is not None and following is not None and following <= at and following - previous >= NO_DATA_AFTER:
            found = following if found is None else max(found, following)
    return found


def _stored_state(reading: TemperatureReading) -> State | None:
    if reading.temperature_status is None or reading.status_since is None:
        return None
    return State(Status(reading.temperature_status), as_utc(reading.status_since))


@dataclass
class Reclassified:
    previous: State | None  # state of the reading just before the first recomputed one
    first: State | None  # state of the first recomputed reading (the new one, when called by ingest)
    changed: int  # readings whose stored status or "status since" was set or changed


def reclassify_from(db: Session, trip_code: str, start: datetime | None, limits: Thresholds | None = None) -> Reclassified:
    """Recompute the derived status of the trip's readings at or after `start` (all if None).

    Pending rows must be flushed first. Does not commit: the caller commits together with the
    reading it added, so a reading is never stored without its status.
    """
    limits = limits or load_thresholds(db)
    trip_anchors = anchors(db, trip_code)  # rule B3
    previous, previous_at = None, None
    query = select(TemperatureReading).where(TemperatureReading.trip_code == trip_code)
    if start is not None:
        before = db.scalar(
            query.where(TemperatureReading.recorded_at < start).order_by(TemperatureReading.recorded_at.desc()).limit(1)
        )
        previous = _stored_state(before) if before is not None else None
        if before is not None and previous is None:  # earlier rows not classified yet: do the whole trip
            return reclassify_from(db, trip_code, None, limits)
        previous_at = as_utc(before.recorded_at) if before is not None else None
        query = query.where(TemperatureReading.recorded_at >= start)
    first_previous, first, changed = previous, None, 0
    for reading in db.scalars(query.order_by(TemperatureReading.recorded_at)):
        recorded_at = as_utc(reading.recorded_at)
        base = State(Status.NO_DATA, recorded_at) if breaks(previous_at, recorded_at, trip_anchors) else previous
        state = next_state(base, reading.temperature_c, recorded_at, limits)
        first = first or state
        if _stored_state(reading) != state:
            reading.temperature_status = state.status.value
            reading.status_since = state.since
            changed += 1
        previous, previous_at = state, recorded_at
    return Reclassified(first_previous, first, changed)


def backfill(db: Session) -> dict[str, int]:
    """Classify readings stored before FR10 existed (status still empty). Safe to run again."""
    trips = list(db.scalars(
        select(TemperatureReading.trip_code).where(TemperatureReading.temperature_status.is_(None)).distinct()
    ))
    if not trips:
        return {}
    limits = load_thresholds(db)
    done = {trip: reclassify_from(db, trip, None, limits).changed for trip in sorted(trips)}
    db.commit()
    return done
