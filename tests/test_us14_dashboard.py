"""US14 / FR16: Dashboard (TC27). Read-only API over D4, D6 and D7. Test database only."""
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import event, select, text

from alerts_common import (
    ADMIN, COORDINATOR, DRIVER, MANAGER, MONITOR, MONITOR_ID, base_minute, confirm_today, put, utc,
)
from app.alerts.models import Alert
from app.alerts.service import acknowledge, resolve, sync_trip_alerts
from app.dashboard.router import default_shift
from app.db import Base, SessionLocal, engine

from app.routing.trips import VIETNAM, today_in_vietnam
from app.telemetry.classification import reclassify_from
from app.telemetry.models import TemperatureReading


@pytest.fixture
def trips(login):
    return confirm_today(login)


@pytest.fixture
def base():
    return base_minute(40)


def at(base, minute):
    return base + timedelta(minutes=minute)


def dashboard(login, user=MANAGER, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    response = login(user).get("/api/dashboard" + (f"?{query}" if query else ""))
    assert response.status_code == 200, response.text
    return response.json()


def confirm_on(login, day: date) -> dict[str, str]:
    coordinator = login(COORDINATOR)
    plan = coordinator.post("/api/routing/plans").json()
    confirmed = coordinator.post(f"/api/routing/plans/{plan['plan_id']}/confirm", json={"shift_date": day.isoformat()})
    assert confirmed.status_code == 201, confirmed.text
    return {t["vehicle_code"]: t["trip_code"] for t in confirmed.json()["confirmation"]["trips"]}


def store_directly(vehicle, trip_code, temperature, when):
    """For a future shift (the intake refuses future times): same classification and alert code paths."""
    with SessionLocal() as db:
        recorded = when.astimezone(UTC)
        db.add(TemperatureReading(vehicle_code=vehicle, recorded_at=recorded, trip_code=trip_code, temperature_c=temperature))
        db.flush()
        reclassify_from(db, trip_code, recorded)
        sync_trip_alerts(db, trip_code, recorded)
        db.commit()


def fingerprint():
    with engine.connect() as connection:
        return {t.name: sorted(map(repr, connection.execute(select(t)).all())) for t in Base.metadata.sorted_tables}


# --- TC27: three groups at once, selection by trip code ----------------------------------------


def test_tc27_three_groups_on_one_screen_matched_by_trip_code(trips, base, login):
    (a, trip_a), (b, trip_b), (c, trip_c) = list(trips.items())[:3]
    put(a, 3.0, at(base, 0)); put(a, 9.0, at(base, 1))          # Critical alert on trip A
    put(b, 6.0, at(base, 0)); put(b, 6.5, at(base, 1))          # Warning alert on trip B
    put(c, 2.5, at(base, 0))                                    # Normal, no alert

    data = dashboard(login)
    assert data["shift_date"] == today_in_vietnam().isoformat()
    by_trip = {t["trip_code"]: t for t in data["trips"]}
    # 1. routes: every trip with warehouse and ordered stops
    assert set(by_trip) == set(trips.values())
    for trip in data["trips"]:
        assert trip["warehouse"]["code"] == "KHO01" and trip["stops"]
        assert [s["sequence"] for s in trip["stops"]] == sorted(s["sequence"] for s in trip["stops"])
    # 2. current temperature per trip, with the Step 7 status
    assert (by_trip[trip_a]["latest"]["temperature_c"], by_trip[trip_a]["latest"]["status"]) == (9.0, "Critical")
    assert (by_trip[trip_b]["latest"]["status"], by_trip[trip_c]["latest"]["status"]) == ("Warning", "Normal")
    # 3. open alerts, each attached to its trip code
    assert sorted((x["trip_code"], x["level"]) for x in data["alerts"]) == sorted([(trip_a, "Critical"), (trip_b, "Warning")])
    assert (by_trip[trip_a]["open_alert_count"], by_trip[trip_b]["open_alert_count"], by_trip[trip_c]["open_alert_count"]) == (1, 1, 0)
    assert data["counts"] == {"trips": len(trips), "warning_open": 1, "critical_open": 1, "critical_overdue": 0}


def test_latest_reading_is_by_recording_time_not_arrival(trips, base, login):
    vehicle, trip = next(iter(trips.items()))
    put(vehicle, 3.0, at(base, 5))
    put(vehicle, 6.0, at(base, 2))  # older reading arriving later
    latest = {t["trip_code"]: t for t in dashboard(login)["trips"]}[trip]["latest"]
    assert latest["temperature_c"] == 3.0
    assert datetime.fromisoformat(latest["recorded_at"]) == utc(at(base, 5))


def test_trip_without_readings_and_shift_without_alerts(trips, login):
    data = dashboard(login)
    assert all(t["latest"] is None and t["open_alert_count"] == 0 for t in data["trips"])
    assert data["alerts"] == [] and data["counts"]["warning_open"] == data["counts"]["critical_open"] == 0


# --- Shifts: default day, several trips of one vehicle, no mixing ------------------------------


def test_default_shift_rule():
    today = date(2026, 11, 13)
    assert default_shift([], today) is None
    assert default_shift([date(2026, 11, 13), date(2026, 11, 12)], today) == today
    assert default_shift([date(2026, 11, 10), date(2026, 11, 15)], today) == date(2026, 11, 15)  # closest
    assert default_shift([date(2026, 11, 11), date(2026, 11, 15)], today) == date(2026, 11, 11)  # tie: earlier
    assert default_shift([date(2026, 11, 1)], today) == date(2026, 11, 1)


def test_no_trip_today_selects_the_closest_day_with_trips(login):
    tomorrow = today_in_vietnam() + timedelta(days=1)
    confirm_on(login, tomorrow)
    data = dashboard(login)
    assert data["shift_date"] == tomorrow.isoformat() and data["shift_dates"] == [tomorrow.isoformat()]
    assert data["today"] == today_in_vietnam().isoformat()


def test_no_trip_at_all_gives_an_empty_dashboard(login):
    data = dashboard(login)
    assert (data["shift_date"], data["trips"], data["alerts"], data["shift_dates"]) == (None, [], [], [])
    assert data["counts"] == {"trips": 0, "warning_open": 0, "critical_open": 0, "critical_overdue": 0}


def test_two_trips_of_one_vehicle_are_never_mixed(trips, base, login):
    tomorrow = today_in_vietnam() + timedelta(days=1)
    later = confirm_on(login, tomorrow)
    vehicle = next(v for v in trips if v in later)
    put(vehicle, 6.0, at(base, 0))                                     # today: Warning alert
    store_directly(vehicle, later[vehicle], 9.5, datetime.combine(tomorrow, datetime.min.time(), VIETNAM) + timedelta(hours=8))

    today_view = dashboard(login)
    tomorrow_view = dashboard(login, shift_date=tomorrow.isoformat())
    assert [(x["trip_code"], x["level"]) for x in today_view["alerts"]] == [(trips[vehicle], "Warning")]
    assert [(x["trip_code"], x["level"]) for x in tomorrow_view["alerts"]] == [(later[vehicle], "Critical")]
    assert {t["trip_code"]: t["latest"]["temperature_c"] for t in today_view["trips"] if t["latest"]} == {trips[vehicle]: 6.0}
    assert {t["trip_code"]: t["latest"]["temperature_c"] for t in tomorrow_view["trips"] if t["latest"]} == {later[vehicle]: 9.5}
    # the other day's open alert is only mentioned, never counted
    assert today_view["other_shifts_open_alerts"] == 1 and today_view["counts"]["critical_open"] == 0
    assert tomorrow_view["other_shifts_open_alerts"] == 1 and tomorrow_view["counts"]["warning_open"] == 0


def test_a_day_without_trips_is_shown_empty_not_filled(trips, login):
    data = dashboard(login, shift_date="2026-01-01")
    assert (data["shift_date"], data["trips"], data["alerts"]) == ("2026-01-01", [], [])


def test_invalid_shift_date_is_refused(login):
    assert login(MANAGER).get("/api/dashboard?shift_date=13-11-2026").status_code == 422


# --- Alerts semantics -----------------------------------------------------------------------------


def test_warning_to_critical_pair_is_listed_and_linked(trips, base, login):
    vehicle, trip = next(iter(trips.items()))
    put(vehicle, 6.0, at(base, 0)); put(vehicle, 9.0, at(base, 1))
    data = dashboard(login)
    warning = next(x for x in data["alerts"] if x["level"] == "Warning")
    critical = next(x for x in data["alerts"] if x["level"] == "Critical")
    assert critical["related_alert_code"] == warning["alert_code"]
    assert data["counts"]["warning_open"] == 1 and data["counts"]["critical_open"] == 1  # alert records, not incidents


def test_resolved_alerts_are_not_listed_acknowledged_ones_are(trips, base, login):
    (a, _), (b, trip_b) = list(trips.items())[:2]
    put(a, 9.0, at(base, 0)); put(b, 9.0, at(base, 0))
    first, second = [x.alert_code for x in sorted(_alerts(), key=lambda x: x.trip_code)]
    with SessionLocal() as db:
        acknowledge(db, first, MONITOR_ID)
        resolve(db, first, MONITOR_ID, "Đóng cửa thùng", "Đã xử lý")
        acknowledge(db, second, MONITOR_ID)
    data = dashboard(login)
    assert [(x["alert_code"], x["status"]) for x in data["alerts"]] == [(second, "Đã xác nhận")]
    assert data["counts"]["critical_open"] == 1


def _alerts():
    with SessionLocal() as db:
        return list(db.scalars(select(Alert)))


def test_overdue_critical_is_flagged_without_writing(trips, base, login):
    vehicle, _ = next(iter(trips.items()))
    put(vehicle, 9.0, at(base, 0), now=datetime.now(UTC) - timedelta(minutes=11))
    data = dashboard(login)
    [alert] = data["alerts"]
    assert alert["overdue"] is True and data["counts"]["critical_overdue"] == 1
    assert alert["escalated_at"] is None  # the dashboard never writes the escalation (Step 8 does)
    with SessionLocal() as db:
        assert db.scalar(select(Alert.escalated_at)) is None


def test_exactly_ten_minutes_is_not_overdue(trips, base, login):
    vehicle, _ = next(iter(trips.items()))
    put(vehicle, 9.0, at(base, 0), now=datetime.now(UTC) - timedelta(minutes=9, seconds=50))
    assert dashboard(login)["counts"]["critical_overdue"] == 0


def test_late_reading_updates_current_status_and_flags_recomputed_alert(trips, base, login):
    vehicle, trip = next(iter(trips.items()))
    put(vehicle, 6.0, at(base, 0))
    put(vehicle, 6.0, at(base, 16))       # Critical by duration
    put(vehicle, 3.0, at(base, 8))        # late Normal: minute 16 becomes Warning again
    data = dashboard(login)
    current = {t["trip_code"]: t for t in data["trips"]}[trip]["latest"]
    assert (current["status"], datetime.fromisoformat(current["recorded_at"])) == ("Warning", utc(at(base, 16)))
    critical = next(x for x in data["alerts"] if x["level"] == "Critical")
    assert critical["recomputed_at"] and critical["event_matches"] is False
    assert all(x["event_matches"] for x in data["alerts"] if x["level"] == "Warning")


def test_alert_shows_on_the_dashboard_as_soon_as_it_is_created(trips, login):
    vehicle, trip = next(iter(trips.items()))
    put(vehicle, 9.0, datetime.now(UTC).replace(microsecond=0))
    [alert] = dashboard(login)["alerts"]
    assert alert["trip_code"] == trip
    assert datetime.now(UTC) - datetime.fromisoformat(alert["raised_at"]) < timedelta(minutes=2)  # NFR02


# --- Permissions (F6, BRD Table 18) ----------------------------------------------------------


@pytest.mark.parametrize(("user", "code"), [(COORDINATOR, 200), (MONITOR, 200), (MANAGER, 200), (DRIVER, 403), (ADMIN, 403)])
def test_permissions_follow_f6(login, user, code):
    assert login(user).get("/api/dashboard").status_code == code


def test_not_logged_in_is_refused(client):
    assert client.get("/api/dashboard").status_code == 401


# --- Read-only and query count ----------------------------------------------------------------


def test_dashboard_never_changes_the_database(trips, base, login):
    vehicle, _ = next(iter(trips.items()))
    put(vehicle, 6.0, at(base, 0)); put(vehicle, 9.0, at(base, 1), now=datetime.now(UTC) - timedelta(minutes=20))
    before = fingerprint()
    for user in (COORDINATOR, MONITOR, MANAGER):
        dashboard(login, user)
        dashboard(login, user, shift_date="2026-01-01")
    assert fingerprint() == before


def test_query_count_does_not_grow_with_alerts(trips, base, login):
    def statements_for_one_call() -> int:
        session = login(MANAGER)
        count = 0

        def counter(*_args):
            nonlocal count
            count += 1

        event.listen(engine, "before_cursor_execute", counter)
        try:
            assert session.get("/api/dashboard").status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", counter)
        return count

    vehicle = list(trips)[0]
    put(vehicle, 9.0, at(base, 0))
    few = statements_for_one_call()
    for index, other in enumerate(list(trips)[1:]):
        for minute in range(4):
            put(other, (6.0, 3.0)[minute % 2], at(base, minute + 10 * index))  # several Warning alerts
    assert len(_alerts()) >= 4
    assert statements_for_one_call() == few


def test_database_has_no_new_table_for_the_dashboard():
    with engine.connect() as connection:
        tables = {r[0] for r in connection.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
    assert not [t for t in tables if "dashboard" in t]

