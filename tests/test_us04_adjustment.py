"""US04 / FR04: adjust a proposed route (TC08-TC10), Step 11.4, approved decisions Q1-Q7.

Q1 overload exists only in the preview and is never saved; confirmation re-checks BRULE01.
Q2 one original + at most one adjusted version per vehicle; a new adjustment replaces the adjusted one.
Q3 no adjuster / time / history. Q4 KPI stays on the original. Q5 a vehicle may be left unused, no
empty route is stored. Q6 no undo (resubmitting the original layout restores it). Q7 no driver notice.
"""
import math

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.routing import adjustment
from app.routing.models import PlanConfirmation, Route, RoutePlan, RouteStop, RouteVersion, Trip
from app.routing.trips import today_in_vietnam

COORDINATOR, MONITOR, DRIVER, MANAGER, ADMIN = "dieuphoi01", "giamsat01", "taixe01", "quanly01", "quantri01"
TODAY = today_in_vietnam()
ORIGINAL, ADJUSTED = "Đề xuất gốc", "Đã điều chỉnh"


# --- helpers ------------------------------------------------------------------------------


def manual_km(points):
    """BRULE02 computed independently: Haversine (R = 6371 km) x 1.3 for each leg."""
    total = 0.0
    for (lat1, lon1), (lat2, lon2) in zip(points, points[1:]):
        p1, p2, dp, dl = map(math.radians, (lat1, lat2, lat2 - lat1, lon2 - lon1))
        h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        total += 6371 * 2 * math.asin(math.sqrt(h)) * 1.3
    return total


def layout(plan_routes):
    return [{"vehicle_code": r["vehicle_code"], "stops": [s["code"] for s in r["stops"]]} for r in plan_routes]


def preview(session, plan_id, routes):
    return session.post(f"/api/routing/plans/{plan_id}/adjustment/preview", json={"routes": routes})


def save(session, plan_id, routes):
    return session.put(f"/api/routing/plans/{plan_id}/adjustment", json={"routes": routes})


def confirm(session, plan_id):
    return session.post(f"/api/routing/plans/{plan_id}/confirm", json={"shift_date": TODAY.isoformat()})


def stored_routes(plan_id):
    """Every stored route row with its stops, as plain data."""
    with SessionLocal() as db:
        routes = db.scalars(select(Route).where(Route.plan_id == plan_id).order_by(Route.route_id))
        return [
            {"route_id": r.route_id, "version": r.version.value, "vehicle_code": r.vehicle_code, "load_kg": r.load_kg,
             "distance_km": r.distance_km, "duration_min": r.duration_min,
             "stops": [(s.sequence, s.store_code, s.latitude, s.longitude, s.demand_kg) for s in r.stops]}
            for r in routes
        ]


def overloaded_layout(plan):
    """Move every store of the lightest route onto the heaviest one, which exceeds the 1000 kg capacity."""
    routes = sorted(plan["routes"], key=lambda r: r["load_kg"])
    light, heavy = routes[0], routes[-1]
    assert light["load_kg"] + heavy["load_kg"] > heavy["capacity_kg"], "sample data no longer overloads"
    result = [r for r in layout(plan["routes"]) if r["vehicle_code"] not in (light["vehicle_code"], heavy["vehicle_code"])]
    result.append({"vehicle_code": heavy["vehicle_code"], "stops": [s["code"] for s in heavy["stops"] + light["stops"]]})
    return result, heavy["vehicle_code"]


def swapped_layout(plan):
    """Swap the first two stops of the longest route (a different order with a different distance)."""
    target = max(plan["routes"], key=lambda r: len(r["stops"]))
    result = layout(plan["routes"])
    for r in result:
        if r["vehicle_code"] == target["vehicle_code"]:
            r["stops"][0], r["stops"][1] = r["stops"][1], r["stops"][0]
    return result, target["vehicle_code"]


@pytest.fixture
def coordinator(login):
    return login(COORDINATOR)


@pytest.fixture
def plan(coordinator):
    response = coordinator.post("/api/routing/plans")
    assert response.status_code == 201, response.text
    return response.json()


def _point(plan, code):
    stop = next(s for r in plan["routes"] for s in r["stops"] if s["code"] == code)
    return stop["latitude"], stop["longitude"]


def assert_brule02(plan, route):
    warehouse = (plan["warehouse"]["latitude"], plan["warehouse"]["longitude"])
    points = [warehouse, *[_point(plan, s["code"]) for s in route["stops"]], warehouse]
    assert route["distance_km"] == pytest.approx(manual_km(points), abs=1e-9)
    assert route["duration_min"] == pytest.approx(route["distance_km"] / 25 * 60 + 15 * len(route["stops"]), abs=1e-9)
    assert route["load_kg"] == pytest.approx(sum(s["demand_kg"] for s in route["stops"]))


# --- TC08: a valid adjustment is recomputed and saved next to the original --------------------


def test_tc08_reorder_recomputes_distance_and_time_and_keeps_the_original(coordinator, plan):
    before = stored_routes(plan["plan_id"])
    routes, vehicle = swapped_layout(plan)

    response = save(coordinator, plan["plan_id"], routes)

    assert response.status_code == 200, response.text
    adjusted = response.json()
    assert adjusted["adjusted"] is True
    assert {r["version"] for r in adjusted["routes"]} == {ADJUSTED}
    changed = next(r for r in adjusted["routes"] if r["vehicle_code"] == vehicle)
    old = next(r for r in plan["routes"] if r["vehicle_code"] == vehicle)
    assert [s["code"] for s in changed["stops"]] == next(r["stops"] for r in routes if r["vehicle_code"] == vehicle)
    assert changed["distance_km"] != pytest.approx(old["distance_km"])  # really recomputed
    for route in adjusted["routes"]:
        assert_brule02(plan, route)
    # The original version is stored unchanged (decision Q2: never modified).
    after = stored_routes(plan["plan_id"])
    assert [r for r in after if r["version"] == ORIGINAL] == before


def test_tc08_move_stores_between_vehicles(coordinator, plan):
    """The sample routes are nearly full, so store a moves A -> B and store b moves B -> A within capacity."""
    a_route, a, b_route, b = next(
        (g, s, t, u) for g in plan["routes"] for s in g["stops"] for t in plan["routes"] if t is not g for u in t["stops"]
        if s["demand_kg"] != u["demand_kg"]
        and g["load_kg"] - s["demand_kg"] + u["demand_kg"] <= g["capacity_kg"]
        and t["load_kg"] - u["demand_kg"] + s["demand_kg"] <= t["capacity_kg"]
    )
    new = layout(plan["routes"])
    for r in new:
        if r["vehicle_code"] == a_route["vehicle_code"]:
            r["stops"].remove(a["code"])
            r["stops"].append(b["code"])
        if r["vehicle_code"] == b_route["vehicle_code"]:
            r["stops"].remove(b["code"])
            r["stops"].insert(0, a["code"])

    response = save(coordinator, plan["plan_id"], new)

    assert response.status_code == 200, response.text
    by_vehicle = {r["vehicle_code"]: r for r in response.json()["routes"]}
    assert by_vehicle[b_route["vehicle_code"]]["stops"][0]["code"] == a["code"]
    assert by_vehicle[a_route["vehicle_code"]]["stops"][-1]["code"] == b["code"]
    delta = a["demand_kg"] - b["demand_kg"]
    assert by_vehicle[b_route["vehicle_code"]]["load_kg"] == pytest.approx(b_route["load_kg"] + delta)
    assert by_vehicle[a_route["vehicle_code"]]["load_kg"] == pytest.approx(a_route["load_kg"] - delta)
    served = [s["code"] for r in response.json()["routes"] for s in r["stops"]]
    assert sorted(served) == sorted(s["code"] for r in plan["routes"] for s in r["stops"])  # BRULE01 (2)
    for route in response.json()["routes"]:
        assert_brule02(plan, route)


def test_q5_a_store_can_go_to_the_unused_vehicle_and_a_vehicle_can_be_left_without_stores(coordinator, plan):
    assert plan["unused_vehicles"], "the sample plan leaves one vehicle unused"
    spare = plan["unused_vehicles"][0]
    emptied = min(plan["routes"], key=lambda r: r["load_kg"])
    new = [r for r in layout(plan["routes"]) if r["vehicle_code"] != emptied["vehicle_code"]]
    new.append({"vehicle_code": spare, "stops": [s["code"] for s in emptied["stops"]]})
    new.append({"vehicle_code": emptied["vehicle_code"], "stops": []})  # explicitly left without stores

    response = save(coordinator, plan["plan_id"], new)

    assert response.status_code == 200, response.text
    body = response.json()
    assert spare in {r["vehicle_code"] for r in body["routes"]}
    assert emptied["vehicle_code"] in body["unused_vehicles"]
    adjusted_rows = [r for r in stored_routes(plan["plan_id"]) if r["version"] == ADJUSTED]
    assert adjusted_rows and all(r["stops"] for r in adjusted_rows)  # no empty route is stored


def test_q2_a_new_adjustment_replaces_the_adjusted_version(coordinator, plan):
    before = [r for r in stored_routes(plan["plan_id"]) if r["version"] == ORIGINAL]
    first, _ = swapped_layout(plan)
    assert save(coordinator, plan["plan_id"], first).status_code == 200
    second, vehicle = swapped_layout(plan)
    for r in second:  # a different change: reverse another route
        if r["vehicle_code"] != vehicle and len(r["stops"]) > 2:
            r["stops"] = r["stops"][1:] + r["stops"][:1]
            break

    response = save(coordinator, plan["plan_id"], second)

    assert response.status_code == 200, response.text
    rows = stored_routes(plan["plan_id"])
    adjusted_rows = [r for r in rows if r["version"] == ADJUSTED]
    vehicles = [r["vehicle_code"] for r in adjusted_rows]
    assert len(vehicles) == len(set(vehicles))  # at most one adjusted route per vehicle
    assert [[s[1] for s in r["stops"]] for r in adjusted_rows] == [
        r["stops"] for r in sorted(second, key=lambda r: r["vehicle_code"]) if r["stops"]
    ]
    assert [r for r in rows if r["version"] == ORIGINAL] == before


def test_q6_resubmitting_the_original_layout_restores_it(coordinator, plan):
    changed, _ = swapped_layout(plan)
    assert save(coordinator, plan["plan_id"], changed).status_code == 200

    response = save(coordinator, plan["plan_id"], layout(plan["routes"]))

    assert response.status_code == 200, response.text
    for old, new in zip(plan["routes"], response.json()["routes"]):
        assert [s["code"] for s in new["stops"]] == [s["code"] for s in old["stops"]]
        assert new["distance_km"] == pytest.approx(old["distance_km"], abs=1e-9)
        assert new["duration_min"] == pytest.approx(old["duration_min"], abs=1e-9)


def test_overview_shows_only_the_effective_version_without_double_counting(coordinator, plan):
    routes, _ = swapped_layout(plan)
    saved = save(coordinator, plan["plan_id"], routes).json()

    latest = coordinator.get("/api/routing/plans/latest").json()["plan"]

    assert latest["adjusted"] is True
    assert len(latest["routes"]) == len(plan["routes"])
    assert latest["total_distance_km"] == pytest.approx(sum(r["distance_km"] for r in saved["routes"]))
    assert latest["total_load_kg"] == pytest.approx(plan["total_load_kg"])
    assert latest["longest_duration_min"] == pytest.approx(max(r["duration_min"] for r in saved["routes"]))
    codes = [s["code"] for r in latest["routes"] for s in r["stops"]]
    assert len(codes) == len(set(codes))


# --- TC09: an overload is warned about, never saved and never confirmed ---------------------------


def test_tc09_overload_preview_warns_and_cannot_be_saved(coordinator, plan):
    routes, heavy = overloaded_layout(plan)

    shown = preview(coordinator, plan["plan_id"], routes)
    stored = save(coordinator, plan["plan_id"], routes)

    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["can_save"] is False and len(body["overloads"]) == 1 and heavy in body["overloads"][0]
    assert "vượt tải" in body["overloads"][0]
    route = next(r for r in body["routes"] if r["vehicle_code"] == heavy)
    assert route["load_kg"] > route["capacity_kg"]
    assert_brule02(plan, route)  # the preview still recomputes distance and time
    assert stored.status_code == 422 and "vượt tải" in stored.json()["detail"]
    assert not [r for r in stored_routes(plan["plan_id"]) if r["version"] == ADJUSTED]  # decision Q1


def test_tc09_valid_preview_is_not_saved(coordinator, plan):
    routes, _ = swapped_layout(plan)
    response = preview(coordinator, plan["plan_id"], routes)
    assert response.status_code == 200 and response.json()["can_save"] is True and response.json()["overloads"] == []
    assert not [r for r in stored_routes(plan["plan_id"]) if r["version"] == ADJUSTED]


def _store_adjusted_version(plan_id, routes_by_vehicle):
    """Write an adjusted version directly (bypassing the API checks) to test the confirmation's own check."""
    with SessionLocal() as db:
        stored = db.get(RoutePlan, plan_id)
        snapshot = {s.store_code: s for r in adjustment.original_routes(stored) for s in r.stops}
        for number, (vehicle, codes) in enumerate(sorted(routes_by_vehicle.items()), start=1):
            db.add(Route(route_id=adjustment.adjusted_route_id(plan_id, number), plan_id=plan_id, version=RouteVersion.ADJUSTED,
                         vehicle_code=vehicle, load_kg=sum(snapshot[c].demand_kg for c in codes), distance_km=1.0, duration_min=1.0,
                         stops=[RouteStop(sequence=i, store_code=c, latitude=snapshot[c].latitude, longitude=snapshot[c].longitude,
                                          demand_kg=snapshot[c].demand_kg) for i, c in enumerate(codes, start=1)]))
        db.commit()


def test_tc09_confirmation_refuses_an_overloaded_adjusted_version(coordinator, plan):
    routes, heavy = overloaded_layout(plan)
    _store_adjusted_version(plan["plan_id"], {r["vehicle_code"]: r["stops"] for r in routes})

    readiness = coordinator.get(f"/api/routing/plans/{plan['plan_id']}/readiness").json()
    response = confirm(coordinator, plan["plan_id"])

    assert readiness["ready"] is False and any("vượt tải" in p for p in readiness["problems"])
    assert response.status_code == 422 and f"vượt tải trọng xe {heavy}" in response.json()["detail"]
    with SessionLocal() as db:
        assert not db.scalars(select(Trip)).all() and not db.scalars(select(PlanConfirmation)).all()


def test_tc09_confirmation_refuses_an_adjusted_version_that_leaves_a_store_out(coordinator, plan):
    routes = layout(plan["routes"])
    dropped = routes[0]["stops"].pop()
    _store_adjusted_version(plan["plan_id"], {r["vehicle_code"]: r["stops"] for r in routes if r["stops"]})

    response = confirm(coordinator, plan["plan_id"])

    assert response.status_code == 422 and f"chưa được phân cho xe nào: {dropped}" in response.json()["detail"]
    with SessionLocal() as db:
        assert not db.scalars(select(Trip)).all()


def test_confirming_after_a_valid_adjustment_uses_the_adjusted_routes(coordinator, plan):
    routes, _ = swapped_layout(plan)
    saved = save(coordinator, plan["plan_id"], routes).json()

    response = confirm(coordinator, plan["plan_id"])

    assert response.status_code == 201, response.text
    trips = response.json()["confirmation"]["trips"]
    assert sorted(t["route_id"] for t in trips) == sorted(r["route_id"] for r in saved["routes"])
    assert all("-DC" in t["route_id"] for t in trips)
    assert len({t["vehicle_code"] for t in trips}) == len(trips) == len(saved["routes"])  # no duplicate trip
    listed = {t["vehicle_code"]: t for t in coordinator.get("/api/trips", params={"shift_date": TODAY.isoformat()}).json()}
    for route in saved["routes"]:
        assert [s["code"] for s in listed[route["vehicle_code"]]["stops"]] == [s["code"] for s in route["stops"]]
        assert listed[route["vehicle_code"]]["distance_km"] == pytest.approx(route["distance_km"])


def test_a_plan_never_adjusted_is_confirmed_from_its_original_routes(coordinator, plan):
    response = confirm(coordinator, plan["plan_id"])
    assert response.status_code == 201
    assert sorted(t["route_id"] for t in response.json()["confirmation"]["trips"]) == sorted(r["route_id"] for r in plan["routes"])


# --- TC10: both versions can be compared --------------------------------------------------------


def test_tc10_versions_show_the_original_and_the_adjusted_route(coordinator, plan, login):
    empty = coordinator.get(f"/api/routing/plans/{plan['plan_id']}/versions").json()
    assert empty["adjusted"] is None and empty["effective"] == ORIGINAL
    routes, vehicle = swapped_layout(plan)
    save(coordinator, plan["plan_id"], routes)

    for viewer in (coordinator, login(MANAGER)):  # F2 "Xem" for the operations manager (BRD Table 18)
        response = viewer.get(f"/api/routing/plans/{plan['plan_id']}/versions")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["effective"] == ADJUSTED and body["confirmed"] is False
        assert body["original"]["version"] == ORIGINAL and body["adjusted"]["version"] == ADJUSTED
        assert [r["route_id"] for r in body["original"]["routes"]] == [r["route_id"] for r in plan["routes"]]
        for old, shown in zip(plan["routes"], body["original"]["routes"]):
            assert [s["code"] for s in shown["stops"]] == [s["code"] for s in old["stops"]]
            assert shown["distance_km"] == old["distance_km"]
        assert body["original"]["total_distance_km"] == pytest.approx(plan["total_distance_km"])
        changed = next(r for r in body["adjusted"]["routes"] if r["vehicle_code"] == vehicle)
        assert [s["code"] for s in changed["stops"]] == next(r["stops"] for r in routes if r["vehicle_code"] == vehicle)


def test_tc10_versions_remain_available_after_confirmation(coordinator, plan):
    routes, _ = swapped_layout(plan)
    save(coordinator, plan["plan_id"], routes)
    assert confirm(coordinator, plan["plan_id"]).status_code == 201
    body = coordinator.get(f"/api/routing/plans/{plan['plan_id']}/versions").json()
    assert body["confirmed"] is True and body["original"]["routes"] and body["adjusted"]["routes"]


# --- KPI stays on the original (decision Q4) ----------------------------------------------------


def test_q4_kpi_and_evaluation_use_the_original_version(coordinator, plan):
    routes, _ = swapped_layout(plan)
    saved = save(coordinator, plan["plan_id"], routes).json()
    assert sum(r["distance_km"] for r in saved["routes"]) != pytest.approx(plan["total_distance_km"])

    comparison = coordinator.post("/api/evaluation/comparisons", json={"plan_id": plan["plan_id"]})
    view = coordinator.get("/api/evaluation/latest").json()

    assert comparison.status_code == 201, comparison.text
    assert comparison.json()["distance"]["optimised"] == pytest.approx(plan["total_distance_km"])
    assert comparison.json()["time"]["optimised"] == pytest.approx(plan["longest_duration_min"])
    baseline_codes = [s["code"] for r in comparison.json()["baseline_routes"] for s in r["stops"]]
    assert sorted(baseline_codes) == sorted(s["code"] for r in plan["routes"] for s in r["stops"])  # no store twice
    assert [r["route_id"] for r in view["plan"]["routes"]] == [r["route_id"] for r in plan["routes"]]
    assert view["plan"]["adjusted"] is False
    export = coordinator.get(f"/api/evaluation/comparisons/{comparison.json()['comparison_id']}/export").text
    longest = max(plan["routes"], key=lambda r: len(r["stops"]))
    original_order = " > ".join([plan["warehouse"]["code"], *[s["code"] for s in longest["stops"]], plan["warehouse"]["code"]])
    assert original_order in export


# --- Invalid layouts and conditions -------------------------------------------------------------


def _broken(plan, kind):
    routes = layout(plan["routes"])
    if kind == "duplicate_store":
        routes[1]["stops"].append(routes[0]["stops"][0])
    elif kind == "unknown_store":
        routes[0]["stops"].append("CH99")
    elif kind == "missing_store":
        routes[0]["stops"].pop()
    elif kind == "unknown_vehicle":
        routes[0]["vehicle_code"] = "XE99"
    elif kind == "duplicate_vehicle":
        routes.append({"vehicle_code": routes[0]["vehicle_code"], "stops": []})
    return routes


@pytest.mark.parametrize("kind, message", [
    ("duplicate_store", "xuất hiện nhiều lần"),
    ("unknown_store", "không thuộc phương án"),
    ("missing_store", "chưa được phân cho xe nào"),
    ("unknown_vehicle", "không thuộc đội xe"),
    ("duplicate_vehicle", "khai báo nhiều lần"),
])
def test_invalid_layouts_are_rejected_by_preview_and_save(coordinator, plan, kind, message):
    routes = _broken(plan, kind)
    for response in (preview(coordinator, plan["plan_id"], routes), save(coordinator, plan["plan_id"], routes)):
        assert response.status_code == 422, response.text
        assert message in response.json()["detail"]
    assert not [r for r in stored_routes(plan["plan_id"]) if r["version"] == ADJUSTED]


def test_a_confirmed_plan_cannot_be_adjusted(coordinator, plan):
    assert confirm(coordinator, plan["plan_id"]).status_code == 201
    routes, _ = swapped_layout(plan)
    before = stored_routes(plan["plan_id"])
    for response in (preview(coordinator, plan["plan_id"], routes), save(coordinator, plan["plan_id"], routes)):
        assert response.status_code == 409 and "đã được chốt" in response.json()["detail"]
    assert stored_routes(plan["plan_id"]) == before


def test_confirmation_in_the_meantime_is_refused_by_the_database_lock(coordinator, plan):
    """The plan is read as open, then confirmed elsewhere before saving: the FR05 triggers refuse the write."""
    routes, _ = swapped_layout(plan)
    with SessionLocal() as db:
        stale = db.get(RoutePlan, plan["plan_id"])
        assert stale.confirmation is None  # loaded (and cached) as not confirmed
        assert confirm(coordinator, plan["plan_id"]).status_code == 201
        with pytest.raises(adjustment.AdjustmentConflict, match="vừa được chốt"):
            adjustment.save(db, stale, [(r["vehicle_code"], r["stops"]) for r in routes])
    assert not [r for r in stored_routes(plan["plan_id"]) if r["version"] == ADJUSTED]


def test_unknown_plan_returns_404(coordinator):
    assert preview(coordinator, "PA9999", []).status_code == 404
    assert save(coordinator, "PA9999", []).status_code == 404
    assert coordinator.get("/api/routing/plans/PA9999/versions").status_code == 404


# --- Permissions (BRULE07, BRD Table 18: only the Coordinator has F2 "Sửa") --------------------------


@pytest.mark.parametrize("username, can_adjust, can_view", [
    (COORDINATOR, True, True),
    (MANAGER, False, True),
    (MONITOR, False, True),  # accepted matrix (permissions.py): F2 "Xem" for the cold-chain monitor
    (DRIVER, False, False),
    (ADMIN, False, False),
])
def test_permissions_per_role(login, plan, username, can_adjust, can_view):
    session = login(username)
    routes = layout(plan["routes"])
    expected = 200 if can_adjust else 403
    assert preview(session, plan["plan_id"], routes).status_code == expected
    assert save(session, plan["plan_id"], routes).status_code == expected
    assert session.get(f"/api/routing/plans/{plan['plan_id']}/versions").status_code == (200 if can_view else 403)
    if not can_adjust:
        assert not [r for r in stored_routes(plan["plan_id"]) if r["version"] == ADJUSTED]


def test_anonymous_is_rejected(client, plan):
    assert client.post(f"/api/routing/plans/{plan['plan_id']}/adjustment/preview", json={"routes": []}).status_code == 401
    assert client.put(f"/api/routing/plans/{plan['plan_id']}/adjustment", json={"routes": []}).status_code == 401
    assert client.get(f"/api/routing/plans/{plan['plan_id']}/versions").status_code == 401
