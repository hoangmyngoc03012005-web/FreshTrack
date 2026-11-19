"""Step 13: one trip per driver per shift, and the trip progress Đã chốt -> Đang giao -> Hoàn thành.

Problem 1: a driver takes at most one trip per shift (API 409, driver list without busy drivers, database trigger
for concurrent requests); other shifts stay allowed; a trip is still assigned once; no driver-vehicle binding.
Problem 2: only the assigned driver starts and completes a trip, in order, once; everyone allowed to view trips
sees the status and the start/completion times; existing driver views keep working.
Test database only (conftest).
"""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from alerts_common import ADMIN, COORDINATOR, DRIVER, MANAGER, MONITOR, confirm_today
from app import migrations
from app.db import SessionLocal, engine
from app.routing import router as routing_router
from app.routing.models import TripDriver, TripProgress
from app.routing.trips import today_in_vietnam

DRIVER_A = "ND003"  # taixe01
TODAY = today_in_vietnam()
NOW = datetime.now(UTC)


@pytest.fixture
def driver_b(login):
    created = login(ADMIN).post("/api/users", json={"username": "taixe02", "display_name": "Tài xế B",
                                                    "password": "MatKhau@123", "role": "Tài xế"})
    assert created.status_code == 201, created.text
    return created.json()["user_id"], login("taixe02", "MatKhau@123")


@pytest.fixture
def today_trips(login):
    """Trips of shift D (today), by vehicle."""
    return confirm_today(login)


def confirm_on(login, day) -> dict[str, str]:
    coordinator = login(COORDINATOR)
    plan = coordinator.post("/api/routing/plans").json()
    confirmed = coordinator.post(f"/api/routing/plans/{plan['plan_id']}/confirm", json={"shift_date": day.isoformat()})
    assert confirmed.status_code == 201, confirmed.text
    return {t["vehicle_code"]: t["trip_code"] for t in confirmed.json()["confirmation"]["trips"]}


def assign(login, trip, driver):
    return login(COORDINATOR).put(f"/api/trips/{trip}/driver", json={"driver_user_id": driver})


def trips_by_code(login, user=COORDINATOR):
    return {t["trip_code"]: t for t in login(user).get("/api/trips").json()}


def two(trips):
    (_, first), (_, second), *_ = trips.items()
    return first, second


# --- Problem 1: one trip per driver per shift ---------------------------------------------------------------


def test_driver_a_gets_trip_1_then_is_refused_trip_2_on_the_same_shift(today_trips, login):
    trip1, trip2 = two(today_trips)
    assert assign(login, trip1, DRIVER_A).status_code == 201
    refused = assign(login, trip2, DRIVER_A)
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert trip1 in detail and f"{TODAY:%d/%m/%Y}" in detail and "1 chuyến trong một ca" in detail
    with SessionLocal() as db:
        assert db.get(TripDriver, trip2) is None  # nothing stored for the refused assignment


def test_driver_list_of_a_shift_hides_the_busy_driver_but_keeps_other_shifts(today_trips, login, driver_b):
    trip1, _ = two(today_trips)
    coordinator = login(COORDINATOR)
    assert {DRIVER_A, driver_b[0]} <= {d["user_id"] for d in coordinator.get(f"/api/trips/drivers?shift_date={TODAY}").json()}
    assign(login, trip1, DRIVER_A)
    available_today = {d["user_id"] for d in coordinator.get(f"/api/trips/drivers?shift_date={TODAY}").json()}
    assert DRIVER_A not in available_today and driver_b[0] in available_today
    tomorrow = TODAY + timedelta(days=1)
    assert DRIVER_A in {d["user_id"] for d in coordinator.get(f"/api/trips/drivers?shift_date={tomorrow}").json()}
    # Without a shift the list is unchanged: every account with the Tài xế role.
    assert DRIVER_A in {d["user_id"] for d in coordinator.get("/api/trips/drivers").json()}


def test_driver_a_may_take_a_trip_on_the_next_shift_with_another_vehicle(today_trips, login):
    trip1, _ = two(today_trips)
    assert assign(login, trip1, DRIVER_A).status_code == 201
    tomorrow_trips = confirm_on(login, TODAY + timedelta(days=1))
    other_vehicle = next(code for vehicle, code in tomorrow_trips.items() if not trip1.endswith(vehicle))
    assert assign(login, other_vehicle, DRIVER_A).status_code == 201  # no fixed driver-vehicle binding


def test_driver_b_can_still_take_trip_2_on_the_same_shift(today_trips, login, driver_b):
    trip1, trip2 = two(today_trips)
    assign(login, trip1, DRIVER_A)
    assert assign(login, trip2, driver_b[0]).status_code == 201


def test_a_trip_is_still_assigned_once_and_the_driver_cannot_be_changed(today_trips, login, driver_b):
    trip1, _ = two(today_trips)
    assert assign(login, trip1, DRIVER_A).status_code == 201
    again = assign(login, trip1, driver_b[0])
    assert again.status_code == 409 and "chưa được đặc tả" in again.json()["detail"]
    assert assign(login, trip1, DRIVER_A).status_code == 409
    with SessionLocal() as db:
        assert db.get(TripDriver, trip1).driver_user_id == DRIVER_A


def test_database_refuses_a_second_trip_of_the_shift_even_if_the_api_check_was_passed(today_trips, login):
    """Concurrent assignments: the trigger rejects the second insert that the API check could not see yet."""
    trip1, trip2 = two(today_trips)
    assign(login, trip1, DRIVER_A)
    with SessionLocal() as db:
        db.add(TripDriver(trip_code=trip2, driver_user_id=DRIVER_A, assigned_by="ND001", assigned_at=NOW))
        with pytest.raises(IntegrityError, match="cùng ca"):
            db.commit()


def test_race_lost_after_the_api_check_answers_409_with_the_busy_trip(today_trips, login, monkeypatch):
    """Simulate the race: the pre-check sees no busy trip, another assignment lands, the insert then fails."""
    trip1, trip2 = two(today_trips)
    real = routing_router._busy_trip
    calls = {"n": 0}

    def racing(db, driver_user_id, shift_date):
        calls["n"] += 1
        if calls["n"] == 1:  # the pre-check, just before a concurrent request assigns trip1 to the same driver
            with SessionLocal() as other:
                other.add(TripDriver(trip_code=trip1, driver_user_id=driver_user_id, assigned_by="ND001", assigned_at=NOW))
                other.commit()
            return None
        return real(db, driver_user_id, shift_date)

    monkeypatch.setattr(routing_router, "_busy_trip", racing)
    lost = assign(login, trip2, DRIVER_A)
    assert lost.status_code == 409 and trip1 in lost.json()["detail"]
    with SessionLocal() as db:
        assert db.get(TripDriver, trip2) is None


# --- Problem 2: trip progress ----------------------------------------------------------------------------


def start(session, trip):
    return session.post(f"/api/driver/trips/{trip}/start")


def complete(session, trip):
    return session.post(f"/api/driver/trips/{trip}/complete")


def test_confirmed_trips_show_not_started_with_or_without_a_driver(today_trips, login):
    trip1, trip2 = two(today_trips)
    assign(login, trip1, DRIVER_A)
    for user in (COORDINATOR, MANAGER):
        listed = trips_by_code(login, user)
        assert listed[trip1]["progress"] == "Đã chốt" and listed[trip1]["started_at"] is None
        assert listed[trip2]["progress"] == "Đã chốt" and listed[trip2]["driver"] is None
        assert listed[trip1]["status"] == "Đã chốt"  # the confirmation status is unchanged


def test_assigned_driver_starts_then_completes_and_everyone_sees_the_times(today_trips, login):
    trip1, _ = two(today_trips)
    assign(login, trip1, DRIVER_A)
    driver = login(DRIVER)
    started = start(driver, trip1)
    assert started.status_code == 200 and started.json()["progress"] == "Đang giao" and started.json()["started_at"]
    seen = trips_by_code(login)[trip1]
    assert seen["progress"] == "Đang giao" and seen["started_at"] and seen["completed_at"] is None
    done = complete(driver, trip1)
    assert done.status_code == 200 and done.json()["progress"] == "Hoàn thành"
    seen = trips_by_code(login, MANAGER)[trip1]
    assert seen["progress"] == "Hoàn thành" and seen["completed_at"] >= seen["started_at"]


def test_another_driver_cannot_start_or_complete_the_trip(today_trips, login, driver_b):
    trip1, _ = two(today_trips)
    assign(login, trip1, DRIVER_A)
    other = driver_b[1]
    assert start(other, trip1).status_code == 404
    start(login(DRIVER), trip1)
    assert complete(other, trip1).status_code == 404
    assert trips_by_code(login)[trip1]["progress"] == "Đang giao"


def test_a_trip_without_a_driver_cannot_be_started(today_trips, login):
    _, unassigned = two(today_trips)
    assert start(login(DRIVER), unassigned).status_code == 404
    with SessionLocal() as db:
        assert db.get(TripProgress, unassigned) is None


def test_no_skipped_or_repeated_step(today_trips, login):
    trip1, _ = two(today_trips)
    assign(login, trip1, DRIVER_A)
    driver = login(DRIVER)
    not_started = complete(driver, trip1)
    assert not_started.status_code == 409 and "chưa bắt đầu" in not_started.json()["detail"]
    assert start(driver, trip1).status_code == 200
    assert start(driver, trip1).status_code == 409  # already Đang giao
    assert complete(driver, trip1).status_code == 200
    restart = start(driver, trip1)
    assert restart.status_code == 409 and "hoàn thành" in restart.json()["detail"]
    assert complete(driver, trip1).status_code == 409
    assert trips_by_code(login)[trip1]["progress"] == "Hoàn thành"


def test_assigning_a_driver_does_not_change_the_progress(today_trips, login):
    trip1, _ = two(today_trips)
    assert assign(login, trip1, DRIVER_A).json()["progress"] == "Đã chốt"


@pytest.mark.parametrize("user", [COORDINATOR, MONITOR, MANAGER, ADMIN])
def test_only_the_driver_role_uses_the_progress_actions(today_trips, login, user):
    trip1, _ = two(today_trips)
    assign(login, trip1, DRIVER_A)
    session = login(user)
    assert start(session, trip1).status_code == 403 and complete(session, trip1).status_code == 403


def test_database_triggers_protect_the_progress(today_trips, login, driver_b):
    trip1, trip2 = two(today_trips)
    assign(login, trip1, DRIVER_A)
    with SessionLocal() as db:  # started by someone who is not the assigned driver
        db.add(TripProgress(trip_code=trip1, started_at=NOW, started_by=driver_b[0]))
        with pytest.raises(IntegrityError):
            db.commit()
    with SessionLocal() as db:  # inserted as already completed (skipping Đang giao)
        db.add(TripProgress(trip_code=trip1, started_at=NOW, started_by=DRIVER_A, completed_at=NOW, completed_by=DRIVER_A))
        with pytest.raises(IntegrityError):
            db.commit()
    driver = login(DRIVER)
    start(driver, trip1)
    complete(driver, trip1)
    with engine.begin() as connection, pytest.raises(IntegrityError):  # a completed trip never changes again
        connection.exec_driver_sql("UPDATE trip_progress SET completed_at = NULL, completed_by = NULL WHERE trip_code = ?", (trip1,))


def test_driver_views_keep_working_with_the_progress(today_trips, login):
    trip1, _ = two(today_trips)
    assign(login, trip1, DRIVER_A)
    driver = login(DRIVER)
    start(driver, trip1)
    listed = driver.get("/api/driver/trips").json()
    assert [t["trip_code"] for t in listed] == [trip1] and listed[0]["progress"] == "Đang giao"
    assert [s["sequence"] for s in listed[0]["stops"]] == list(range(1, len(listed[0]["stops"]) + 1))
    assert driver.get(f"/api/driver/trips/{trip1}").json()["stops"] == listed[0]["stops"]
    assert driver.get("/api/driver/notifications").status_code == 200


def test_migration_installs_the_triggers_once():
    with engine.connect() as connection:
        names = {row[0] for row in connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
    assert {"trg_trip_drivers_one_per_shift", "trg_trip_progress_start_by_driver", "trg_trip_progress_update_rules"} <= names
    assert migrations.upgrade(engine) == []  # nothing left to do on a database already upgraded
