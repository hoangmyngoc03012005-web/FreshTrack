"""US06 / FR06 (baseline, BRULE03) and US07 / FR07 (KPI, BRULE04): TC13, TC14, TC15."""
import csv
import io
import math

import pytest
from sqlalchemy import create_engine, inspect

from app import migrations
from app.db import SessionLocal
from app.evaluation.baseline import BaselineInfeasible, assign_by_sweep, azimuth_deg, build_baseline
from app.evaluation.models import Comparison
from app.routing.metrics import distance_matrix, route_distance_km, route_minutes
from app.routing.models import RoutePlan

COORDINATOR, MONITOR, DRIVER, MANAGER, ADMIN = "dieuphoi01", "giamsat01", "taixe01", "quanly01", "quantri01"


def manual_road_km(a, b):
    phi1, phi2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin((phi2 - phi1) / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 6371 * 2 * math.atan2(math.sqrt(h), math.sqrt(1 - h)) * 1.3


@pytest.fixture
def plan(login):
    response = login(COORDINATOR).post("/api/routing/plans")
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def comparison(login, plan):
    response = login(COORDINATOR).post("/api/evaluation/comparisons", json={"plan_id": plan["plan_id"]})
    assert response.status_code == 201, response.text
    return response.json()


# --- BRULE03 building blocks -------------------------------------------------------------


@pytest.mark.parametrize(
    "target, expected",
    [((10.1, 105.0), 0), ((10.0, 105.1), 90), ((9.9, 105.0), 180), ((10.0, 104.9), 270)],
)
def test_azimuth_is_compass_bearing_clockwise_from_north(target, expected):
    assert azimuth_deg((10.0, 105.0), target) == pytest.approx(expected, abs=0.05)


def test_sweep_fills_vehicles_in_azimuth_order_without_going_back():
    warehouse = (10.0, 105.0)
    # Azimuths: n1 = 0 deg, n2 = 90 deg, n3 = 180 deg, n4 = 270 deg.
    points = [warehouse, (10.1, 105.0), (10.0, 105.1), (9.9, 105.0), (10.0, 104.9)]
    codes = ["K", "A", "B", "C", "D"]
    groups = assign_by_sweep(points, codes, [0, 60, 50, 30, 20], [100, 100])

    # A (60) goes on vehicle 1; B (50) would make 110 kg, so vehicle 2 starts with B;
    # C (30) and D (20) follow on vehicle 2, which ends at exactly 100 kg.
    assert groups == [[1], [2, 3, 4]]


def test_sweep_reports_unassigned_stores():
    points = [(10.0, 105.0), (10.1, 105.0), (10.0, 105.1), (9.9, 105.0)]
    with pytest.raises(BaselineInfeasible) as error:
        assign_by_sweep(points, ["K", "A", "B", "C"], [0, 60, 60, 60], [100, 100])
    assert error.value.unassigned == [3]


def test_sweep_moves_on_and_never_returns_to_a_closed_vehicle():
    points = [(10.0, 105.0), (10.1, 105.0), (10.0, 105.1), (9.9, 105.0)]
    groups = assign_by_sweep(points, ["K", "A", "B", "C"], [0, 80, 50, 20], [100, 100])

    # C (20 kg) would fit back on vehicle 1, but the sweep has already moved on (manual dispatch rule).
    assert groups == [[1], [2, 3]]


def test_baseline_orders_each_vehicle_by_nearest_unserved_store():
    points = [(10.0, 105.0), (10.0, 105.3), (10.0, 105.1), (10.0, 105.2)]
    codes = ["K", "FAR", "NEAR", "MID"]
    matrix = distance_matrix(points)

    sequences = build_baseline(points, codes, [0, 10, 10, 10], [100], matrix)

    assert [codes[n] for n in sequences[0].nodes] == ["NEAR", "MID", "FAR"]


# --- TC13: baseline follows BRULE03, respects capacity, is repeatable ---------------------


def test_tc13_baseline_respects_capacity_and_serves_every_store_once(comparison, plan):
    capacity = {r["vehicle_code"]: r["capacity_kg"] for r in comparison["baseline_routes"]}
    visited = [s["code"] for r in comparison["baseline_routes"] for s in r["stops"]]

    assert sorted(visited) == sorted(s["code"] for r in plan["routes"] for s in r["stops"])
    assert len(visited) == len(set(visited)) == 18
    for route in comparison["baseline_routes"]:
        assert route["load_kg"] == pytest.approx(sum(s["demand_kg"] for s in route["stops"]))
        assert route["load_kg"] <= capacity[route["vehicle_code"]]


def test_tc13_baseline_vehicles_follow_azimuth_order(comparison, plan):
    warehouse = (plan["warehouse"]["latitude"], plan["warehouse"]["longitude"])
    ranges = []
    for route in comparison["baseline_routes"]:
        angles = [azimuth_deg(warehouse, (s["latitude"], s["longitude"])) for s in route["stops"]]
        ranges.append((min(angles), max(angles)))
    # Consecutive vehicles cover consecutive, non-overlapping azimuth sectors.
    assert all(previous[1] <= current[0] for previous, current in zip(ranges, ranges[1:]))
    assert [r["vehicle_code"] for r in comparison["baseline_routes"]] == sorted(r["vehicle_code"] for r in comparison["baseline_routes"])


def test_tc13_each_baseline_route_goes_to_nearest_unserved_store(comparison, plan):
    warehouse = (plan["warehouse"]["latitude"], plan["warehouse"]["longitude"])
    for route in comparison["baseline_routes"]:
        current, left = warehouse, {s["code"]: (s["latitude"], s["longitude"]) for s in route["stops"]}
        for stop in route["stops"]:
            nearest = min(left, key=lambda code: (manual_road_km(current, left[code]), code))
            assert stop["code"] == nearest
            current = left.pop(nearest)


def test_tc13_baseline_is_identical_across_runs(login, plan, comparison):
    with SessionLocal() as db:
        stored = db.get(RoutePlan, plan["plan_id"])
        db.delete(db.get(Comparison, comparison["comparison_id"]))
        db.commit()
    again = login(COORDINATOR).post("/api/evaluation/comparisons", json={"plan_id": plan["plan_id"]}).json()

    strip = lambda c: [(r["vehicle_code"], [s["code"] for s in r["stops"]], r["distance_km"]) for r in c["baseline_routes"]]
    assert strip(again) == strip(comparison)
    assert again["distance"] == comparison["distance"] and again["time"] == comparison["time"]
    assert stored is not None


def test_tc13_repeat_request_returns_the_stored_comparison(login, plan, comparison):
    response = login(COORDINATOR).post("/api/evaluation/comparisons", json={"plan_id": plan["plan_id"]})

    assert response.status_code == 200
    assert response.json() == comparison


def test_tc13_baseline_uses_the_plans_data_not_later_edits(login, plan):
    coordinator = login(COORDINATOR)
    coordinator.put("/api/distribution/stores/CH01/demand", json={"demand_kg": 900})
    coordinator.patch("/api/distribution/stores/CH02", json={"latitude": 10.5, "longitude": 105.5})
    coordinator.patch("/api/distribution/vehicles/XE01", json={"capacity_kg": 300})

    result = coordinator.post("/api/evaluation/comparisons", json={"plan_id": plan["plan_id"]}).json()

    stops = {s["code"]: s for r in result["baseline_routes"] for s in r["stops"]}
    planned = {s["code"]: s for r in plan["routes"] for s in r["stops"]}
    assert stops["CH01"]["demand_kg"] == planned["CH01"]["demand_kg"] == 120
    assert stops["CH02"]["latitude"] == planned["CH02"]["latitude"]
    assert {r["vehicle_code"]: r["capacity_kg"] for r in result["baseline_routes"]}.get("XE01", 1000) == 1000


def test_tc13_infeasible_baseline_is_reported_without_kpi():
    points = [(10.0, 105.0), (10.1, 105.0), (10.0, 105.1), (9.9, 105.0)]
    with pytest.raises(BaselineInfeasible):
        build_baseline(points, ["K", "A", "B", "C"], [0, 60, 60, 60], [100, 100], distance_matrix(points))


def test_tc13_api_reports_infeasible_baseline(login):
    # 4 x 720 kg: CVRP finds a plan (705/720/705/720 kg), but the sweep cannot fill vehicles that tightly.
    coordinator = login(COORDINATOR)
    for code in ("XE01", "XE02", "XE03", "XE04"):
        coordinator.patch(f"/api/distribution/vehicles/{code}", json={"capacity_kg": 720})
    plan = coordinator.post("/api/routing/plans").json()

    response = coordinator.post("/api/evaluation/comparisons", json={"plan_id": plan["plan_id"]})

    assert response.status_code == 422
    assert "Không lập được baseline" in response.json()["detail"]
    assert login(MANAGER).get("/api/evaluation/latest").json()["comparison"] is None


# --- TC14 / TC15: KPI formulas match a manual calculation --------------------------------


def test_tc14_total_distance_reduction_matches_manual(comparison, plan):
    baseline_km = 0.0
    warehouse = (plan["warehouse"]["latitude"], plan["warehouse"]["longitude"])
    for route in comparison["baseline_routes"]:
        points = [warehouse] + [(s["latitude"], s["longitude"]) for s in route["stops"]] + [warehouse]
        baseline_km += sum(manual_road_km(a, b) for a, b in zip(points, points[1:]))
    optimised_km = sum(r["distance_km"] for r in plan["routes"])

    assert comparison["distance"]["baseline"] == pytest.approx(baseline_km, abs=1e-9)
    assert comparison["distance"]["optimised"] == pytest.approx(optimised_km)
    assert comparison["distance"]["reduction_pct"] == pytest.approx((baseline_km - optimised_km) / baseline_km * 100)
    assert comparison["distance"]["target_pct"] == 10


def test_tc15_longest_route_time_reduction_matches_manual(comparison, plan):
    baseline = max(r["distance_km"] / 25 * 60 + len(r["stops"]) * 15 for r in comparison["baseline_routes"])
    optimised = max(r["distance_km"] / 25 * 60 + len(r["stops"]) * 15 for r in plan["routes"])

    assert comparison["time"]["baseline"] == pytest.approx(baseline)
    assert comparison["time"]["optimised"] == pytest.approx(optimised)
    assert comparison["time"]["reduction_pct"] == pytest.approx((baseline - optimised) / baseline * 100)
    assert comparison["time"]["target_pct"] == 15


@pytest.mark.parametrize(
    "distance, time, met",
    [(10.0, 15.0, True), (12.0, 20.0, True), (9.99, 20.0, False), (12.0, 14.99, False), (4.5, 0.4, False)],
)
def test_kpi_decision_table(distance, time, met):
    """Data Dictionary 5.1.7 c: Đạt only when distance >= 10% and time >= 15%."""
    from app.evaluation.service import DISTANCE_TARGET_PCT, TIME_TARGET_PCT

    assert (distance >= DISTANCE_TARGET_PCT and time >= TIME_TARGET_PCT) is met


def test_kpi_conclusion_matches_the_two_targets(comparison):
    expected = comparison["distance"]["reduction_pct"] >= 10 and comparison["time"]["reduction_pct"] >= 15

    assert comparison["kpi_met"] is expected
    assert comparison["distance"]["met"] is (comparison["distance"]["reduction_pct"] >= 10)
    assert comparison["time"]["met"] is (comparison["time"]["reduction_pct"] >= 15)


def test_same_matrix_reproduces_the_stored_optimised_distances(plan):
    warehouse = (plan["warehouse"]["latitude"], plan["warehouse"]["longitude"])
    for route in plan["routes"]:
        points = [warehouse] + [(s["latitude"], s["longitude"]) for s in route["stops"]]
        matrix = distance_matrix(points)
        nodes = list(range(1, len(points)))
        assert route_distance_km(matrix, nodes) == pytest.approx(route["distance_km"])
        assert route_minutes(route["distance_km"], len(nodes)) == pytest.approx(route["duration_min"])


def test_tc15_comparison_table_exports_as_csv(login, comparison):
    response = login(MANAGER).get(f"/api/evaluation/comparisons/{comparison['comparison_id']}/export")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.content.startswith("﻿".encode("utf-8"))
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    distance_row = next(r for r in rows if r and r[0] == "Tổng quãng đường (km)")
    assert float(distance_row[1]) == pytest.approx(comparison["distance"]["baseline"], abs=0.005)
    assert float(distance_row[3]) == pytest.approx(comparison["distance"]["reduction_pct"], abs=0.005)
    assert next(r for r in rows if r and r[0] == "Kết luận đạt KPI")[5] == ("Đạt" if comparison["kpi_met"] else "Không đạt")


def test_latest_evaluation_shows_plan_and_comparison(login, plan, comparison):
    body = login(MANAGER).get("/api/evaluation/latest").json()

    assert body["plan"] == plan
    assert body["comparison"] == comparison


def test_latest_evaluation_without_plan(login):
    assert login(COORDINATOR).get("/api/evaluation/latest").json() == {"plan": None, "comparison": None}


def test_unknown_plan_returns_404(login):
    assert login(COORDINATOR).post("/api/evaluation/comparisons", json={"plan_id": "PA9999"}).status_code == 404


# --- Permissions: F3 (Điều phối viên "Xử lý", Quản lý vận hành "Xem", others none) ------


@pytest.mark.parametrize(
    "username, run, view",
    [(COORDINATOR, 201, 200), (MANAGER, 403, 200), (MONITOR, 403, 403), (DRIVER, 403, 403), (ADMIN, 403, 403)],
)
def test_permissions_per_role(login, plan, username, run, view):
    session = login(username)

    assert session.post("/api/evaluation/comparisons", json={"plan_id": plan["plan_id"]}).status_code == run
    assert session.get("/api/evaluation/latest").status_code == view


@pytest.mark.parametrize("username, status", [(MANAGER, 200), (MONITOR, 403), (DRIVER, 403), (ADMIN, 403)])
def test_export_permissions(login, comparison, username, status):
    assert login(username).get(f"/api/evaluation/comparisons/{comparison['comparison_id']}/export").status_code == status


def test_anonymous_is_rejected(client):
    assert client.get("/api/evaluation/latest").status_code == 401
    assert client.post("/api/evaluation/comparisons", json={"plan_id": "PA0001"}).status_code == 401


# --- Upgrading a database created by Step 3 -----------------------------------------------


def test_migration_adds_snapshot_columns_and_backfills(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with engine.begin() as c:
        for statement in (
            "CREATE TABLE warehouses (warehouse_code TEXT PRIMARY KEY, latitude FLOAT, longitude FLOAT)",
            "CREATE TABLE stores (store_code TEXT PRIMARY KEY, latitude FLOAT, longitude FLOAT)",
            "CREATE TABLE store_demands (store_code TEXT PRIMARY KEY, demand_kg FLOAT)",
            "CREATE TABLE vehicles (vehicle_code TEXT PRIMARY KEY, capacity_kg FLOAT)",
            "CREATE TABLE route_plans (plan_id TEXT PRIMARY KEY, warehouse_code TEXT)",
            "CREATE TABLE route_stops (route_id TEXT, sequence INT, store_code TEXT)",
            "CREATE TABLE plan_vehicles (plan_id TEXT, vehicle_code TEXT, capacity_kg FLOAT)",
            "INSERT INTO warehouses VALUES ('KHO01', 10.02, 105.74)",
            "INSERT INTO stores VALUES ('CH01', 10.04, 105.77)",
            "INSERT INTO store_demands VALUES ('CH01', 120)",
            "INSERT INTO vehicles VALUES ('XE01', 1000), ('XE02', 800)",
            "INSERT INTO route_plans VALUES ('PA0001', 'KHO01')",
            "INSERT INTO route_stops VALUES ('PA0001-01', 1, 'CH01')",
        ):
            c.exec_driver_sql(statement)

    done = migrations.upgrade(engine)

    assert "route_stops.demand_kg" in done and "route_plans.warehouse_latitude" in done
    with engine.connect() as c:
        assert c.exec_driver_sql("SELECT latitude, longitude, demand_kg FROM route_stops").one() == (10.04, 105.77, 120)
        assert c.exec_driver_sql("SELECT warehouse_latitude, warehouse_longitude FROM route_plans").one() == (10.02, 105.74)
        assert c.exec_driver_sql("SELECT vehicle_code, capacity_kg FROM plan_vehicles ORDER BY 1").all() == [("XE01", 1000), ("XE02", 800)]
    assert migrations.upgrade(engine) == []
    assert "demand_kg" in {col["name"] for col in inspect(engine).get_columns("route_stops")}
