"""US15 / FR17 (Step 11.3): the driver sees their own trip and receives Critical alert notifications.

Approved scope: the Coordinator assigns a driver to a confirmed trip once (P2.6; changing it is not
specified: 409; since Step 13 at most one trip per driver per shift, see test_trip_assignment_progress.py). A driver sees only their trips (AC 15-1, TC28) and any
other trip is hidden (AC 15-3). Notifications are Critical alerts only (BRULE08, Data Dictionary 5.2.5 d)
with a receipt button; the confirmation is stored on the alert (D7) and does not change the handling
lifecycle. Route-adjustment notifications (part of AC 15-2 / TC29) depend on FR04/FR08 and are NOT built.
Test database only; extra driver accounts are created through the existing admin API (FR18).
"""
from datetime import timedelta

import pytest
from sqlalchemy import inspect, select

from alerts_common import (
    ADMIN, COORDINATOR, DRIVER, MANAGER, MONITOR, MONITOR_ID, alerts, base_minute, confirm_today, put,
)
from app import migrations
from app.alerts import service as alert_service
from app.db import Base, SessionLocal, engine
from app.routing.models import TripDriver

DRIVER_ID = "ND003"  # taixe01


@pytest.fixture
def trips(login):
    return confirm_today(login)


@pytest.fixture
def second_driver(login):
    admin = login(ADMIN)
    created = admin.post("/api/users", json={"username": "taixe02", "display_name": "Tài xế Thử 2",
                                             "password": "MatKhau@123", "role": "Tài xế"})
    assert created.status_code == 201, created.text
    return created.json()["user_id"], login("taixe02", "MatKhau@123")


def assign(login, trip_code, driver_id):
    return login(COORDINATOR).put(f"/api/trips/{trip_code}/driver", json={"driver_user_id": driver_id})


def items(trips):
    return list(trips.items())


# --- P2.6 assignment -------------------------------------------------------------------------------


def test_coordinator_lists_driver_accounts_and_assigns_a_trip(trips, login):
    options = login(COORDINATOR).get("/api/trips/drivers").json()
    assert {"user_id": DRIVER_ID, "display_name": "Tài xế Demo"} in options
    assert all(o["user_id"] != "ND001" for o in options)  # only Tài xế accounts
    (vehicle, trip), *_ = items(trips)
    response = assign(login, trip, DRIVER_ID)
    assert response.status_code == 201
    assert response.json()["driver"]["user_id"] == DRIVER_ID and response.json()["driver"]["display_name"] == "Tài xế Demo"
    listed = {t["trip_code"]: t for t in login(COORDINATOR).get("/api/trips").json()}
    assert listed[trip]["driver"]["user_id"] == DRIVER_ID
    assert all(listed[t]["driver"] is None for t in listed if t != trip)


def test_a_trip_is_assigned_once_changing_the_driver_is_refused(trips, login, second_driver):
    (vehicle, trip), *_ = items(trips)
    assert assign(login, trip, DRIVER_ID).status_code == 201
    again = assign(login, trip, second_driver[0])
    assert again.status_code == 409 and "chưa được đặc tả" in again.json()["detail"]
    with SessionLocal() as db:
        assert db.get(TripDriver, trip).driver_user_id == DRIVER_ID


def test_only_accounts_with_the_driver_role_can_be_assigned(trips, login):
    (vehicle, trip), *_ = items(trips)
    for user_id in ("ND001", "ND002", "ND999"):  # coordinator, monitor, unknown
        assert assign(login, trip, user_id).status_code == 422
    assert login(COORDINATOR).put("/api/trips/CX20000101-XE01/driver", json={"driver_user_id": DRIVER_ID}).status_code == 404


def test_one_driver_gets_at_most_one_trip_per_shift(trips, login):
    # Step 13 replaces the Step 11.3 rule "no limit on trips per driver" (approved change).
    (_, first), (_, second), *_ = items(trips)
    assert assign(login, first, DRIVER_ID).status_code == 201
    refused = assign(login, second, DRIVER_ID)
    assert refused.status_code == 409 and first in refused.json()["detail"]


@pytest.mark.parametrize("user", [MONITOR, MANAGER, DRIVER, ADMIN])
def test_only_the_coordinator_assigns_drivers(trips, login, user):
    (vehicle, trip), *_ = items(trips)
    session = login(user)
    assert session.put(f"/api/trips/{trip}/driver", json={"driver_user_id": DRIVER_ID}).status_code == 403
    assert session.get("/api/trips/drivers").status_code == 403


# --- TC28 / AC 15-1 / AC 15-3: the driver's own trip -----------------------------------------------


def test_tc28_driver_sees_only_the_assigned_trip_with_order_and_expected_time(trips, login, second_driver):
    (v1, mine), (v2, other), *_ = items(trips)
    assign(login, mine, DRIVER_ID)
    assign(login, other, second_driver[0])
    driver = login(DRIVER)
    listed = driver.get("/api/driver/trips").json()
    assert [t["trip_code"] for t in listed] == [mine]
    trip = listed[0]
    assert [s["sequence"] for s in trip["stops"]] == list(range(1, len(trip["stops"]) + 1)) and trip["stops"]
    assert trip["duration_min"] > 0 and trip["warehouse"]["code"]
    coordinator_view = next(t for t in login(COORDINATOR).get("/api/trips").json() if t["trip_code"] == mine)
    assert trip["stops"] == coordinator_view["stops"] and trip["duration_min"] == coordinator_view["duration_min"]
    assert driver.get(f"/api/driver/trips/{mine}").status_code == 200


def test_ac15_3_another_drivers_trip_is_not_shown(trips, login, second_driver):
    (v1, mine), (v2, other), (v3, unassigned) = items(trips)[:3]
    assign(login, mine, DRIVER_ID)
    assign(login, other, second_driver[0])
    driver = login(DRIVER)
    for code in (other, unassigned, "CX20000101-XE01"):
        response = driver.get(f"/api/driver/trips/{code}")
        assert response.status_code == 404  # existence not revealed
    assert other not in [t["trip_code"] for t in driver.get("/api/driver/trips").json()]
    assert [t["trip_code"] for t in second_driver[1].get("/api/driver/trips").json()] == [other]


def test_a_driver_without_an_assignment_sees_nothing(trips, login):
    driver = login(DRIVER)
    assert driver.get("/api/driver/trips").json() == [] and driver.get("/api/driver/notifications").json() == []


def test_drivers_still_have_no_access_to_the_planning_and_monitoring_apis(trips, login):
    driver = login(DRIVER)
    for path in ("/api/trips", "/api/alerts", "/api/dashboard", "/api/telemetry/trips"):
        assert driver.get(path).status_code == 403, path


@pytest.mark.parametrize("user", [COORDINATOR, MONITOR, MANAGER, ADMIN])
def test_driver_routes_are_for_the_driver_role_only(trips, login, user):
    session = login(user)
    assert session.get("/api/driver/trips").status_code == 403
    assert session.get("/api/driver/notifications").status_code == 403
    assert session.post("/api/driver/notifications/CB00001/ack").status_code == 403


# --- TC29 (temperature part) / AC 15-2: Critical notifications ---------------------------------------


def _abnormal(vehicle, base):
    put(vehicle, 6.0, base)  # Warning
    put(vehicle, 9.0, base + timedelta(minutes=1))  # Critical


def test_tc29_critical_alert_reaches_the_assigned_driver_only(trips, login, second_driver):
    (v1, mine), (v2, other), *_ = items(trips)
    assign(login, mine, DRIVER_ID)
    assign(login, other, second_driver[0])
    base = base_minute(30)
    _abnormal(v1, base)
    _abnormal(v2, base)
    critical_mine = next(a for a in alerts(mine) if a.level == "Critical")
    notes = login(DRIVER).get("/api/driver/notifications").json()
    assert [n["alert_code"] for n in notes] == [critical_mine.alert_code]  # no Warning, no other driver's alert
    assert notes[0]["level"] == "Critical" and notes[0]["trip_code"] == mine and notes[0]["driver_ack_at"] is None
    assert all(n["trip_code"] == other for n in second_driver[1].get("/api/driver/notifications").json())


def test_tc29_warning_and_connection_lost_are_not_sent_to_the_driver(trips, login):
    from app.telemetry import no_data
    (v1, mine), *_ = items(trips)
    assign(login, mine, DRIVER_ID)
    base = base_minute(40)
    put(v1, 6.0, base, now=base + timedelta(seconds=5))  # Warning only
    with SessionLocal() as db:
        no_data.check(db, (base + timedelta(minutes=4)).astimezone())  # "Mất kết nối"
    assert {a.alert_type for a in alerts(mine)} == {"Vượt ngưỡng nhiệt độ", "Mất kết nối"}
    assert login(DRIVER).get("/api/driver/notifications").json() == []


def test_tc29_driver_confirms_receipt_once_without_touching_the_lifecycle(trips, login):
    (v1, mine), *_ = items(trips)
    assign(login, mine, DRIVER_ID)
    _abnormal(v1, base_minute(30))
    critical = next(a for a in alerts(mine) if a.level == "Critical")
    driver = login(DRIVER)
    done = driver.post(f"/api/driver/notifications/{critical.alert_code}/ack")
    assert done.status_code == 200 and done.json()["driver_ack_at"]
    again = driver.post(f"/api/driver/notifications/{critical.alert_code}/ack")
    assert again.status_code == 409
    stored = next(a for a in alerts(mine) if a.alert_code == critical.alert_code)
    assert stored.driver_ack_by == DRIVER_ID and stored.status == "Mới" and stored.acknowledged_by is None
    monitor_view = next(a for a in login(MONITOR).get("/api/alerts").json() if a["alert_code"] == critical.alert_code)
    assert monitor_view["driver_ack_by_name"] == "Tài xế Demo" and monitor_view["driver_ack_at"]
    # the monitor's lifecycle still works as before
    with SessionLocal() as db:
        alert_service.acknowledge(db, critical.alert_code, MONITOR_ID)


def test_a_driver_cannot_confirm_alerts_of_other_trips_or_non_critical_alerts(trips, login, second_driver):
    (v1, mine), (v2, other), *_ = items(trips)
    assign(login, mine, DRIVER_ID)
    assign(login, other, second_driver[0])
    base = base_minute(30)
    _abnormal(v1, base)
    _abnormal(v2, base)
    others_critical = next(a for a in alerts(other) if a.level == "Critical")
    my_warning = next(a for a in alerts(mine) if a.level == "Warning")
    driver = login(DRIVER)
    for code in (others_critical.alert_code, my_warning.alert_code, "CB99999"):
        assert driver.post(f"/api/driver/notifications/{code}/ack").status_code == 404
    assert all(a.driver_ack_by is None for a in alerts())


def test_critical_alert_raised_before_the_assignment_is_shown_once_assigned(trips, login):
    (v1, mine), *_ = items(trips)
    _abnormal(v1, base_minute(30))
    driver = login(DRIVER)
    assert driver.get("/api/driver/notifications").json() == []
    assign(login, mine, DRIVER_ID)
    assert len(driver.get("/api/driver/notifications").json()) == 1


def test_database_keeps_driver_confirmation_on_critical_alerts_only(trips, login):
    (v1, mine), *_ = items(trips)
    put(v1, 6.0, base_minute(30))
    warning = alerts(mine)[0]
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    with engine.connect() as connection, pytest.raises(IntegrityError):
        connection.execute(text("UPDATE alerts SET driver_ack_by = 'ND003', driver_ack_at = '2026-11-18 01:00:00' "
                                "WHERE alert_code = :code"), {"code": warning.alert_code})
        connection.commit()


# --- migration of a Step 11.2 database --------------------------------------------------------------


def test_migration_from_step_11_2_only_adds_and_runs_once(tmp_path):
    import re
    import sqlite3
    from sqlalchemy import create_engine
    from sqlalchemy.schema import CreateIndex, CreateTable
    from app.alerts.models import Alert
    path = tmp_path / "step11_2.db"
    legacy = create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(legacy, tables=[t for n, t in Base.metadata.tables.items() if n not in ("trip_drivers", "alerts")])
    ddl = str(CreateTable(Alert.__table__).compile(legacy))  # Step 11.2 shape: the same table without driver fields
    ddl = re.sub(r",\s*\)\s*$", "\n)", "\n".join(line for line in ddl.splitlines() if "driver_ack" not in line).strip())
    with sqlite3.connect(path) as raw:
        raw.execute(ddl)
        for index in Alert.__table__.indexes:
            raw.execute(str(CreateIndex(index).compile(legacy)))
        assert "driver_ack_by" not in [r[1] for r in raw.execute("PRAGMA table_info(alerts)")]

    def start():
        Base.metadata.create_all(legacy)
        return migrations.upgrade(legacy)

    assert {"alerts.driver_ack_by", "alerts.driver_ack_at"} <= set(start())
    assert start() == []
    assert "trip_drivers" in inspect(legacy).get_table_names()
    assert {"driver_ack_by", "driver_ack_at"} <= {c["name"] for c in inspect(legacy).get_columns("alerts")}
    legacy.dispose()
