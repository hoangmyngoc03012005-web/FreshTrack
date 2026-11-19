"""US13 / FR14: history search (TC26). Read-only API over D6 and D7. Test database only."""
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlencode

import pytest
from sqlalchemy import select

from alerts_common import ADMIN, COORDINATOR, DRIVER, MANAGER, MONITOR, MONITOR_ID, base_minute, confirm_today, put, utc
from app.alerts.models import Alert
from app.alerts.service import acknowledge, resolve, sync_trip_alerts
from app.db import Base, SessionLocal, engine
from app.routing.trips import VIETNAM, today_in_vietnam
from app.telemetry.classification import reclassify_from
from app.telemetry.models import TemperatureReading

VN = VIETNAM


@pytest.fixture
def trips(login):
    return confirm_today(login)


@pytest.fixture
def base():
    return base_minute(40)


def at(base, minute, seconds=0):
    return base + timedelta(minutes=minute, seconds=seconds)


def confirm_on(login, day: date) -> dict[str, str]:
    coordinator = login(COORDINATOR)
    plan = coordinator.post("/api/routing/plans").json()
    response = coordinator.post(f"/api/routing/plans/{plan['plan_id']}/confirm", json={"shift_date": day.isoformat()})
    assert response.status_code == 201, response.text
    return {t["vehicle_code"]: t["trip_code"] for t in response.json()["confirmation"]["trips"]}


def store_directly(vehicle, trip_code, temperature, when):
    """For a future shift (the intake refuses future times): same classification and alert code paths."""
    with SessionLocal() as db:
        recorded = when.astimezone(UTC)
        db.add(TemperatureReading(vehicle_code=vehicle, recorded_at=recorded, trip_code=trip_code, temperature_c=temperature))
        db.flush()
        reclassify_from(db, trip_code, recorded)
        sync_trip_alerts(db, trip_code, recorded)
        db.commit()


def get(session, path, **params):
    query = urlencode({k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in params.items() if v is not None})
    return session.get(f"/api/history/{path}" + (f"?{query}" if query else ""))


def ok(session, path, **params):
    response = get(session, path, **params)
    assert response.status_code == 200, response.text
    return response.json()


def all_pages(session, path, page_size=200, **params):
    first = ok(session, path, page=1, page_size=page_size, **params)
    items = list(first["items"])
    for page in range(2, first["pages"] + 1):
        items += ok(session, path, page=page, page_size=page_size, **params)["items"]
    return first["total"], items


def fingerprint():
    with engine.connect() as connection:
        return {t.name: sorted(map(repr, connection.execute(select(t)).all())) for t in Base.metadata.sorted_tables}


@pytest.fixture
def history(trips, base, login):
    """Two trips of the same vehicle (today and tomorrow) plus other vehicles at the same instants."""
    tomorrow = today_in_vietnam() + timedelta(days=1)
    later = confirm_on(login, tomorrow)
    a, b = list(trips)[:2]
    for minute in range(6):  # same instants for two vehicles
        put(a, (3.0, 6.0, 6.5, 9.0, 4.0, 3.5)[minute], at(base, minute))
        put(b, 3.0 + minute / 10, at(base, minute))
    tomorrow_8am = datetime.combine(tomorrow, datetime.min.time(), VN) + timedelta(hours=8)
    for minute in range(3):
        store_directly(a, later[a], 6.0 + minute, tomorrow_8am + timedelta(minutes=minute))
    return {"a": a, "b": b, "trip_a": trips[a], "trip_b": trips[b], "trip_a2": later[a], "tomorrow_8am": tomorrow_8am}


# --- TC26: search by vehicle, trip, time; combined; chart matches ---------------------------------


def test_tc26_search_by_vehicle_returns_every_trip_of_that_vehicle_only(history, login):
    total, rows = all_pages(login(MONITOR), "readings", vehicle_code=history["a"])
    assert total == 9 == len(rows)
    assert {r["vehicle_code"] for r in rows} == {history["a"]}
    assert {r["trip_code"] for r in rows} == {history["trip_a"], history["trip_a2"]}


def test_tc26_search_by_trip_never_mixes_trips_of_the_same_vehicle(history, login):
    session = login(MONITOR)
    today = ok(session, "readings", trip_code=history["trip_a"])
    tomorrow = ok(session, "readings", trip_code=history["trip_a2"])
    assert today["total"] == 6 and {r["trip_code"] for r in today["items"]} == {history["trip_a"]}
    assert tomorrow["total"] == 3 and {r["trip_code"] for r in tomorrow["items"]} == {history["trip_a2"]}


def test_tc26_time_range_is_half_open_and_uses_the_time_zone(history, base, login):
    session = login(MANAGER)
    data = ok(session, "readings", vehicle_code=history["a"], **{"from": at(base, 1), "to": at(base, 4)})
    assert [datetime.fromisoformat(r["recorded_at"]) for r in data["items"]] == [utc(at(base, m)) for m in (1, 2, 3)]
    # the same instants written in UTC give the same result
    same = ok(session, "readings", vehicle_code=history["a"], **{"from": utc(at(base, 1)), "to": utc(at(base, 4))})
    assert same["items"] == data["items"]
    # two consecutive ranges cover everything exactly once
    left = ok(session, "readings", vehicle_code=history["a"], to=at(base, 3))["items"]
    right = ok(session, "readings", vehicle_code=history["a"], **{"from": at(base, 3)})["items"]
    whole = all_pages(session, "readings", vehicle_code=history["a"])[1]
    assert left + right == whole


def test_tc26_combined_filters(history, base, login):
    data = ok(login(COORDINATOR), "readings", vehicle_code=history["a"], trip_code=history["trip_a"],
              **{"from": at(base, 2), "to": at(base, 10)})
    assert [r["temperature_c"] for r in data["items"]] == [6.5, 9.0, 4.0, 3.5]
    mismatch = ok(login(COORDINATOR), "readings", vehicle_code=history["b"], trip_code=history["trip_a"])
    assert mismatch["total"] == 0  # a trip of another vehicle: nothing, never another vehicle's data


def test_tc26_chart_series_is_exactly_the_table_of_the_same_filter(history, base, login):
    session = login(MONITOR)
    params = {"trip_code": history["trip_a"], "from": at(base, 1)}
    series = ok(session, "series", **params)
    total, table = all_pages(session, "readings", page_size=2, **params)
    assert series["total"] == total == len(series["items"]) == 5
    assert series["items"] == table  # same records, same order, same statuses
    with SessionLocal() as db:  # and they match what the system received
        stored = db.scalars(select(TemperatureReading).where(TemperatureReading.trip_code == history["trip_a"],
                                                              TemperatureReading.recorded_at >= utc(at(base, 1)))
                            .order_by(TemperatureReading.recorded_at)).all()
    assert [(r["temperature_c"], r["status"]) for r in series["items"]] == [(s.temperature_c, s.temperature_status) for s in stored]


def test_chart_needs_one_trip(history, login):
    response = get(login(MONITOR), "series", vehicle_code=history["a"])
    assert response.status_code == 422 and "một chuyến" in response.json()["detail"]


# --- Ordering, paging, same instants --------------------------------------------------------------


def test_records_at_the_same_instant_are_ordered_stably_and_paged_without_loss(history, login):
    session = login(MONITOR)
    total, rows = all_pages(session, "readings", page_size=3)
    assert total == len(rows) == 15
    keys = [(r["recorded_at"], r["vehicle_code"]) for r in rows]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)  # ordered, no duplicate, nothing lost
    again = all_pages(session, "readings", page_size=3)[1]
    assert again == rows  # stable between requests


def test_first_middle_last_and_beyond_pages(history, login):
    session = login(MONITOR)
    pages = [ok(session, "readings", page=p, page_size=4) for p in (1, 2, 4, 5)]
    assert [p["pages"] for p in pages] == [4, 4, 4, 4] and pages[0]["total"] == 15
    assert [len(p["items"]) for p in pages] == [4, 4, 3, 0]


@pytest.mark.parametrize("params", [
    {"page": 0}, {"page": "x"}, {"page_size": 0}, {"page_size": 201}, {"from": "2026-11-13T08:00:00"},
    {"from": "not-a-date"}, {"vehicle_code": "X" * 21},
])
def test_invalid_parameters_are_refused(trips, login, params):
    assert get(login(MONITOR), "readings", **params).status_code == 422


def test_reversed_or_empty_time_range_is_refused(trips, base, login):
    session = login(MONITOR)
    for start, end in ((at(base, 5), at(base, 1)), (at(base, 3), at(base, 3))):
        response = get(session, "readings", **{"from": start, "to": end})
        assert response.status_code == 422 and "Khoảng thời gian" in response.json()["detail"]
        assert get(session, "alerts", **{"from": start, "to": end}).status_code == 422


def test_no_data(trips, login):
    session = login(MONITOR)
    assert ok(session, "readings", vehicle_code="XE99") == {"total": 0, "page": 1, "page_size": 200, "pages": 1, "items": []}
    assert ok(session, "alerts", trip_code="CX20000101-XE01")["total"] == 0


def test_options_list_vehicles_and_trips(history, login):
    data = ok(login(COORDINATOR), "options")
    assert set(data["vehicles"]) >= {history["a"], history["b"]}
    codes = [t["trip_code"] for t in data["trips"]]
    assert history["trip_a2"] in codes and history["trip_a"] in codes
    assert codes.index(history["trip_a2"]) < codes.index(history["trip_a"])  # newest shift first


# --- Alert history --------------------------------------------------------------------------------


def test_alert_history_shows_lifecycle_link_and_who_did_what(history, login):
    session = login(MONITOR)
    alerts = ok(session, "alerts", trip_code=history["trip_a"])["items"]
    warning, critical = alerts  # ordered by raised_at, then code
    assert (warning["level"], critical["level"]) == ("Warning", "Critical")
    assert critical["related_alert_code"] == warning["alert_code"]
    with SessionLocal() as db:
        acknowledge(db, critical["alert_code"], MONITOR_ID)
        resolve(db, critical["alert_code"], MONITOR_ID, "Kiểm tra thùng lạnh", "Đã đóng cửa thùng")
    resolved = next(a for a in ok(session, "alerts", trip_code=history["trip_a"])["items"] if a["alert_code"] == critical["alert_code"])
    assert (resolved["status"], resolved["acknowledged_by_name"], resolved["handled_by_name"]) == ("Đã xử lý", "Giám sát Demo", "Giám sát Demo")
    assert resolved["handling_note"] == "Đã đóng cửa thùng" and resolved["action_taken"] == "Kiểm tra thùng lạnh"
    assert resolved["acknowledged_at"] and resolved["handled_at"]


def test_alert_history_filters_by_vehicle_trip_and_raised_time(history, login):
    session = login(MANAGER)
    by_vehicle = ok(session, "alerts", vehicle_code=history["a"])["items"]
    assert {a["trip_code"] for a in by_vehicle} == {history["trip_a"], history["trip_a2"]}
    assert ok(session, "alerts", vehicle_code=history["b"])["total"] == 0
    raised = [datetime.fromisoformat(a["raised_at"]) for a in by_vehicle]
    after = ok(session, "alerts", vehicle_code=history["a"], **{"from": max(raised)})["items"]
    assert [datetime.fromisoformat(a["raised_at"]) for a in after] == [max(raised)]


def test_late_reading_shows_recomputed_statuses_and_marked_alert(trips, base, login):
    vehicle, trip = next(iter(trips.items()))
    put(vehicle, 6.0, at(base, 0))
    put(vehicle, 6.0, at(base, 16))       # Critical by duration
    put(vehicle, 3.0, at(base, 8))        # late Normal
    session = login(MONITOR)
    rows = ok(session, "readings", trip_code=trip)["items"]
    assert [r["status"] for r in rows] == ["Warning", "Normal", "Warning"]  # the recomputed history
    critical = next(a for a in ok(session, "alerts", trip_code=trip)["items"] if a["level"] == "Critical")
    assert critical["recomputed_at"] and critical["event_matches"] is False


def test_history_never_changes_the_database(history, base, login):
    before = fingerprint()
    for user in (COORDINATOR, MONITOR, MANAGER):
        session = login(user)
        for path in ("options", "readings", "alerts"):
            ok(session, path)
        ok(session, "series", trip_code=history["trip_a"])
        ok(session, "readings", vehicle_code=history["a"], page=2, page_size=2)
    assert fingerprint() == before


# --- Permissions (F6) -----------------------------------------------------------------------------


@pytest.mark.parametrize(("user", "code"), [(COORDINATOR, 200), (MONITOR, 200), (MANAGER, 200), (DRIVER, 403), (ADMIN, 403)])
def test_permissions_follow_f6(trips, login, user, code):
    session = login(user)
    for path, params in (("options", {}), ("readings", {}), ("alerts", {}), ("series", {"trip_code": "CX20000101-XE01"})):
        assert get(session, path, **params).status_code == code


def test_not_logged_in_is_refused(client):
    for path in ("options", "readings", "alerts", "series?trip_code=X"):
        assert client.get(f"/api/history/{path}").status_code == 401
