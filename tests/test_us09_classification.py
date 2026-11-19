"""US09 / FR10: temperature status classification (BRULE05, Data Dictionary 5.2.3). TC18, TC33.

All tests run on the throwaway test database from conftest; nothing touches database/freshtrack.db.
"""
import json
import random
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, func, inspect, select

from app import migrations
from app.db import Base, SessionLocal, engine
from app.routing.models import Trip
from app.routing.presenter import as_utc
from app.routing.trips import VIETNAM, today_in_vietnam
from app.telemetry import classification
from app.telemetry.classification import (
    BRULE05_ROW, State, Status, Thresholds, classify_series, next_state, preliminary, reclassify_from,
)
from app.telemetry.ingest import Result, ingest
from app.telemetry.models import TemperatureReading, TemperatureThreshold
from app.telemetry.mqtt_listener import MqttListener
from sqlalchemy.orm import sessionmaker

COORDINATOR, MONITOR, DRIVER, MANAGER, ADMIN = "dieuphoi01", "giamsat01", "taixe01", "quanly01", "quantri01"
DEVICE = {"X-Device-Key": "test-device-key", "Content-Type": "application/json"}
LIMITS = Thresholds(0.0, 5.0, -2.0, 8.0, timedelta(minutes=15))
T0 = datetime(2026, 11, 13, 1, 0, tzinfo=UTC)
N, W, C = Status.NORMAL, Status.WARNING, Status.CRITICAL


def at(minutes: float = 0, seconds: float = 0) -> datetime:
    return T0 + timedelta(minutes=minutes, seconds=seconds)


def run(*points: tuple[float, float]) -> list[State]:
    """points: (minute offset, temperature)."""
    return classify_series([(at(m), t) for m, t in points], LIMITS)


# --- TC33: boundaries (Data Dictionary 5.2.3 c) --------------------------------------------------

BOUNDARIES = [(-2.1, C), (-2.0, W), (-0.1, W), (0.0, N), (5.0, N), (5.1, W), (8.0, W), (8.1, C)]
OTHER_VALUES = [(-30.0, C), (-3.5, C), (-1.0, W), (2.5, N), (6.5, W), (10.5, C), (50.0, C), (4.999, N), (5.001, W), (-1.999, W), (-2.001, C)]


@pytest.mark.parametrize(("temperature", "expected"), BOUNDARIES + OTHER_VALUES)
def test_tc33_preliminary_status_on_and_around_every_boundary(temperature, expected):
    assert preliminary(temperature, LIMITS) is expected
    # The first reading of a trip takes the preliminary status, starting at its own time.
    assert next_state(None, temperature, at(), LIMITS) == State(expected, at())


def test_brule05_preload_matches_the_documented_thresholds():
    assert Thresholds.from_row(TemperatureThreshold(**BRULE05_ROW)) == LIMITS


# --- Warning lasting 15 minutes becomes Critical (BRULE05, 5.2.3 b/d) ---------------------------


def test_warning_for_14_minutes_59_seconds_stays_warning():
    states = classify_series([(at(0), 6.0), (at(14, 59), 6.0)], LIMITS)
    assert states == [State(W, at(0)), State(W, at(0))]


def test_warning_for_exactly_15_minutes_becomes_critical_at_that_reading():
    states = classify_series([(at(0), 6.0), (at(14, 59), 6.0), (at(15), 6.0)], LIMITS)
    assert states[-1] == State(C, at(15))  # status changed, so "since" is this reading's time


def test_warning_duration_counts_from_the_first_warning_reading_at_one_minute_cadence():
    states = run(*[(m, 6.5) for m in range(16)])
    assert [s.status for s in states] == [W] * 15 + [C]
    assert all(s.since == at(0) for s in states[:15])


def test_warning_on_both_sides_of_normal_counts_as_one_continuous_warning():
    # -1 °C and 6 °C are both Warning in BRULE05, so the duration is not reset between them.
    assert [s.status for s in run((0, -1.0), (7, 6.0), (15, -0.5))] == [W, W, C]


def test_return_to_normal_resets_the_warning_duration():
    states = run((0, 6.0), (10, 3.0), (12, 6.0), (26, 6.0), (27, 6.0))
    assert [s.status for s in states] == [W, N, W, W, C]
    assert states[3].since == at(12)


def test_a_gap_between_readings_does_not_interrupt_warning():
    # Approved for Step 7: no BRULE06/FR12 gap rule inside FR10. Reported as a documentation gap.
    assert [s.status for s in run((0, 6.0), (20, 6.0))] == [W, C]


# --- Critical is kept through Warning and ends only at Normal (5.2.3 d) -------------------------


def test_critical_from_temperature_is_kept_while_readings_stay_warning():
    states = run((0, 3.0), (1, 9.0), (2, 7.0), (3, -1.5), (4, 4.0))
    assert [s.status for s in states] == [N, C, C, C, N]
    assert states[1].since == states[2].since == states[3].since == at(1)
    assert states[4].since == at(4)


def test_critical_from_duration_is_kept_then_normal_restarts_the_count():
    states = run(*[(m, 6.0) for m in range(16)], (16, 7.5), (17, 2.0), (18, 6.0), (32, 6.0), (33, 6.0))
    assert [s.status for s in states[15:]] == [C, C, N, W, W, C]
    assert states[18].since == at(18)


def test_critical_reading_is_critical_whatever_came_before():
    assert [s.status for s in run((0, 2.0), (1, -2.5), (2, 2.0), (3, 8.5))] == [N, C, N, C]


def test_first_reading_of_trip_starts_its_own_state():
    assert run((0, 6.0)) == [State(W, at(0))]
    assert run((0, 12.0)) == [State(C, at(0))]
    assert run((0, 1.0), (1, 2.0)) == [State(N, at(0)), State(N, at(0))]


def test_previous_no_data_restarts_from_the_preliminary_status():
    # The No Data branch of 5.2.3 d; FR10 never writes No Data itself (FR12 is a later step).
    previous = State(Status.NO_DATA, at(0))
    assert next_state(previous, 6.0, at(30), LIMITS) == State(W, at(30))
    assert next_state(State(C, at(0)), 6.0, at(1), LIMITS) == State(C, at(0))


# --- Through the real intake (HTTP, MQTT) --------------------------------------------------------


@pytest.fixture
def trips(login):
    coordinator = login(COORDINATOR)
    plan = coordinator.post("/api/routing/plans").json()
    confirmed = coordinator.post(f"/api/routing/plans/{plan['plan_id']}/confirm", json={"shift_date": today_in_vietnam().isoformat()})
    assert confirmed.status_code == 201, confirmed.text
    return {t["vehicle_code"]: t["trip_code"] for t in confirmed.json()["confirmation"]["trips"]}


@pytest.fixture
def base():
    """A whole minute 30 minutes ago, inside today's shift (so every reading has a trip)."""
    start = (datetime.now(VIETNAM) - timedelta(minutes=30)).replace(second=0, microsecond=0)
    if start.date() != today_in_vietnam():
        pytest.skip("Needs 30 minutes of today's shift; run again after 00:30 Vietnam time.")
    return start


def send(client, vehicle, temperature, when):
    return client.post("/api/telemetry/readings", headers=DEVICE,
                       content=json.dumps({"ma_xe": vehicle, "nhiet_do": temperature, "thoi_diem": when.isoformat()}))


def stored(trip_code):
    with SessionLocal() as db:
        rows = db.scalars(select(TemperatureReading).where(TemperatureReading.trip_code == trip_code).order_by(TemperatureReading.recorded_at))
        return [(as_utc(r.recorded_at), r.temperature_c, r.temperature_status, as_utc(r.status_since)) for r in rows]


def expected(points):
    points = sorted(points)
    return [(when.astimezone(UTC), t, s.status.value, s.since.astimezone(UTC))
            for (when, t), s in zip(points, classify_series(points, LIMITS), strict=True)]


def test_tc18_each_valid_reading_is_classified_and_shown_by_the_api(trips, client, login, base):
    vehicle, trip_code = next(iter(trips.items()))
    points = [(base + timedelta(minutes=m), t) for m, t in enumerate([3.0, 5.5, 9.0, 7.0, 2.0])]
    for when, t in points:
        assert send(client, vehicle, t, when).status_code == 201

    assert stored(trip_code) == expected(points)
    monitor = login(MONITOR)
    readings = monitor.get(f"/api/telemetry/trips/{trip_code}/readings").json()
    assert [r["status"] for r in readings] == ["Normal", "Warning", "Critical", "Critical", "Normal"]
    assert datetime.fromisoformat(readings[3]["status_since"]) == points[2][0]
    summary = {t["trip_code"]: t for t in monitor.get("/api/telemetry/trips").json()}
    assert summary[trip_code]["current_status"] == "Normal"
    assert datetime.fromisoformat(summary[trip_code]["current_status_since"]) == points[4][0]
    other = next(code for code in trips.values() if code != trip_code)
    assert summary[other]["current_status"] is None and summary[other]["current_status_since"] is None


def test_tc33_every_boundary_through_http(trips, client, base):
    vehicle, trip_code = next(iter(trips.items()))
    # A Normal reading before each boundary value, so the expected status is the preliminary one.
    values = [v for value, _ in BOUNDARIES for v in (2.5, value)]
    for minute, value in enumerate(values):
        assert send(client, vehicle, value, base + timedelta(minutes=minute)).status_code == 201
    statuses = [row[2] for row in stored(trip_code)][1::2]
    assert statuses == [status.value for _, status in BOUNDARIES]


def test_warning_15_minutes_through_http(trips, client, base):
    vehicle, trip_code = next(iter(trips.items()))
    send(client, vehicle, 6.0, base)
    send(client, vehicle, 6.0, base + timedelta(minutes=14, seconds=59))
    assert [r[2] for r in stored(trip_code)] == ["Warning", "Warning"]
    send(client, vehicle, 6.0, base + timedelta(minutes=15))
    assert stored(trip_code)[-1][2:] == ("Critical", (base + timedelta(minutes=15)).astimezone(UTC))


def test_trips_are_classified_independently(trips, client, base):
    (a, trip_a), (b, trip_b), (c, trip_c) = list(trips.items())[:3]
    for minute in range(16):
        when = base + timedelta(minutes=minute)
        send(client, a, 6.0, when)
        send(client, b, 3.0, when)
        if minute >= 10:
            send(client, c, 6.0, when)
    assert stored(trip_a)[-1][2] == "Critical"
    assert {r[2] for r in stored(trip_b)} == {"Normal"}
    assert {r[2] for r in stored(trip_c)} == {"Warning"}  # only 5 minutes of Warning


def test_status_is_not_carried_from_one_trip_to_the_next_trip_of_the_same_vehicle(trips, login):
    """Same vehicle, today's trip and tomorrow's trip: Warning across midnight is not added up."""
    coordinator = login(COORDINATOR)
    plan = coordinator.post("/api/routing/plans").json()
    tomorrow = today_in_vietnam() + timedelta(days=1)
    confirmed = coordinator.post(f"/api/routing/plans/{plan['plan_id']}/confirm", json={"shift_date": tomorrow.isoformat()})
    assert confirmed.status_code == 201, confirmed.text
    next_trips = {t["vehicle_code"]: t["trip_code"] for t in confirmed.json()["confirmation"]["trips"]}
    vehicle = next(v for v in trips if v in next_trips)
    midnight = datetime.combine(tomorrow, datetime.min.time(), VIETNAM)
    # Written directly: these times are in the future, which the intake (rightly) refuses.
    with SessionLocal() as db:
        for minute in range(-10, 7):
            trip = trips[vehicle] if minute < 0 else next_trips[vehicle]
            db.add(TemperatureReading(vehicle_code=vehicle, recorded_at=(midnight + timedelta(minutes=minute)).astimezone(UTC),
                                      trip_code=trip, temperature_c=6.0))
            db.flush()
            reclassify_from(db, trip, (midnight + timedelta(minutes=minute)).astimezone(UTC))
        db.commit()
    assert {r[2] for r in stored(trips[vehicle])} == {"Warning"}
    assert [r[2] for r in stored(next_trips[vehicle])] == ["Warning"] * 7  # 16 minutes in a row, but 2 trips


def test_duplicate_does_not_change_status(trips, client, base):
    vehicle, trip_code = next(iter(trips.items()))
    send(client, vehicle, 6.0, base)
    send(client, vehicle, 6.0, base + timedelta(minutes=15))
    before = stored(trip_code)
    response = send(client, vehicle, 6.0, base)
    assert response.status_code == 200 and response.json()["result"] == "duplicate"
    conflict = send(client, vehicle, 9.5, base + timedelta(minutes=15))
    assert conflict.status_code == 409
    assert stored(trip_code) == before


def test_late_reading_recomputes_the_later_readings_of_its_trip(trips, client, base):
    (vehicle, trip_code), (other, other_trip) = list(trips.items())[:2]
    send(client, vehicle, 6.0, base)
    send(client, vehicle, 6.0, base + timedelta(minutes=16))
    send(client, other, 6.0, base)
    send(client, other, 6.0, base + timedelta(minutes=16))
    assert stored(trip_code)[-1][2] == "Critical"
    other_before = stored(other_trip)

    with SessionLocal() as db:  # a Normal reading that was measured at minute 8 but arrives last
        outcome = ingest(db, {"ma_xe": vehicle, "nhiet_do": 3.0, "thoi_diem": (base + timedelta(minutes=8)).isoformat()}, "http")
    assert outcome.result is Result.ACCEPTED
    assert (outcome.status, outcome.previous_status, outcome.later_changed) == ("Normal", "Warning", 1)

    minute = lambda m: (base + timedelta(minutes=m)).astimezone(UTC)  # noqa: E731
    assert stored(trip_code) == [
        (minute(0), 6.0, "Warning", minute(0)),
        (minute(8), 3.0, "Normal", minute(8)),
        (minute(16), 6.0, "Warning", minute(16)),
    ]
    assert stored(other_trip) == other_before


def test_out_of_order_arrival_gives_the_same_result_as_time_order(trips, client, base):
    vehicle, trip_code = next(iter(trips.items()))
    temperatures = [3, 4, 6, 6.5, 7, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 7, 4, 9, 7, 2, -1, -2.5, 0]
    points = [(base + timedelta(minutes=m), float(t)) for m, t in enumerate(temperatures)]
    shuffled = points[:]
    random.Random(38).shuffle(shuffled)
    for when, t in shuffled:
        assert send(client, vehicle, t, when).status_code == 201
    assert stored(trip_code) == expected(points)


def test_mqtt_readings_are_classified_by_the_same_intake(trips, base):
    vehicle, trip_code = next(iter(trips.items()))
    listener = MqttListener("127.0.0.1", 1, "u", "p")  # never started: messages handed in directly
    for minute in range(16):
        payload = {"ma_xe": vehicle, "nhiet_do": 7.5, "thoi_diem": (base + timedelta(minutes=minute)).isoformat()}
        outcome = listener.handle(f"freshtrack/temperature/{vehicle}", json.dumps(payload).encode())
    assert outcome.result is Result.ACCEPTED and outcome.status == "Critical"
    assert [r[2] for r in stored(trip_code)] == ["Warning"] * 15 + ["Critical"]


def test_classification_reads_thresholds_from_d9(trips, client, base):
    vehicle, trip_code = next(iter(trips.items()))
    with SessionLocal() as db:
        db.get(TemperatureThreshold, "BRULE05").normal_max_c = 4.0
        db.commit()
    send(client, vehicle, 4.5, base)
    assert stored(trip_code)[0][2] == "Warning"


# --- D9 and the API ------------------------------------------------------------------------------


@pytest.mark.parametrize("user", [COORDINATOR, MONITOR, MANAGER])
def test_thresholds_are_readable_by_f4_viewers(login, user):
    response = login(user).get("/api/telemetry/thresholds")
    assert response.status_code == 200
    assert response.json() == [BRULE05_ROW]


@pytest.mark.parametrize("user", [DRIVER, ADMIN])
def test_thresholds_follow_f4_permissions(login, user):
    assert login(user).get("/api/telemetry/thresholds").status_code == 403


def test_thresholds_are_read_only(client, login):
    assert client.get("/api/telemetry/thresholds").status_code == 401
    monitor = login(MONITOR)
    for method in ("post", "put", "patch", "delete"):
        assert getattr(monitor, method)("/api/telemetry/thresholds").status_code == 405


def test_seed_does_not_overwrite_an_existing_threshold_row():
    with SessionLocal() as db:
        db.get(TemperatureThreshold, "BRULE05").warning_to_critical_minutes = 20
        db.commit()
        assert classification.seed_thresholds(db) is False
        assert db.get(TemperatureThreshold, "BRULE05").warning_to_critical_minutes == 20


def test_database_rejects_an_unknown_status_value(trips):
    vehicle = next(iter(trips))
    with engine.connect() as connection, pytest.raises(Exception, match="CHECK constraint failed"):
        connection.exec_driver_sql(
            "INSERT INTO temperature_readings (vehicle_code, recorded_at, trip_code, temperature_c, temperature_status) "
            "VALUES (?, '2026-01-01 00:00:00', ?, 3.0, 'Hot')", (vehicle, trips[vehicle]))


def test_classification_never_writes_no_data():
    """FR10 only produces Normal, Warning and Critical; No Data is FR12 (a later step).
    (The Step 7 check "no alert table yet" was replaced in Step 8, which adds D7 by design.)"""
    for temperature in (-30.0, -2.0, 0.0, 5.0, 8.0, 50.0):
        assert next_state(None, temperature, at(), LIMITS).status is not Status.NO_DATA


# --- Migration of a database created before Step 7 -----------------------------------------------

_LEGACY_READINGS_DDL = """
CREATE TABLE temperature_readings (
    vehicle_code VARCHAR(20) NOT NULL,
    recorded_at DATETIME NOT NULL,
    trip_code VARCHAR(30) NOT NULL,
    temperature_c FLOAT NOT NULL,
    PRIMARY KEY (vehicle_code, recorded_at),
    CONSTRAINT ck_temperature_range CHECK (temperature_c BETWEEN -30.0 AND 50.0)
)"""
_LEGACY_ROWS = [  # as Step 6 stored them: UTC without offset
    ("XE01", "2026-11-13 01:00:00.000000", "CX20261113-XE01", 2.8),
    ("XE01", "2026-11-13 01:01:00.000000", "CX20261113-XE01", 5.0),
    ("XE01", "2026-11-13 01:02:00.000000", "CX20261113-XE01", 5.4),
    ("XE01", "2026-11-13 01:17:00.000000", "CX20261113-XE01", 6.0),
    ("XE02", "2026-11-13 01:00:00.000000", "CX20261113-XE02", 9.1),
    ("XE02", "2026-11-13 01:01:00.000000", "CX20261113-XE02", 7.9),
]


def test_migration_adds_status_keeps_raw_data_and_can_run_again(tmp_path):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as raw:
        raw.execute(_LEGACY_READINGS_DDL)
        raw.executemany("INSERT INTO temperature_readings VALUES (?, ?, ?, ?)", _LEGACY_ROWS)
    legacy = create_engine(f"sqlite:///{path.as_posix()}")
    Session = sessionmaker(bind=legacy, autoflush=False, expire_on_commit=False)

    def upgrade_once():
        Base.metadata.create_all(legacy)  # adds the other tables, leaves the existing one as is
        changes = migrations.upgrade(legacy)
        with Session() as db:
            classification.seed_thresholds(db)
            return changes, classification.backfill(db)

    changes, classified = upgrade_once()
    assert {"temperature_readings.temperature_status", "temperature_readings.status_since"} <= set(changes)
    assert classified == {"CX20261113-XE01": 4, "CX20261113-XE02": 2}
    with sqlite3.connect(path) as raw:
        rows = raw.execute("SELECT vehicle_code, recorded_at, trip_code, temperature_c, temperature_status, status_since "
                           "FROM temperature_readings ORDER BY vehicle_code, recorded_at").fetchall()
        assert raw.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert [row[:4] for row in rows] == _LEGACY_ROWS  # raw data unchanged, same count
    assert [row[4] for row in rows] == ["Normal", "Normal", "Warning", "Critical", "Critical", "Critical"]
    assert rows[3][5].startswith("2026-11-13 01:17:00") and rows[5][5].startswith("2026-11-13 01:00:00")

    assert upgrade_once() == ([], {})  # second run: nothing to do
    with sqlite3.connect(path) as raw:
        assert raw.execute("SELECT vehicle_code, recorded_at, trip_code, temperature_c, temperature_status, status_since "
                           "FROM temperature_readings ORDER BY vehicle_code, recorded_at").fetchall() == rows
    columns = {c["name"] for c in inspect(legacy).get_columns("temperature_readings")}
    assert {"temperature_status", "status_since"} <= columns
    legacy.dispose()


def test_after_startup_no_reading_is_left_unclassified(trips, client, base):
    vehicle, _ = next(iter(trips.items()))
    send(client, vehicle, 3.0, base)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(TemperatureReading).where(TemperatureReading.temperature_status.is_(None))) == 0
        assert db.scalar(select(func.count()).select_from(Trip)) >= 1
