"""US10 / FR11: alerts created from status changes. TC19, TC20, TC36, plus late readings,
concurrent MQTT/HTTP writes and transaction failures. Test database only."""
import json
import random
import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from alerts_common import (
    ADMIN, COORDINATOR, DRIVER, MANAGER, MONITOR, alerts, base_minute, confirm_today, keys, post, put, record, utc,
)
from app.alerts import service
from app.alerts.models import Alert, AlertStatus
from app.db import SessionLocal
from app.main import app
from app.routing.presenter import as_utc
from app.telemetry import ingest as ingest_module
from app.telemetry.classification import BRULE05_ROW, Thresholds, classify_series
from app.telemetry.ingest import Result, error_log_path, ingest
from app.telemetry.models import TemperatureReading
from app.telemetry.mqtt_listener import MqttListener

LIMITS = Thresholds(0.0, 5.0, -2.0, 8.0, timedelta(minutes=15))


@pytest.fixture
def trips(login):
    return confirm_today(login)


@pytest.fixture
def base():
    return base_minute(40)


def at(base, minute: float) -> datetime:
    return base + timedelta(minutes=minute)


def series(vehicle, base, temperatures, client=None):
    for minute, value in enumerate(temperatures):
        response = post(client, vehicle, value, at(base, minute)) if client else None
        if client:
            assert response.status_code == 201, response.text
        else:
            assert put(vehicle, value, at(base, minute)).result is Result.ACCEPTED


def expected_events(points):
    """(time, level) of every status change into Warning/Critical, from the Step 7 classifier."""
    points = sorted(points)
    states = classify_series(points, LIMITS)
    events, previous = [], None
    for (when, _), state in zip(points, states, strict=True):
        if state.status.value in ("Warning", "Critical") and (previous is None or state.status != previous):
            events.append((utc(when), state.status.value))
        previous = state.status
    return events


def matching(trip):
    """Alerts whose triggering status change still exists in D6 (what the UI shows as matching)."""
    with SessionLocal() as db:
        readings = {as_utc(r.recorded_at): r for r in db.scalars(select(TemperatureReading).where(TemperatureReading.trip_code == trip))}
    rows = alerts(trip)
    return sorted(k for k, alert in zip(keys(rows), rows, strict=True)
                  if service.is_event(readings[k[0]]) and readings[k[0]].temperature_status == alert.level)


# --- TC19: an alert with vehicle, trip, level, temperature and time ---------------------------


def test_tc19_normal_warning_critical_creates_two_alerts_with_full_details(trips, client, base):
    vehicle, trip = next(iter(trips.items()))
    series(vehicle, base, [3.0, 6.0, 9.0], client)
    warning, critical = alerts(trip)
    assert (warning.level, warning.vehicle_code, warning.trip_code, warning.temperature_c) == ("Warning", vehicle, trip, 6.0)
    assert (critical.level, critical.temperature_c) == ("Critical", 9.0)
    assert [as_utc(a.reading_recorded_at) for a in (warning, critical)] == [utc(at(base, 1)), utc(at(base, 2))]
    assert {a.status for a in (warning, critical)} == {AlertStatus.NEW.value}
    assert all(a.raised_at is not None and a.alert_code.startswith("CB") for a in (warning, critical))
    # Warning -> Critical: a new Critical alert, linked to the Warning one of the same period.
    assert critical.related_alert_code == warning.alert_code and warning.related_alert_code is None


def test_warning_for_15_minutes_creates_a_linked_critical_alert(trips, base):
    vehicle, trip = next(iter(trips.items()))
    series(vehicle, base, [6.0] * 16)
    warning, critical = alerts(trip)
    assert keys([warning, critical]) == [(utc(at(base, 0)), "Warning"), (utc(at(base, 15)), "Critical")]
    assert critical.related_alert_code == warning.alert_code
    assert warning.status == AlertStatus.NEW.value  # the Warning alert is kept as it was


def test_normal_to_critical_has_no_link(trips, base):
    vehicle, trip = next(iter(trips.items()))
    series(vehicle, base, [3.0, 9.5])
    [critical] = alerts(trip)
    assert critical.level == "Critical" and critical.related_alert_code is None


# --- TC20: no alert for Normal, no duplicate while the status stays the same -------------------


def test_tc20_normal_readings_create_no_alert(trips, base):
    vehicle, trip = next(iter(trips.items()))
    series(vehicle, base, [0.0, 2.5, 5.0, 4.9, 3.3])
    assert alerts(trip) == []


def test_tc20_repeated_warning_and_kept_critical_create_one_alert_each(trips, base):
    vehicle, trip = next(iter(trips.items()))
    series(vehicle, base, [6.0, 6.5, 7.0, 9.0, 7.5, 6.0, -1.0])  # W W W C (C kept through W readings)
    assert [a.level for a in alerts(trip)] == ["Warning", "Critical"]


def test_critical_back_to_normal_creates_nothing_and_closes_nothing(trips, base, login):
    vehicle, trip = next(iter(trips.items()))
    series(vehicle, base, [9.0, 3.0, 3.1])
    [critical] = alerts(trip)
    assert critical.status == AlertStatus.NEW.value  # handling status is independent of temperature
    shown = login(MONITOR).get(f"/api/alerts/{critical.alert_code}").json()
    assert shown["trip_current_status"] == "Normal" and shown["status"] == "Mới"


def test_warning_normal_warning_are_two_separate_events(trips, base):
    vehicle, trip = next(iter(trips.items()))
    series(vehicle, base, [6.0, 3.0, 6.0, 9.0])
    first, second, critical = alerts(trip)
    assert [a.level for a in (first, second, critical)] == ["Warning", "Warning", "Critical"]
    # The Critical belongs to the second abnormal period, not to the first one.
    assert critical.related_alert_code == second.alert_code


def test_abnormal_first_reading_of_a_trip_creates_an_alert(trips, base):
    (a, trip_a), (b, trip_b) = list(trips.items())[:2]
    put(a, 6.2, at(base, 0))
    put(b, 10.0, at(base, 0))
    assert keys(alerts(trip_a)) == [(utc(at(base, 0)), "Warning")]
    assert keys(alerts(trip_b)) == [(utc(at(base, 0)), "Critical")]


def test_flapping_around_the_boundary_creates_one_alert_per_change(trips, base):
    # Documented limitation: no hysteresis rule exists in the documents, so none is added.
    vehicle, trip = next(iter(trips.items()))
    series(vehicle, base, [5.0, 5.1, 5.0, 5.1, 5.0, 5.1])
    assert [a.level for a in alerts(trip)] == ["Warning"] * 3


def test_duplicate_and_conflicting_records_create_no_alert(trips, client, base):
    vehicle, trip = next(iter(trips.items()))
    post(client, vehicle, 6.0, at(base, 0))
    assert post(client, vehicle, 6.0, at(base, 0)).json()["result"] == "duplicate"
    assert post(client, vehicle, 9.0, at(base, 0)).status_code == 409
    assert len(alerts(trip)) == 1


def test_trips_have_independent_alerts(trips, base):
    (a, trip_a), (b, trip_b), (c, trip_c) = list(trips.items())[:3]
    for minute in range(16):
        put(a, 6.0, at(base, minute))
        put(b, 3.0, at(base, minute))
        put(c, 9.0 if minute == 5 else 3.0, at(base, minute))
    assert [x.level for x in alerts(trip_a)] == ["Warning", "Critical"]
    assert alerts(trip_b) == []
    assert [x.level for x in alerts(trip_c)] == ["Critical"]


def test_mqtt_and_http_create_alerts_the_same_way(trips, base):
    vehicle, trip = next(iter(trips.items()))
    listener = MqttListener("127.0.0.1", 1, "u", "p")  # never started
    outcome = listener.handle(f"freshtrack/temperature/{vehicle}", json.dumps(record(vehicle, 8.5, at(base, 0))).encode())
    assert outcome.result is Result.ACCEPTED and len(outcome.alerts_created) == 1
    assert [a.level for a in alerts(trip)] == ["Critical"]


def test_tc36_alert_exists_as_soon_as_the_reading_is_stored(trips, client, login):
    vehicle, trip = next(iter(trips.items()))
    recorded = datetime.now(UTC).replace(microsecond=0)
    assert post(client, vehicle, 9.0, recorded).status_code == 201
    [shown] = login(MONITOR).get(f"/api/alerts?trip_code={trip}").json()
    delay = datetime.fromisoformat(shown["raised_at"]) - recorded
    assert timedelta(0) <= delay <= timedelta(minutes=2)  # NFR02: <= 5 min, design target <= 2 min


# --- Late and out-of-order readings ------------------------------------------------------------


def test_late_reading_keeps_old_alert_marks_it_and_adds_the_new_event(trips, base, login):
    vehicle, trip = next(iter(trips.items()))
    put(vehicle, 6.0, at(base, 0))
    put(vehicle, 6.0, at(base, 16))
    warning, critical = alerts(trip)
    with SessionLocal() as db:  # handling and escalation done before the late reading arrives
        service.acknowledge(db, critical.alert_code, "ND002", now=as_utc(critical.raised_at) + timedelta(minutes=12))
        db.execute(text("UPDATE alerts SET escalated_at = raised_at WHERE alert_code = :c"), {"c": critical.alert_code})
        db.commit()

    outcome = put(vehicle, 3.0, at(base, 8))  # Normal at minute 8, arriving last
    assert outcome.result is Result.ACCEPTED
    assert outcome.alerts_recomputed == [critical.alert_code] and len(outcome.alerts_created) == 1

    rows = {a.alert_code: a for a in alerts(trip)}
    assert len(rows) == 3  # nothing deleted
    old = rows[critical.alert_code]
    assert old.recomputed_at is not None
    assert (old.status, old.acknowledged_by, old.escalated_at) == ("Đã xác nhận", "ND002", critical.raised_at)
    new = rows[outcome.alerts_created[0]]
    assert (as_utc(new.reading_recorded_at), new.level, new.related_alert_code) == (utc(at(base, 16)), "Warning", None)
    assert new.raised_at > critical.raised_at  # its deadline counts from when it was actually created

    shown = {a["alert_code"]: a for a in login(MONITOR).get("/api/alerts?state=all").json()}
    assert shown[critical.alert_code]["event_matches"] is False and shown[critical.alert_code]["recomputed_at"]
    assert shown[warning.alert_code]["event_matches"] is True and shown[new.alert_code]["event_matches"] is True
    with SessionLocal() as db:  # escalation is not reported a second time
        assert service.escalate_overdue(db, now=datetime.now(UTC) + timedelta(hours=1)) == []


def test_out_of_order_arrival_gives_the_same_events_as_time_order(trips, base):
    (a, trip_a), (b, trip_b) = list(trips.items())[:2]
    temperatures = [3, 6, 6, 3, 6, 9, 7, 3, -1, -1, -3, 0, 5.1, 5.1, 3, 10, 2]
    points = [(at(base, m), float(t)) for m, t in enumerate(temperatures)]
    shuffled = points[:]
    random.Random(8).shuffle(shuffled)
    for when, value in points:
        put(a, value, when)
    for when, value in shuffled:
        put(b, value, when)

    assert matching(trip_a) == expected_events(points) == [(utc(w), lvl) for w, lvl in keys(alerts(trip_a))]
    assert matching(trip_b) == expected_events(points)  # every real event has exactly one matching alert
    assert len(set(keys(alerts(trip_b)))) == len(alerts(trip_b))  # and no duplicate events


def test_resending_everything_creates_nothing_new(trips, base):
    vehicle, trip = next(iter(trips.items()))
    temperatures = [3, 6, 9, 3, 6]
    series(vehicle, base, temperatures)
    before = [(a.alert_code, a.status) for a in alerts(trip)]
    for minute, value in enumerate(temperatures):
        assert put(vehicle, value, at(base, minute)).result is Result.DUPLICATE
    assert [(a.alert_code, a.status) for a in alerts(trip)] == before


# --- Concurrent MQTT and HTTP writes ----------------------------------------------------------


def test_concurrent_writers_on_one_trip_stay_consistent(trips, base):
    vehicle, trip = next(iter(trips.items()))
    temperatures = [3, 6, 6, 9, 7, 3, 6, 6, 3, 9, 3, 6, 3, 6, 6, 6, 6, 9, 3, 3]
    points = [(at(base, m), float(t)) for m, t in enumerate(temperatures)]
    listener = MqttListener("127.0.0.1", 1, "u", "p")
    failures = []

    def mqtt_side():
        for when, value in points[0::2]:
            outcome = listener.handle(f"freshtrack/temperature/{vehicle}", json.dumps(record(vehicle, value, when)).encode())
            if outcome.result is not Result.ACCEPTED:
                failures.append(outcome)

    def http_side():
        for when, value in points[1::2]:
            outcome = put(vehicle, value, when)
            if outcome.result is not Result.ACCEPTED:
                failures.append(outcome)

    threads = [threading.Thread(target=mqtt_side), threading.Thread(target=http_side)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert failures == [] and listener.status["errors"] == 0
    with SessionLocal() as db:
        stored = [(as_utc(r.recorded_at), r.temperature_status) for r in db.scalars(
            select(TemperatureReading).where(TemperatureReading.trip_code == trip).order_by(TemperatureReading.recorded_at))]
    assert stored == [(utc(w), s.status.value) for (w, _), s in zip(points, classify_series(points, LIMITS), strict=True)]
    rows = alerts(trip)
    assert len(set(keys(rows))) == len(rows)  # no duplicate event
    assert matching(trip) == expected_events(points)


def test_same_record_from_mqtt_and_http_at_once_is_stored_and_alerted_once(trips, base):
    vehicle, trip = next(iter(trips.items()))
    listener = MqttListener("127.0.0.1", 1, "u", "p")
    payload = record(vehicle, 9.3, at(base, 0))
    results, barrier = [], threading.Barrier(2)

    def via_mqtt():
        barrier.wait()
        results.append(listener.handle(f"freshtrack/temperature/{vehicle}", json.dumps(payload).encode()).result)

    def via_http():
        barrier.wait()
        with SessionLocal() as db:
            results.append(ingest(db, payload, "http").result)

    threads = [threading.Thread(target=via_mqtt), threading.Thread(target=via_http)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(r.value for r in results) == ["accepted", "duplicate"]
    assert [a.level for a in alerts(trip)] == ["Critical"]


# --- Transaction failure: rolled back, logged, never silent --------------------------------------


def _error_lines():
    path = error_log_path()
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_failure_while_creating_alerts_rolls_back_the_reading(trips, client, base, monkeypatch):
    vehicle, trip = next(iter(trips.items()))
    before = len(_error_lines())

    def broken(*_args, **_kwargs):
        raise RuntimeError("simulated failure while writing D7")

    monkeypatch.setattr(ingest_module, "sync_trip_alerts", broken)
    response = post(client, vehicle, 9.0, at(base, 0))
    assert response.status_code == 500 and "chưa được lưu" in response.json()["detail"]
    with SessionLocal() as db:
        assert db.scalar(select(TemperatureReading).where(TemperatureReading.trip_code == trip)) is None
    assert alerts(trip) == []
    [entry] = _error_lines()[before:]
    assert entry["stored"] is False and entry["payload"]["nhiet_do"] == 9.0 and "simulated failure" in entry["error"]

    # MQTT: the same failure is counted and reported, and the listener keeps working.
    listener = MqttListener("127.0.0.1", 1, "u", "p")
    outcome = listener.handle(f"freshtrack/temperature/{vehicle}", json.dumps(record(vehicle, 9.0, at(base, 1))).encode())
    assert outcome.result is Result.ERROR and listener.status["errors"] == 1 and listener.status["last_system_error"]
    monkeypatch.undo()
    ok = listener.handle(f"freshtrack/temperature/{vehicle}", json.dumps(record(vehicle, 9.0, at(base, 2))).encode())
    assert ok.result is Result.ACCEPTED and listener.status["accepted"] == 1
    assert [a.level for a in alerts(trip)] == ["Critical"]


def test_listener_survives_an_error_outside_ingest(monkeypatch):
    listener = MqttListener("127.0.0.1", 1, "u", "p")

    def broken_session():
        raise OSError("database file cannot be opened")

    monkeypatch.setattr("app.telemetry.mqtt_listener.SessionLocal", broken_session)
    outcome = listener.handle("freshtrack/temperature/XE01", json.dumps({"ma_xe": "XE01", "nhiet_do": 3, "thoi_diem": datetime.now(UTC).isoformat()}).encode())
    assert outcome.result is Result.ERROR and listener.status["errors"] == 1


def test_errors_are_listed_for_viewers(trips, client, base, monkeypatch, login):
    vehicle, _ = next(iter(trips.items()))
    monkeypatch.setattr(ingest_module, "sync_trip_alerts", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    post(client, vehicle, 9.0, at(base, 0))
    errors = login(MONITOR).get("/api/telemetry/errors").json()
    assert errors and errors[0]["stored"] is False
    assert login(ADMIN).get("/api/telemetry/errors").status_code == 403


def test_ingest_refuses_to_run_inside_an_open_transaction(trips, base):
    vehicle, trip = next(iter(trips.items()))
    with SessionLocal() as db:
        db.execute(text("UPDATE temperature_thresholds SET source = source"))  # opens a write transaction
        outcome = ingest(db, record(vehicle, 9.0, at(base, 0)), "http")
    assert outcome.result is Result.ERROR
    assert alerts(trip) == []


# --- Scope of Step 8 ------------------------------------------------------------------------------


def test_step8_scope_has_no_no_data_alerts_and_no_driver_notifications(trips, base):
    vehicle, _ = next(iter(trips.items()))
    series(vehicle, base, [9.0, 3.0, 6.0])
    assert {a.alert_type for a in alerts()} == {"Vượt ngưỡng nhiệt độ"}
    # Routes are read from the OpenAPI schema: app.routes does not expose the paths of included routers
    # (FastAPI 0.162). FR17 driver routes are allowed since Step 11.3 (approved update of this check).
    paths = list(app.openapi()["paths"])
    assert "/api/alerts" in paths and "/api/driver/notifications" in paths  # the check really sees the routes
    assert not [p for p in paths if "no-data" in p]
    assert BRULE05_ROW["normal_max_c"] == 5.0  # BRULE05 untouched


@pytest.mark.parametrize("user", [DRIVER, ADMIN])
def test_alerts_are_not_visible_to_driver_or_admin(login, user):
    assert login(user).get("/api/alerts").status_code == 403


@pytest.mark.parametrize("user", [COORDINATOR, MONITOR, MANAGER])
def test_telemetry_summary_shows_open_alert_count(trips, base, login, user):
    vehicle, trip = next(iter(trips.items()))
    series(vehicle, base, [6.0, 9.0])
    summary = {t["trip_code"]: t for t in login(user).get("/api/telemetry/trips").json()}
    assert summary[trip]["open_alert_count"] == 2
