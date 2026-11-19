"""US02 / FR02 and US03 / FR03: TC04-TC07, TC34-TC35 and permissions."""
import math
import time

import pytest
from sqlalchemy import delete, update

from app.config import settings
from app.db import SessionLocal, engine
from app.distribution.models import StoreDemand, Vehicle, Warehouse
from app.routing import cvrp
from app.routing.metrics import distance_matrix, haversine_km
from app.routing.models import Route, RoutePlan, RouteStop

COORDINATOR, MONITOR, DRIVER, MANAGER, ADMIN = "dieuphoi01", "giamsat01", "taixe01", "quanly01", "quantri01"


def manual_road_km(a, b):
    """BRULE02 written out independently from the application code."""
    phi1, phi2 = math.radians(a[0]), math.radians(b[0])
    d_phi, d_lambda = phi2 - phi1, math.radians(b[1] - a[1])
    h = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 6371 * 2 * math.atan2(math.sqrt(h), math.sqrt(1 - h)) * 1.3


@pytest.fixture
def plan(login):
    response = login(COORDINATOR).post("/api/routing/plans")
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def source(login):
    return login(COORDINATOR).get("/api/distribution").json()


# --- TC04: valid plan on 1 warehouse, 18 stores, 4 vehicles ------------------------------


def test_tc04_every_store_is_on_exactly_one_route(plan, source):
    visited = [stop["code"] for route in plan["routes"] for stop in route["stops"]]

    assert sorted(visited) == sorted(s["store_code"] for s in source["stores"])
    assert len(visited) == len(set(visited)) == 18


def test_tc04_no_route_exceeds_its_vehicle_capacity(plan, source):
    capacity = {v["vehicle_code"]: v["capacity_kg"] for v in source["vehicles"]}
    demand = {s["store_code"]: s["demand_kg"] for s in source["stores"]}

    for route in plan["routes"]:
        load = sum(demand[stop["code"]] for stop in route["stops"])
        assert route["load_kg"] == pytest.approx(load)
        assert load <= capacity[route["vehicle_code"]] == route["capacity_kg"]


def test_tc04_one_route_per_vehicle_at_most(plan, source):
    vehicles = [route["vehicle_code"] for route in plan["routes"]]

    assert len(vehicles) == len(set(vehicles)) <= 4
    assert set(vehicles) | set(plan["unused_vehicles"]) == {v["vehicle_code"] for v in source["vehicles"]}


def test_tc04_routes_start_and_end_at_the_warehouse(plan, source):
    warehouse = (source["warehouse"]["latitude"], source["warehouse"]["longitude"])
    assert plan["warehouse"]["code"] == "KHO01"
    for route in plan["routes"]:
        points = [warehouse] + [(s["latitude"], s["longitude"]) for s in route["stops"]] + [warehouse]
        expected = sum(manual_road_km(a, b) for a, b in zip(points, points[1:]))
        # The distance only matches if the warehouse legs at both ends are included.
        assert route["distance_km"] == pytest.approx(expected, abs=1e-9)
        assert all(stop["code"] != "KHO01" for stop in route["stops"])
        assert [s["sequence"] for s in route["stops"]] == list(range(1, len(route["stops"]) + 1))


def test_tc04_plan_is_stored_as_original_proposal(plan):
    with SessionLocal() as db:
        stored = db.get(RoutePlan, plan["plan_id"])
        assert [r.route_id for r in stored.routes] == [r["route_id"] for r in plan["routes"]]
        assert {r.version.value for r in stored.routes} == {"Đề xuất gốc"}


def test_latest_plan_returns_the_newest_run(login, plan):
    session = login(MANAGER)

    assert session.get("/api/routing/plans/latest").json()["plan"]["plan_id"] == plan["plan_id"]
    second = login(COORDINATOR).post("/api/routing/plans").json()
    assert session.get("/api/routing/plans/latest").json()["plan"]["plan_id"] == second["plan_id"] != plan["plan_id"]


def test_created_at_keeps_utc_after_reading_back(login, plan):
    from datetime import datetime

    stored = login(MANAGER).get("/api/routing/plans/latest").json()["plan"]["created_at"]

    assert datetime.fromisoformat(stored).utcoffset() is not None
    assert datetime.fromisoformat(stored) == datetime.fromisoformat(plan["created_at"])


def test_latest_plan_is_empty_before_any_run(login):
    assert login(COORDINATOR).get("/api/routing/plans/latest").json() == {"plan": None}


# --- TC05: no valid plan -----------------------------------------------------------------


def test_tc05_total_demand_above_total_capacity(login):
    session = login(COORDINATOR)
    for code in ("XE01", "XE02", "XE03", "XE04"):
        session.patch(f"/api/distribution/vehicles/{code}", json={"capacity_kg": 500})

    response = session.post("/api/routing/plans")

    assert response.status_code == 422
    assert "Tổng nhu cầu 2.850 kg vượt tổng tải trọng 2.000 kg của 4 xe." in response.json()["detail"]
    assert session.get("/api/routing/plans/latest").json() == {"plan": None}


def test_tc05_store_demand_above_every_vehicle(login):
    session = login(COORDINATOR)
    session.put("/api/distribution/stores/CH01/demand", json={"demand_kg": 1200})

    response = session.post("/api/routing/plans")

    assert response.status_code == 422
    assert "Nhu cầu của CH01 vượt tải trọng lớn nhất của một xe (1.000 kg)." in response.json()["detail"]


def test_tc05_tight_capacity_still_finds_a_valid_plan(login):
    session = login(COORDINATOR)
    for code in ("XE01", "XE02", "XE03", "XE04"):
        session.patch(f"/api/distribution/vehicles/{code}", json={"capacity_kg": 720})
    # Only 30 kg of slack in total. A valid assignment exists (705 + 720 + 705 + 720 kg).
    response = session.post("/api/routing/plans")

    assert response.status_code == 201, response.text
    loads = [route["load_kg"] for route in response.json()["routes"]]
    assert sum(loads) == pytest.approx(2850) and max(loads) <= 720


def test_tc05_solver_proves_impossible_packing(login):
    session = login(COORDINATOR)
    for code in ("XE01", "XE02", "XE03", "XE04"):
        session.patch(f"/api/distribution/vehicles/{code}", json={"capacity_kg": 713})
    # Totals fit (4 x 713 = 2,852 kg >= 2,850 kg) and every store fits a vehicle. But every demand
    # is a multiple of 5 kg, so a vehicle can carry at most 710 kg and 4 vehicles at most 2,840 kg.
    response = session.post("/api/routing/plans")

    assert response.status_code == 422
    assert "đã kiểm tra toàn bộ các cách phân bổ" in response.json()["detail"]


def test_tc05_store_without_demand_is_reported(login):
    login(ADMIN).post("/api/distribution/stores", json={"store_code": "CH19", "latitude": 10.01, "longitude": 105.77})

    response = login(COORDINATOR).post("/api/routing/plans")

    assert response.status_code == 422
    assert "Cửa hàng chưa có nhu cầu: CH19." in response.json()["detail"]


def test_tc05_missing_warehouse_and_vehicles_are_reported(login):
    with engine.begin() as connection:
        connection.execute(delete(Warehouse))
        connection.execute(delete(Vehicle))

    detail = login(COORDINATOR).post("/api/routing/plans").json()["detail"]

    assert "Chưa có kho trung tâm." in detail and "Chưa có phương tiện nào." in detail


def test_solver_unit_proves_infeasible_packing():
    matrix = distance_matrix([(10.0, 105.0), (10.01, 105.0), (10.02, 105.0), (10.03, 105.0)])

    assert cvrp.solve(matrix, [0, 60, 60, 60], [100, 100], 1).outcome is cvrp.Outcome.PROVEN_INFEASIBLE


def test_solver_unit_solves_tight_instance():
    matrix = distance_matrix([(10.0, 105.0), (10.01, 105.0), (10.02, 105.0), (10.03, 105.0)])
    result = cvrp.solve(matrix, [0, 60, 40, 100], [100, 100], 1)

    assert result.outcome is cvrp.Outcome.SOLVED
    assert cvrp.violations(result.routes, [0, 60, 40, 100], [100, 100]) == []


def test_violation_checker_detects_broken_plans():
    assert cvrp.violations([[1, 2], [3]], [0, 50, 60, 10], [100, 100]) == ["Tuyến của xe thứ 1 vượt tải trọng."]
    assert cvrp.violations([[1], [1, 2]], [0, 10, 10], [100, 100]) == ["Không phải mỗi cửa hàng đều thuộc đúng một tuyến."]
    assert cvrp.violations([[1, 2]], [0, 10, 10], [100]) == []


# --- TC06 / TC07: route details and manual check of BRULE02 ------------------------------


def test_tc06_each_route_shows_order_load_distance_and_time(plan):
    for route in plan["routes"]:
        assert route["stops"] and route["load_kg"] > 0
        assert route["distance_km"] > 0 and route["duration_min"] > 0


@pytest.mark.parametrize("index", [0, 1])
def test_tc07_time_matches_manual_calculation(plan, index):
    route = plan["routes"][index]
    expected_minutes = route["distance_km"] / 25 * 60 + len(route["stops"]) * 15

    assert route["travel_min"] == pytest.approx(route["distance_km"] / 25 * 60)
    assert route["duration_min"] == pytest.approx(expected_minutes)


def test_tc07_haversine_matches_known_distance():
    # One degree of latitude is about 111.19 km on a sphere of radius 6371 km.
    assert haversine_km((10.0, 105.0), (11.0, 105.0)) == pytest.approx(111.195, abs=0.001)


def test_plan_totals_are_consistent(plan):
    assert plan["total_distance_km"] == pytest.approx(sum(r["distance_km"] for r in plan["routes"]))
    assert plan["longest_duration_min"] == pytest.approx(max(r["duration_min"] for r in plan["routes"]))
    assert plan["total_load_kg"] == pytest.approx(2850)
    assert plan["method"] == {
        "road_factor": 1.3, "average_speed_kmh": 25.0, "service_minutes_per_store": 15.0,
        "balance_metres_per_minute": 100, "time_limit_seconds": settings.solver_time_limit_seconds,
    }


# --- TC34 / TC35: runtime ---------------------------------------------------------------


def test_tc34_tc35_optimisation_finishes_within_30_seconds(login):
    session = login(COORDINATOR)
    started = time.perf_counter()

    assert session.post("/api/routing/plans").status_code == 201
    assert time.perf_counter() - started <= 30


# --- Permissions: F2 ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "username, run, view",
    [(COORDINATOR, 201, 200), (MONITOR, 403, 200), (MANAGER, 403, 200), (DRIVER, 403, 403), (ADMIN, 403, 403)],
)
def test_permissions_per_role(login, username, run, view):
    session = login(username)

    assert session.post("/api/routing/plans").status_code == run
    assert session.get("/api/routing/plans/latest").status_code == view


def test_anonymous_is_rejected(client):
    assert client.post("/api/routing/plans").status_code == 401
    assert client.get("/api/routing/plans/latest").status_code == 401


@pytest.mark.parametrize("username", [MONITOR, MANAGER, DRIVER, ADMIN])
def test_blocked_run_creates_nothing(login, username):
    login(username).post("/api/routing/plans")

    with SessionLocal() as db:
        assert db.query(RoutePlan).count() == 0


# --- Database integrity ------------------------------------------------------------------


def test_database_rejects_a_store_twice_on_one_route(plan):
    from sqlalchemy.exc import IntegrityError

    route = plan["routes"][0]
    with engine.connect() as connection, pytest.raises(IntegrityError):
        connection.exec_driver_sql(
            "INSERT INTO route_stops (route_id, sequence, store_code, latitude, longitude, demand_kg) VALUES (?, 99, ?, 10, 105, 1)",
            (route["route_id"], route["stops"][0]["code"]),
        )


def test_database_rejects_unknown_store_and_vehicle(plan):
    from sqlalchemy.exc import IntegrityError

    route_id = plan["routes"][0]["route_id"]
    with engine.connect() as connection:
        with pytest.raises(IntegrityError):
            connection.exec_driver_sql(
                "INSERT INTO route_stops (route_id, sequence, store_code, latitude, longitude, demand_kg) VALUES (?, 99, 'CH99', 10, 105, 1)",
                (route_id,),
            )
        with pytest.raises(IntegrityError):
            connection.exec_driver_sql(f"UPDATE routes SET vehicle_code = 'XE99' WHERE route_id = '{route_id}'")


def test_stored_plan_is_unchanged_by_later_data_edits(login, plan):
    coordinator = login(COORDINATOR)
    coordinator.put("/api/distribution/stores/CH01/demand", json={"demand_kg": 10})
    coordinator.patch("/api/distribution/stores/CH02", json={"latitude": 10.5, "longitude": 105.5})
    coordinator.patch("/api/distribution/vehicles/XE01", json={"capacity_kg": 300})
    coordinator.post("/api/distribution/vehicles", json={"vehicle_code": "XE09", "capacity_kg": 900})
    coordinator.put("/api/distribution/warehouse", json={"warehouse_code": "KHO01", "latitude": 10.1, "longitude": 105.6})

    assert login(MANAGER).get("/api/routing/plans/latest").json()["plan"] == plan
