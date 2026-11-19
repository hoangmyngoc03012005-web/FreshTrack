"""US05 / FR05: confirm a plan and create trips. TC11, TC12, BRULE01 (4) and integrity."""
from datetime import timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError

from app import migrations
from app.db import SessionLocal, engine
from app.routing import trips as trip_service
from app.routing.models import PlanConfirmation, Trip
from app.routing.trips import today_in_vietnam

COORDINATOR, MONITOR, DRIVER, MANAGER, ADMIN = "dieuphoi01", "giamsat01", "taixe01", "quanly01", "quantri01"
TODAY = today_in_vietnam()


def confirm(session, plan_id, day=TODAY):
    return session.post(f"/api/routing/plans/{plan_id}/confirm", json={"shift_date": day.isoformat()})


@pytest.fixture
def coordinator(login):
    return login(COORDINATOR)


@pytest.fixture
def plan(coordinator):
    response = coordinator.post("/api/routing/plans")
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def confirmed(coordinator, plan):
    response = confirm(coordinator, plan["plan_id"])
    assert response.status_code == 201, response.text
    return response.json()


def stored_trips(plan_id=None):
    with SessionLocal() as db:
        query = select(Trip) if plan_id is None else select(Trip).where(Trip.plan_id == plan_id)
        return list(db.scalars(query))


def confirmations():
    with SessionLocal() as db:
        return list(db.scalars(select(PlanConfirmation)))


# --- TC11: confirm and create trips -----------------------------------------------------


def test_tc11_one_trip_per_route_each_bound_to_its_vehicle(plan, confirmed):
    trips = {t["route_id"]: t for t in confirmed["confirmation"]["trips"]}

    assert len(trips) == len(plan["routes"])
    for route in plan["routes"]:
        trip = trips[route["route_id"]]
        assert trip["vehicle_code"] == route["vehicle_code"]
        assert trip["trip_code"] == f"CX{TODAY:%Y%m%d}-{route['vehicle_code']}"
        assert trip["status"] == "Đã chốt"


def test_tc11_trip_codes_are_unique_and_stored(confirmed):
    codes = [t["trip_code"] for t in confirmed["confirmation"]["trips"]]

    assert len(codes) == len(set(codes))
    assert sorted(t.trip_code for t in stored_trips(confirmed["plan_id"])) == sorted(codes)


def test_tc11_no_trip_for_unused_vehicles(plan, confirmed):
    with_trip = {t["vehicle_code"] for t in confirmed["confirmation"]["trips"]}

    assert with_trip.isdisjoint(plan["unused_vehicles"])
    assert len(with_trip) == len(plan["routes"]) < 4  # the sample plan leaves one vehicle unused


def test_tc11_confirmation_records_who_when_and_shift(confirmed):
    confirmation = confirmed["confirmation"]

    assert confirmation["shift_date"] == TODAY.isoformat()
    assert confirmation["confirmed_by"] == "Điều phối Demo"
    assert confirmed["routes"] and all(r["status"] == "Đã chốt" and r["trip_code"] for r in confirmed["routes"])
    with SessionLocal() as db:
        stored = db.get(PlanConfirmation, confirmed["plan_id"])
        assert stored.confirmed_by == "ND001" and stored.shift_date == TODAY


def test_tc11_routes_and_stops_are_kept_unchanged(plan, confirmed):
    for before, after in zip(plan["routes"], confirmed["routes"]):
        assert after["stops"] == before["stops"]
        assert (after["load_kg"], after["distance_km"], after["duration_min"]) == (
            before["load_kg"], before["distance_km"], before["duration_min"]
        )


def test_trip_list_shows_order_and_metrics(login, plan, confirmed):
    listed = login(MANAGER).get("/api/trips").json()

    assert {t["trip_code"] for t in listed} == {t["trip_code"] for t in confirmed["confirmation"]["trips"]}
    by_route = {r["route_id"]: r for r in plan["routes"]}
    for trip in listed:
        route = by_route[trip["route_id"]]
        assert trip["stops"] == route["stops"] and trip["load_kg"] == route["load_kg"]
        assert trip["warehouse"]["code"] == "KHO01" and trip["status"] == "Đã chốt"


def test_trip_list_filters_by_shift(login, confirmed):
    session = login(COORDINATOR)

    assert len(session.get("/api/trips", params={"shift_date": TODAY.isoformat()}).json()) == len(confirmed["routes"])
    assert session.get("/api/trips", params={"shift_date": (TODAY + timedelta(days=9)).isoformat()}).json() == []


def test_latest_plan_reports_confirmation(login, confirmed):
    latest = login(MONITOR).get("/api/routing/plans/latest").json()["plan"]

    assert latest["confirmation"] == confirmed["confirmation"]


def test_unconfirmed_plan_shows_not_confirmed(plan):
    assert plan["confirmation"] is None
    assert all(r["status"] == "Chưa chốt" and r["trip_code"] is None for r in plan["routes"])


# --- Duplicates and BRULE01 (4): at most one trip per vehicle per shift ------------------


def test_confirming_twice_is_rejected_and_adds_nothing(coordinator, confirmed):
    before = len(stored_trips())

    again = confirm(coordinator, confirmed["plan_id"])
    other_day = confirm(coordinator, confirmed["plan_id"], TODAY + timedelta(days=1))

    assert again.status_code == other_day.status_code == 409
    assert "đã được chốt" in again.json()["detail"]
    assert len(stored_trips()) == before and len(confirmations()) == 1


def test_second_plan_same_shift_with_same_vehicles_is_rejected(coordinator, confirmed):
    second = coordinator.post("/api/routing/plans").json()

    response = confirm(coordinator, second["plan_id"])

    assert response.status_code == 409
    assert "đã có chuyến trong ca" in response.json()["detail"]
    assert stored_trips(second["plan_id"]) == []


def test_second_plan_on_another_shift_is_accepted(coordinator, confirmed):
    second = coordinator.post("/api/routing/plans").json()

    response = confirm(coordinator, second["plan_id"], TODAY + timedelta(days=1))

    assert response.status_code == 201
    assert len(stored_trips(second["plan_id"])) == len(second["routes"])


# --- Invalid input ----------------------------------------------------------------------


def test_past_shift_is_rejected(coordinator, plan):
    response = confirm(coordinator, plan["plan_id"], TODAY - timedelta(days=1))

    assert response.status_code == 422
    assert "đã qua" in response.json()["detail"]
    assert confirmations() == []


@pytest.mark.parametrize("body", [{}, {"shift_date": "12/11/2026"}, {"shift_date": "2026-13-40"}])
def test_malformed_shift_is_rejected(coordinator, plan, body):
    assert coordinator.post(f"/api/routing/plans/{plan['plan_id']}/confirm", json=body).status_code == 422


def test_unknown_plan_returns_404(coordinator):
    assert confirm(coordinator, "PA9999").status_code == 404
    assert coordinator.get("/api/routing/plans/PA9999/readiness").status_code == 404


@pytest.mark.parametrize(
    "edit, message",
    [
        (lambda s: s.put("/api/distribution/stores/CH01/demand", json={"demand_kg": 121}), "Nhu cầu đã thay đổi: CH01."),
        (lambda s: s.patch("/api/distribution/stores/CH02", json={"latitude": 10.05, "longitude": 105.77}), "Tọa độ đã thay đổi: CH02."),
        (lambda s: s.patch("/api/distribution/vehicles/XE01", json={"capacity_kg": 1100}), "Tải trọng đã thay đổi: XE01."),
        (lambda s: s.post("/api/distribution/vehicles", json={"vehicle_code": "XE05", "capacity_kg": 800}), "phương tiện mới"),
        (lambda s: s.post("/api/distribution/stores", json={"store_code": "CH19", "latitude": 10.01, "longitude": 105.77}), "cửa hàng mới"),
        (lambda s: s.put("/api/distribution/warehouse", json={"warehouse_code": "KHO01", "latitude": 10.03, "longitude": 105.75}), "Kho trung tâm đã thay đổi."),
    ],
)
def test_plan_made_on_outdated_data_cannot_be_confirmed(coordinator, plan, edit, message):
    edit(coordinator)

    response = confirm(coordinator, plan["plan_id"])

    assert response.status_code == 422
    assert "cần tối ưu lại tuyến" in response.json()["detail"] and message in response.json()["detail"]
    assert confirmations() == [] and stored_trips() == []


def test_readiness_reports_ready_and_problems(coordinator, plan):
    ready = coordinator.get(f"/api/routing/plans/{plan['plan_id']}/readiness").json()
    assert ready == {"shift_date": TODAY.isoformat(), "ready": True, "conflicts": [], "problems": []}

    coordinator.put("/api/distribution/stores/CH01/demand", json={"demand_kg": 121})
    past = (TODAY - timedelta(days=1)).isoformat()
    report = coordinator.get(f"/api/routing/plans/{plan['plan_id']}/readiness", params={"shift_date": past}).json()

    assert report["ready"] is False and len(report["problems"]) == 2


def test_readiness_does_not_change_anything(coordinator, plan):
    coordinator.get(f"/api/routing/plans/{plan['plan_id']}/readiness")

    assert confirmations() == [] and stored_trips() == []


# --- Atomicity: a failure leaves no partial data ----------------------------------------


def test_failure_during_save_leaves_no_partial_data(coordinator, plan, monkeypatch):
    # Bypass the pre-check and plant a clash on the last vehicle, so the database rejects the commit.
    monkeypatch.setattr(trip_service, "check", lambda db, plan, day: ([], []))
    second = coordinator.post("/api/routing/plans").json()
    # The 4 identical vehicles leave one unused, and the solver may leave a different one in each plan:
    # pick a vehicle that both plans use (always at least 2 when each uses 3 of the 4).
    shared = {r["vehicle_code"] for r in second["routes"]}
    vehicle = next(r["vehicle_code"] for r in plan["routes"] if r["vehicle_code"] in shared)
    second_route = next(r for r in second["routes"] if r["vehicle_code"] == vehicle)
    with engine.begin() as c:
        c.exec_driver_sql("INSERT INTO plan_confirmations VALUES (?, ?, '2026-01-01 00:00:00', 'ND001')", (second["plan_id"], TODAY.isoformat()))
        c.exec_driver_sql(
            "INSERT INTO trips VALUES (?, ?, ?, ?, ?, 'Đã chốt')",
            (f"X-{vehicle}", second["plan_id"], second_route["route_id"], vehicle, TODAY.isoformat()),
        )

    response = confirm(coordinator, plan["plan_id"])

    assert response.status_code == 409
    assert "Không có thay đổi nào được lưu" in response.json()["detail"]
    assert stored_trips(plan["plan_id"]) == []
    assert [c.plan_id for c in confirmations()] == [second["plan_id"]]


# --- TC12: a confirmed plan cannot be changed (database locks) --------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE route_stops SET sequence = sequence + 100 WHERE route_id = :route",
        "DELETE FROM route_stops WHERE route_id = :route",
        "INSERT INTO route_stops VALUES (:route, 99, 'CH01', 10, 105, 1)",
        "UPDATE routes SET load_kg = 1 WHERE route_id = :route",
        "DELETE FROM routes WHERE route_id = :route",
        "UPDATE plan_vehicles SET capacity_kg = 1 WHERE plan_id = :plan",
        "DELETE FROM plan_vehicles WHERE plan_id = :plan",
        "UPDATE route_plans SET solver_seconds = 0 WHERE plan_id = :plan",
        "DELETE FROM route_plans WHERE plan_id = :plan",
        "UPDATE trips SET vehicle_code = 'XE04' WHERE plan_id = :plan",
        "UPDATE plan_confirmations SET shift_date = '2030-01-01' WHERE plan_id = :plan",
    ],
)
def test_tc12_confirmed_plan_is_locked_in_the_database(confirmed, statement):
    from sqlalchemy import text

    params = {"route": confirmed["routes"][0]["route_id"], "plan": confirmed["plan_id"]}
    with engine.connect() as connection, pytest.raises(IntegrityError) as error:
        connection.execute(text(statement), params)
    assert "Phương án đã chốt" in str(error.value)


def test_tc12_unconfirmed_plan_is_not_locked(plan):
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE routes SET load_kg = load_kg WHERE route_id = ?", (plan["routes"][0]["route_id"],))


def test_tc12_later_data_edits_do_not_change_trips(login, coordinator, confirmed):
    before = login(MANAGER).get("/api/trips").json()
    coordinator.put("/api/distribution/stores/CH01/demand", json={"demand_kg": 999})
    coordinator.patch("/api/distribution/vehicles/XE01", json={"capacity_kg": 300})

    assert login(MANAGER).get("/api/trips").json() == before


@pytest.mark.parametrize(
    "values",
    [
        ("BAD-1", "{plan}", "{route}", "XE04", "{day}"),  # vehicle differs from the route's vehicle
        ("BAD-2", "{plan}", "{route}", "{vehicle}", "2030-01-01"),  # shift differs from the confirmation
        ("BAD-3", "{plan}", "PA9999-01", "{vehicle}", "{day}"),  # route does not exist
    ],
)
def test_database_rejects_inconsistent_trips(confirmed, values):
    route = confirmed["routes"][0]
    filled = [v.format(plan=confirmed["plan_id"], route=route["route_id"], vehicle=route["vehicle_code"], day=TODAY.isoformat()) for v in values]
    with engine.connect() as connection, pytest.raises(IntegrityError):
        connection.exec_driver_sql("INSERT INTO trips VALUES (?, ?, ?, ?, ?, 'Đã chốt')", tuple(filled))


def test_database_rejects_second_trip_for_route_or_vehicle_shift(confirmed):
    route = confirmed["routes"][0]
    with engine.connect() as connection, pytest.raises(IntegrityError):
        connection.exec_driver_sql(
            "INSERT INTO trips VALUES ('DUP', ?, ?, ?, ?, 'Đã chốt')",
            (confirmed["plan_id"], route["route_id"], route["vehicle_code"], TODAY.isoformat()),
        )


def test_database_rejects_unknown_status(plan):
    route = plan["routes"][0]
    with engine.begin() as c:
        c.exec_driver_sql("INSERT INTO plan_confirmations VALUES (?, ?, '2026-01-01 00:00:00', 'ND001')", (plan["plan_id"], TODAY.isoformat()))
    with engine.connect() as connection, pytest.raises(IntegrityError):
        connection.exec_driver_sql(
            "INSERT INTO trips VALUES ('S', ?, ?, ?, ?, 'Đang chạy')",
            (plan["plan_id"], route["route_id"], route["vehicle_code"], TODAY.isoformat()),
        )


# --- Earlier steps still work on a confirmed plan ---------------------------------------


def test_comparison_still_works_for_a_confirmed_plan(coordinator, confirmed):
    response = coordinator.post("/api/evaluation/comparisons", json={"plan_id": confirmed["plan_id"]})

    assert response.status_code == 201
    assert response.json()["distance"]["optimised"] == pytest.approx(confirmed["total_distance_km"])


def test_new_optimisation_after_confirmation_still_allowed(coordinator, confirmed):
    response = coordinator.post("/api/routing/plans")

    assert response.status_code == 201 and response.json()["confirmation"] is None


# --- Permissions: F2 "Sửa" confirms; F2 "Xem" views trips -------------------------------


@pytest.mark.parametrize(
    "username, run, view",
    [(COORDINATOR, 201, 200), (MONITOR, 403, 200), (MANAGER, 403, 200), (DRIVER, 403, 403), (ADMIN, 403, 403)],
)
def test_permissions_per_role(login, plan, username, run, view):
    session = login(username)

    assert confirm(session, plan["plan_id"]).status_code == run
    assert session.get("/api/trips").status_code == view
    assert session.get(f"/api/routing/plans/{plan['plan_id']}/readiness").status_code == (200 if run == 201 else 403)


@pytest.mark.parametrize("username", [MONITOR, MANAGER, DRIVER, ADMIN])
def test_blocked_confirmation_creates_nothing(login, plan, username):
    confirm(login(username), plan["plan_id"])

    assert confirmations() == [] and stored_trips() == []


def test_anonymous_is_rejected(client, plan):
    assert confirm(client, plan["plan_id"]).status_code == 401
    assert client.get("/api/trips").status_code == 401


# --- Upgrading a database from Step 4 ---------------------------------------------------


def test_migration_installs_locks_once(tmp_path):
    old = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with old.begin() as c:
        for statement in (
            # Tables as a Step 4 database has them (snapshot columns already present).
            "CREATE TABLE route_plans (plan_id TEXT PRIMARY KEY, warehouse_code TEXT, warehouse_latitude FLOAT, warehouse_longitude FLOAT)",
            "CREATE TABLE routes (route_id TEXT PRIMARY KEY, plan_id TEXT, vehicle_code TEXT, load_kg FLOAT)",
            "CREATE TABLE route_stops (route_id TEXT, sequence INT, store_code TEXT, latitude FLOAT, longitude FLOAT, demand_kg FLOAT)",
            "CREATE TABLE plan_vehicles (plan_id TEXT, vehicle_code TEXT, capacity_kg FLOAT)",
            "CREATE TABLE plan_confirmations (plan_id TEXT PRIMARY KEY, shift_date DATE)",
            "CREATE TABLE trips (trip_code TEXT PRIMARY KEY, plan_id TEXT, route_id TEXT, vehicle_code TEXT, shift_date DATE)",
        ):
            c.exec_driver_sql(statement)

    first = migrations.upgrade(old)

    assert len([d for d in first if d.startswith("trg_")]) == 12
    assert migrations.upgrade(old) == []
    with old.connect() as c:
        assert c.exec_driver_sql("SELECT 1 FROM sqlite_master WHERE name = 'uq_route_identity'").scalar() == 1
