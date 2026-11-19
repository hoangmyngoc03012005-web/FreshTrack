"""US11 / FR12: No Data detection and "Mất kết nối" alerts (Step 11.2). Test database only.

Rules under test (approved): A2 (no_data_periods), B3 (fixed anchor S = L + 3 min), R4 (detection by
reception time, two recovery points), scope = today's trips with readings, timer every 15 s with a
60 s startup grace. The timer is called directly with a fixed clock, as for the BRULE08 escalation.
"""
import random
import sqlite3
import threading
from datetime import timedelta

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker

from alerts_common import (
    ADMIN, COORDINATOR, DRIVER, MANAGER, MONITOR, MONITOR_ID, alerts, base_minute, confirm_today, put, utc,
)
from app import migrations
from app.alerts import service as alert_service
from app.alerts.models import Alert
from app.config import settings
from app.db import Base, SessionLocal
from app.routing.presenter import as_utc
from app.telemetry import classification, no_data
from app.telemetry.classification import classify_series, load_thresholds
from app.telemetry.ingest import Result
from app.telemetry.models import NO_DATA_AFTER, NoDataPeriod, TemperatureReading

DELAY = timedelta(seconds=5)  # reception time = recording time + 5 s for live readings


@pytest.fixture
def trips(login):
    return confirm_today(login)


@pytest.fixture
def base():
    return base_minute(60)


def at(base, minutes: float, seconds: float = 0):
    return base + timedelta(minutes=minutes, seconds=seconds)


def feed(vehicle, base, points, received=None):
    """Store (minute, temperature) points; live by default (received 5 s after recording)."""
    outcomes = []
    for index, (minute, temperature) in enumerate(points):
        when = at(base, minute)
        now = when + DELAY if received is None else received + timedelta(milliseconds=100 * index)
        outcomes.append(put(vehicle, temperature, when, now=now))
    return outcomes


def check(now):
    with SessionLocal() as db:
        return no_data.check(db, now)


def periods(trip_code=None) -> list[NoDataPeriod]:
    with SessionLocal() as db:
        query = select(NoDataPeriod).order_by(NoDataPeriod.period_id)
        if trip_code:
            query = query.where(NoDataPeriod.trip_code == trip_code)
        return list(db.scalars(query))


def stored(trip_code):
    with SessionLocal() as db:
        return [(as_utc(r.recorded_at), r.temperature_status, as_utc(r.status_since)) for r in db.scalars(
            select(TemperatureReading).where(TemperatureReading.trip_code == trip_code).order_by(TemperatureReading.recorded_at))]


def relative(trip_code, base):
    """Stored statuses as (minute, status, since-minute), to compare trips with different times."""
    start = utc(base)
    return [((t - start) / timedelta(minutes=1), s, (since - start) / timedelta(minutes=1)) for t, s, since in stored(trip_code)]


def first(trips):
    return next(iter(trips.items()))


def alert_rows():
    """Every stored alert with its lifecycle fields, to prove history is never deleted or rewritten."""
    return {a.alert_code: (a.alert_type, a.level, a.status, a.acknowledged_by, a.acknowledged_at, a.handled_by,
                           a.handled_at, a.action_taken, a.handling_note, a.raised_at, a.reading_recorded_at)
            for a in alerts()}


def declare_after(vehicle, base, last_minute):
    """Declare No Data exactly 3 minutes after the last live reception."""
    return check(utc(at(base, last_minute)) + DELAY + NO_DATA_AFTER)


# --- TC21: detection -------------------------------------------------------------------------------


def test_tc21_not_declared_before_three_minutes(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0), (1, 3.1), (2, 3.2)])
    last_received = utc(at(base, 2)) + DELAY
    assert check(last_received + timedelta(minutes=2, seconds=59)) == []
    assert periods() == [] and alerts() == []


def test_tc21_declared_at_exactly_three_minutes_with_one_connection_lost_alert(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0), (1, 3.1), (2, 3.2)])
    last_received = utc(at(base, 2)) + DELAY
    declared = check(last_received + NO_DATA_AFTER)
    assert [d.trip_code for d in declared] == [trip]  # other trips have no reading: not watched
    [alert] = alerts(trip)
    assert alert.alert_type == "Mất kết nối" and alert.level is None and alert.temperature_c is None
    assert alert.status == "Mới" and alert.escalated_at is None
    assert as_utc(alert.reading_recorded_at) == utc(at(base, 2))  # F-5.1-3: recording time of the latest reading
    assert as_utc(alert.raised_at) == last_received + NO_DATA_AFTER
    [period] = periods(trip)
    assert period.alert_code == alert.alert_code and period.ended_at is None and period.transport_resumed_at is None
    assert as_utc(period.last_reading_at) == utc(at(base, 2))
    assert as_utc(period.started_at) == last_received + NO_DATA_AFTER
    assert stored(trip)[-1][1] == "Normal"  # D6 is not touched: No Data is never written to a reading


def test_tc21_no_data_is_shown_by_every_view(trips, base, login):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0), (1, 3.1)])
    declare_after(vehicle, base, 1)
    session = login(MONITOR)
    dashboard = session.get("/api/dashboard").json()
    row = next(t for t in dashboard["trips"] if t["trip_code"] == trip)
    assert row["current_status"] == "No Data" and row["latest"]["status"] == "Normal"
    assert row["no_data"]["ended_at"] is None and row["no_data"]["gap_filled"] is False
    assert dashboard["no_data_counts"] == {"no_data_trips": 1, "connection_lost_open": 1}
    assert set(dashboard["counts"]) == {"trips", "warning_open", "critical_open", "critical_overdue"}  # shape unchanged
    lost = next(a for a in dashboard["alerts"] if a["trip_code"] == trip)
    assert lost["alert_type"] == "Mất kết nối" and lost["event_matches"] is True and lost["acknowledge_deadline"] is None
    telemetry = next(t for t in session.get("/api/telemetry/trips").json() if t["trip_code"] == trip)
    assert telemetry["current_status"] == "No Data" and telemetry["current_status_since"] == row["no_data"]["started_at"]
    [listed] = session.get("/api/alerts").json()
    assert listed["trip_current_status"] == "No Data" and listed["event_matches"] is True and listed["no_data"]["period_id"]
    history = session.get("/api/history/alerts", params={"trip_code": trip}).json()
    assert history["items"][0]["no_data"]["period_id"] == listed["no_data"]["period_id"]


def test_repeated_checks_and_new_sessions_never_duplicate(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0)])
    start = utc(at(base, 0)) + DELAY + NO_DATA_AFTER
    for minutes in range(0, 10):
        check(start + timedelta(minutes=minutes))
    assert len(periods(trip)) == 1 and len(alerts(trip)) == 1


def test_database_refuses_a_second_open_period_and_a_duplicate_alert(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0)])
    declare_after(vehicle, base, 0)
    [period] = periods(trip)
    with SessionLocal() as db, pytest.raises(Exception):
        db.execute(text("INSERT INTO alerts (alert_code, alert_type, level, vehicle_code, trip_code, reading_recorded_at, "
                        "raised_at, status) SELECT 'CB99999', alert_type, NULL, vehicle_code, trip_code, reading_recorded_at, "
                        "raised_at, status FROM alerts WHERE alert_code = :code"), {"code": period.alert_code})
        db.commit()


# --- TC22: recovery ----------------------------------------------------------------------------


def test_tc22_current_reading_ends_no_data_and_recomputes_by_brule05(trips, base, login):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0), (1, 3.0)])
    declare_after(vehicle, base, 1)
    [outcome] = feed(vehicle, base, [(10, 3.4)])
    assert outcome.result is Result.ACCEPTED and outcome.transport_resumed and outcome.no_data_ended
    [period] = periods(trip)
    assert as_utc(period.ended_at) == utc(at(base, 10)) + DELAY
    assert as_utc(period.recovered_reading_at) == utc(at(base, 10)) == as_utc(period.transport_resumed_reading_at)
    assert relative(trip, base)[-1] == (10, "Normal", 10)  # 5.2.3 d: after No Data, preliminary status from here
    session = login(MONITOR)
    row = next(t for t in session.get("/api/dashboard").json()["trips"] if t["trip_code"] == trip)
    assert row["current_status"] == "Normal" and row["no_data"] is None
    assert [a.status for a in alerts(trip)] == ["Mới"]  # the alert is not closed automatically (BRULE08)


def test_tc22_after_no_data_critical_is_not_carried_over(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 9.0), (1, 9.0), (2, 9.0)])
    declare_after(vehicle, base, 2)
    feed(vehicle, base, [(8, 6.0)])
    assert relative(trip, base)[-1] == (8, "Warning", 8)
    warning = [a for a in alerts(trip) if a.level == "Warning"]
    assert len(warning) == 1 and warning[0].related_alert_code is None


def test_an_undeclared_gap_keeps_the_step7_behaviour(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 9.0), (1, 9.0), (2, 9.0), (8, 6.0)])  # no timer run: nothing declared
    assert relative(trip, base)[-1] == (8, "Critical", 0)


def test_backlog_only_resumes_transport_but_keeps_no_data(trips, base, login):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0), (1, 3.0)])
    declare_after(vehicle, base, 1)
    reconnect = at(base, 12)
    outcomes = feed(vehicle, base, [(2, 3.0), (3, 3.0), (4, 3.0)], received=reconnect)  # recorded 8-10 min before
    assert outcomes[0].transport_resumed and not any(o.no_data_ended for o in outcomes)
    [period] = periods(trip)
    assert as_utc(period.transport_resumed_at) == utc(reconnect) and period.ended_at is None
    row = next(t for t in login(MONITOR).get("/api/dashboard").json()["trips"] if t["trip_code"] == trip)
    assert row["current_status"] == "No Data" and row["no_data"]["transport_resumed_at"]
    [late] = feed(vehicle, base, [(12, 3.0)])
    assert late.no_data_ended and periods(trip)[0].ended_at is not None


def test_a_reading_exactly_three_minutes_old_is_not_current(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0)])
    declare_after(vehicle, base, 0)
    [old] = feed(vehicle, base, [(5, 3.0)], received=at(base, 8))
    assert old.transport_resumed and not old.no_data_ended
    [fresh] = feed(vehicle, base, [(6, 3.0)], received=at(base, 8, 59))
    assert fresh.no_data_ended


# --- B3 with buffered readings -------------------------------------------------------------------


WARNING_RUN = [(m, 6.0) for m in range(0, 6)]


def outage_then(vehicle, base, backlog, live, live_first=False):
    feed(vehicle, base, WARNING_RUN)
    declare_after(vehicle, base, 5)
    reconnect = at(base, 9, 30)
    if live_first:
        feed(vehicle, base, live[:1])
        feed(vehicle, base, backlog, received=at(base, 10, 10))
        feed(vehicle, base, live[1:])
    else:
        feed(vehicle, base, backlog, received=reconnect)
        feed(vehicle, base, live)


BACKLOG = [(m, 6.0) for m in range(6, 10)]
LIVE = [(m, 6.0) for m in range(10, 17)]


def test_backfill_in_order_gives_exactly_the_continuous_result(trips, base):
    (vehicle, trip), (other, reference) = list(trips.items())[:2]
    outage_then(vehicle, base, BACKLOG, LIVE)
    feed(other, base, [(m, 6.0) for m in range(0, 17)])
    assert relative(trip, base) == relative(reference, base)
    assert relative(trip, base)[-1] == (16, "Critical", 15)  # Warning since 0 lasting 15 minutes
    [period] = periods(trip)
    assert as_utc(period.recovered_reading_at) == utc(at(base, 7))  # first reading less than 3 min old on arrival
    with SessionLocal() as db:
        assert no_data.gap_filled(db, period) is True
    threshold = [a for a in alerts(trip) if a.alert_type != "Mất kết nối"]
    assert [(a.level, a.recomputed_at) for a in threshold] == [("Warning", None), ("Critical", None)]


def test_backfill_after_live_gives_the_same_statuses_and_keeps_the_temporary_alert(trips, base):
    (vehicle, trip), (other, reference) = list(trips.items())[:2]
    outage_then(vehicle, base, BACKLOG, LIVE, live_first=True)
    feed(other, base, [(m, 6.0) for m in range(0, 17)])
    assert relative(trip, base) == relative(reference, base)
    temporary = [a for a in alerts(trip) if as_utc(a.reading_recorded_at) == utc(at(base, 10)) and a.level == "Warning"]
    assert len(temporary) == 1 and temporary[0].recomputed_at is not None  # kept, only marked (Step 8 mechanism)


def test_partial_backfill_leaves_a_real_gap_and_restarts_there(trips, base):
    vehicle, trip = first(trips)
    outage_then(vehicle, base, [(8, 6.0), (9, 6.0)], LIVE)  # readings 6 and 7 were lost
    assert relative(trip, base)[6] == (8, "Warning", 8)
    [period] = periods(trip)
    with SessionLocal() as db:
        assert no_data.gap_filled(db, period) is False


def test_duplicate_backfill_changes_nothing(trips, base):
    vehicle, trip = first(trips)
    outage_then(vehicle, base, BACKLOG, LIVE)
    before = (stored(trip), alert_rows(), [(p.period_id, p.ended_at, p.transport_resumed_at) for p in periods()])
    outcomes = feed(vehicle, base, BACKLOG + LIVE[:2], received=at(base, 20))
    assert {o.result for o in outcomes} == {Result.DUPLICATE}
    assert (stored(trip), alert_rows(), [(p.period_id, p.ended_at, p.transport_resumed_at) for p in periods()]) == before


PRE = [(0, 3.0), (1, 6.0), (2, 6.0), (3, 9.0), (4, 6.0), (5, 6.0)]
POST_FILLED = [(6, 6.0), (7, 3.0), (9, 9.0), (13, 6.0), (14, 6.0), (15, 3.0)]  # S = 8 lies in a 2-minute gap
POST_GAP = [(9, 6.0), (10, 6.0), (11, 9.0), (12, 6.0), (15, 6.0)]  # S = 8 lies in a 4-minute gap


@pytest.mark.parametrize("post", [POST_FILLED, POST_GAP], ids=["gap-filled", "gap-kept"])
@pytest.mark.parametrize("order", ["sorted", "reversed", 1, 2, 3, 4, 5])
def test_final_statuses_do_not_depend_on_arrival_order(trips, base, post, order):
    vehicle, trip = first(trips)
    feed(vehicle, base, PRE)
    declare_after(vehicle, base, 5)
    with SessionLocal() as db:  # some handling data on the existing alerts, to prove it is never touched
        for code in [a.alert_code for a in alerts(trip)]:
            alert_service.acknowledge(db, code, MONITOR_ID, now=at(base, 16))
    arrivals = list(post)
    if order == "reversed":
        arrivals.reverse()
    elif order != "sorted":
        random.Random(order).shuffle(arrivals)
    seen = alert_rows()
    for index, point in enumerate(arrivals):
        feed(vehicle, base, [point], received=at(base, 16, index))
        now_rows = alert_rows()
        assert all(now_rows[code] == row for code, row in seen.items())  # nothing deleted or rewritten
        seen = now_rows
    with SessionLocal() as db:
        limits = load_thresholds(db)
    points = sorted((utc(at(base, m)), t) for m, t in PRE + post)
    expected = classify_series(points, limits, anchors=[utc(at(base, 5)) + NO_DATA_AFTER])
    assert [(s, since) for _, s, since in stored(trip)] == [(e.status.value, e.since) for e in expected]
    # Independent of classify_series: the reading right after S restarts only when the gap is kept.
    after_s = stored(trip)[len(PRE)]
    assert (after_s[2] == after_s[0]) is (post is POST_GAP)


# --- several periods, restart, scope -----------------------------------------------------------


def test_each_loss_of_data_is_a_separate_period_and_alert(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0)])
    declare_after(vehicle, base, 0)
    feed(vehicle, base, [(5, 3.0)])
    declare_after(vehicle, base, 5)
    feed(vehicle, base, [(10, 3.0)])
    declare_after(vehicle, base, 10)
    found = periods(trip)
    assert len(found) == 3 and len({p.alert_code for p in found}) == 3
    assert [p.ended_at is None for p in found] == [False, False, True]
    assert len([a for a in alerts(trip) if a.alert_type == "Mất kết nối"]) == 3


def test_restart_keeps_the_open_period_and_detects_silence_during_downtime(trips, base):
    from app.startup import init_database
    (vehicle, trip), (other, other_trip) = list(trips.items())[:2]
    feed(vehicle, base, [(0, 3.0)])
    feed(other, base, [(0, 3.0), (9, 3.0)])
    declare_after(vehicle, base, 0)
    init_database()  # backend restart: startup itself never declares (60 s grace), nothing is lost
    assert len(periods()) == 1
    declared = check(utc(at(base, 9)) + DELAY + NO_DATA_AFTER)  # first check after the restart
    assert [d.trip_code for d in declared] == [other_trip]
    assert len(periods(trip)) == 1 and len(alerts(trip)) == 1


def test_trips_without_readings_and_other_days_are_not_watched(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0)])
    tomorrow = utc(at(base, 0)) + timedelta(days=1)
    assert check(tomorrow) == []  # G2/G5: a trip of another day is never examined, even after a restart
    assert [d.trip_code for d in declare_after(vehicle, base, 0)] == [trip]  # the trips without readings stay out


def test_g1_vehicle_back_at_the_warehouse_gives_one_alert_only(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(m, 3.0) for m in range(5)])
    for minutes in range(3, 40):  # sensor switched off after the route: known limit G1
        check(utc(at(base, 4)) + DELAY + timedelta(minutes=minutes))
    assert len(alerts(trip)) == 1 and periods(trip)[0].ended_at is None


def test_simultaneous_trips_are_independent(trips, base):
    items = list(trips.items())
    for vehicle, _ in items:
        feed(vehicle, base, [(0, 3.0)])
    feed(items[0][0], base, [(1, 3.0), (2, 3.0), (3, 3.0)])
    declared = check(utc(at(base, 0)) + DELAY + NO_DATA_AFTER + timedelta(seconds=30))
    assert sorted(d.trip_code for d in declared) == sorted(t for _, t in items[1:])


# --- reception time and sensor clocks (R4) ------------------------------------------------------


def test_received_at_is_stored_and_old_readings_fall_back_to_recording_time(trips, base):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0)])
    with SessionLocal() as db:
        reading = db.scalars(select(TemperatureReading)).one()
        assert as_utc(reading.received_at) == utc(at(base, 0)) + DELAY
        db.execute(text("UPDATE temperature_readings SET received_at = NULL"))  # as stored before Step 11.2
        db.commit()
    assert check(utc(at(base, 0)) + NO_DATA_AFTER - timedelta(seconds=1)) == []
    assert len(check(utc(at(base, 0)) + NO_DATA_AFTER)) == 1


def test_sensor_clock_two_minutes_fast_is_detected_on_time_and_consistent_with_b3(trips, base):
    vehicle, trip = first(trips)
    fast = timedelta(minutes=2)
    for minute in range(3):  # recorded 2 minutes ahead of the server
        put(vehicle, 6.0, at(base, minute) + fast, now=at(base, minute, 5))
    last_received = utc(at(base, 2)) + DELAY
    assert check(last_received + NO_DATA_AFTER - timedelta(seconds=1)) == []
    [declared] = check(last_received + NO_DATA_AFTER)  # 3 minutes after reception, not 5
    assert declared.last_reading_at == utc(at(base, 2)) + fast
    outcome = put(vehicle, 6.0, at(base, 9) + fast, now=at(base, 9, 5))  # resumes after a real 7-minute loss
    assert outcome.no_data_ended
    assert relative(trip, base)[-1][1:] == ("Warning", 11)  # B3 restart at the resumed reading


def test_sensor_clock_slightly_slow_gives_no_false_no_data(trips, base):
    vehicle, trip = first(trips)
    slow = timedelta(minutes=2, seconds=30)
    for minute in range(3):
        put(vehicle, 3.0, at(base, minute + 3) - slow, now=at(base, minute + 3))
    # 40 s after the last reception the data is 3 min 10 s old by its own clock, but it is still arriving.
    assert check(utc(at(base, 5, 40))) == []
    check(utc(at(base, 5)) + NO_DATA_AFTER)
    outcome = put(vehicle, 3.0, at(base, 12) - slow, now=at(base, 12))
    assert outcome.no_data_ended  # 2 min 30 s old on arrival: current


def test_sensor_clock_far_behind_is_a_known_limit(trips, base):
    vehicle, trip = first(trips)
    slow = timedelta(minutes=5)
    for minute in range(5, 9):
        put(vehicle, 3.0, at(base, minute) - slow, now=at(base, minute))
    assert check(utc(at(base, 8, 30))) == []  # still received: no No Data (R4)
    check(utc(at(base, 8)) + NO_DATA_AFTER)  # a real loss of data
    outcome = put(vehicle, 3.0, at(base, 15) - slow, now=at(base, 15))
    assert outcome.transport_resumed and not outcome.no_data_ended  # recorded 5 min in the past: not current
    assert periods(trip)[0].ended_at is None


def test_timer_and_intake_at_the_same_moment_stay_consistent(trips, base):
    for vehicle in trips:
        feed(vehicle, base, [(0, 3.0)])
    now = at(base, 5, 5)
    errors = []

    def guarded(action):
        def run():
            try:
                action()
            except Exception as error:  # noqa: BLE001
                errors.append(error)
        return threading.Thread(target=run)

    threads = [guarded(lambda: check(utc(now)))] + [
        guarded(lambda v=vehicle: put(v, 3.0, at(base, 5), now=now)) for vehicle in trips]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert errors == []
    for trip in trips.values():
        found = periods(trip)
        assert len(found) <= 1 and all(p.ended_at is not None for p in found)  # declared then closed, or never
    codes = [a.alert_code for a in alerts()]
    assert len(codes) == len(set(codes))


# --- lifecycle, permissions, TC43 --------------------------------------------------------------


def test_connection_lost_alert_follows_brule08_without_escalation(trips, base, login):
    vehicle, trip = first(trips)
    feed(vehicle, base, [(0, 3.0)])
    [declared] = declare_after(vehicle, base, 0)
    with SessionLocal() as db:
        assert alert_service.escalate_overdue(db, now=utc(at(base, 0)) + timedelta(minutes=30)) == []
    monitor = login(MONITOR)
    assert monitor.post(f"/api/alerts/{declared.alert_code}/acknowledge").status_code == 200
    done = monitor.post(f"/api/alerts/{declared.alert_code}/resolve", json={"action_taken": "Gọi tài xế, cảm biến đã cắm lại"})
    assert done.status_code == 200 and done.json()["status"] == "Đã xử lý"  # handling note is only required for Critical
    feed(vehicle, base, [(10, 3.0)])  # recovery afterwards changes nothing in the closed alert
    assert alerts(trip)[0].status == "Đã xử lý"


@pytest.mark.parametrize("user", [COORDINATOR, MONITOR, MANAGER])
def test_viewers_see_no_data(trips, base, login, user):
    vehicle, _ = first(trips)
    feed(vehicle, base, [(0, 3.0)])
    declare_after(vehicle, base, 0)
    assert login(user).get("/api/dashboard").json()["no_data_counts"]["no_data_trips"] == 1


@pytest.mark.parametrize("user", [DRIVER, ADMIN])
def test_driver_and_admin_have_no_access(trips, base, login, user):
    vehicle, _ = first(trips)
    feed(vehicle, base, [(0, 3.0)])
    [declared] = declare_after(vehicle, base, 0)
    session = login(user)
    assert session.get("/api/dashboard").status_code == 403
    assert session.get("/api/alerts").status_code == 403
    assert session.post(f"/api/alerts/{declared.alert_code}/acknowledge").status_code == 403


def test_coordinator_and_manager_cannot_handle_the_alert(trips, base, login):
    vehicle, _ = first(trips)
    feed(vehicle, base, [(0, 3.0)])
    [declared] = declare_after(vehicle, base, 0)
    for user in (COORDINATOR, MANAGER):
        assert login(user).post(f"/api/alerts/{declared.alert_code}/acknowledge").status_code == 403


def test_tc43_routing_and_dashboard_keep_working_during_no_data(trips, base, login):
    for vehicle in trips:
        feed(vehicle, base, [(0, 3.0)])
    declare_after(None, base, 0)
    assert len(periods()) == len(trips)
    coordinator = login(COORDINATOR)
    plan = coordinator.post("/api/routing/plans")
    assert plan.status_code == 201 and plan.json()["routes"]
    assert coordinator.get("/api/dashboard").status_code == 200
    assert login(MONITOR).get("/api/telemetry/trips").status_code == 200


def test_timer_is_wired_with_the_approved_settings():
    assert settings.no_data_check_interval_seconds == 15 and settings.no_data_startup_grace_seconds == 60
    assert NO_DATA_AFTER == timedelta(minutes=3)


# --- migration of a Step 11.1 database ------------------------------------------------------------


def test_migration_from_step_11_1_only_adds_and_runs_once(tmp_path):
    path = tmp_path / "step11_1.db"
    legacy = create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(legacy, tables=[t for name, t in Base.metadata.tables.items() if name != "no_data_periods"])
    with sqlite3.connect(path) as raw:  # shape of a Step 11.1 database
        raw.execute("DROP INDEX uq_connection_lost_event")
        raw.execute("ALTER TABLE temperature_readings DROP COLUMN received_at")
        raw.execute("INSERT INTO temperature_readings (vehicle_code, recorded_at, trip_code, temperature_c, temperature_status, "
                    "status_since) VALUES ('XE01', '2026-11-13 01:00:00.000000', 'CX20261113-XE01', 3.0, 'Normal', "
                    "'2026-11-13 01:00:00.000000')")
        before = raw.execute("SELECT * FROM temperature_readings").fetchall()
    Session = sessionmaker(bind=legacy, autoflush=False, expire_on_commit=False)

    def start():
        Base.metadata.create_all(legacy)
        changes = migrations.upgrade(legacy)
        with Session() as db:
            classification.seed_thresholds(db)
            classification.backfill(db)
        return changes

    assert {"temperature_readings.received_at", "alerts.uq_connection_lost_event"} <= set(start())
    assert start() == []  # second start: nothing to do
    assert "no_data_periods" in inspect(legacy).get_table_names()
    with sqlite3.connect(path) as raw:
        assert [row[:6] for row in raw.execute("SELECT * FROM temperature_readings").fetchall()] == before
        assert raw.execute("SELECT received_at FROM temperature_readings").fetchone()[0] is None
        assert raw.execute("SELECT count(*) FROM no_data_periods").fetchone()[0] == 0
        assert raw.execute("SELECT count(*) FROM alerts").fetchone()[0] == 0
        assert raw.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    legacy.dispose()
