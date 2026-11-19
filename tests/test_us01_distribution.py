"""US01 / FR01: TC01, TC02, TC03, permissions (BRULE07, CB1) and database integrity."""
import csv
import sqlite3

import pytest
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from app.db import engine
from app.distribution.models import Store, StoreDemand, Vehicle, Warehouse
from app.distribution.seed import SAMPLE_DIR

COORDINATOR, MONITOR, DRIVER, MANAGER, ADMIN = "dieuphoi01", "giamsat01", "taixe01", "quanly01", "quantri01"
CSV_MIME = "text/csv"


def upload(session, kind: str, content: str | bytes, name: str = "data.csv"):
    data = content.encode("utf-8") if isinstance(content, str) else content
    return session.post(f"/api/distribution/import/{kind}", files={"file": (name, data, CSV_MIME)})


def sample(name: str) -> bytes:
    return (SAMPLE_DIR / name).read_bytes()


def store_map(session) -> dict:
    return {s["store_code"]: s for s in session.get("/api/distribution").json()["stores"]}


def clear_distribution():
    with engine.begin() as connection:
        for model in (StoreDemand, Store, Warehouse, Vehicle):
            connection.execute(delete(model))


# --- Sample data loaded at first start ---------------------------------------------------


def test_sample_data_has_one_warehouse_18_stores_and_4_vehicles(login):
    body = login(COORDINATOR).get("/api/distribution").json()

    assert body["warehouse"]["warehouse_code"] == "KHO01"
    assert len(body["stores"]) == 18
    assert all(s["demand_kg"] is not None for s in body["stores"])
    assert sum(s["demand_kg"] for s in body["stores"]) == 2850
    assert [(v["vehicle_code"], v["capacity_kg"]) for v in body["vehicles"]] == [
        ("XE01", 1000), ("XE02", 1000), ("XE03", 1000), ("XE04", 1000)
    ]


# --- TC01: valid files are saved and shown exactly as in the source ----------------------


def test_tc01_valid_files_load_and_match_source(login):
    clear_distribution()
    session = login(COORDINATOR)

    results = [
        upload(session, "kho-cua-hang", sample("kho_cua_hang.csv")).json(),
        upload(session, "xe", sample("xe.csv")).json(),
        upload(session, "nhu-cau", sample("nhu_cau.csv")).json(),
    ]

    assert [(r["saved"], r["rejected"]) for r in results] == [(19, []), (4, []), (18, [])]
    body = session.get("/api/distribution").json()
    with open(SAMPLE_DIR / "kho_cua_hang.csv", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    warehouse_row = next(r for r in rows if r["loai"] == "kho")
    assert body["warehouse"] == {
        "warehouse_code": warehouse_row["ma"],
        "latitude": float(warehouse_row["vi_do"]),
        "longitude": float(warehouse_row["kinh_do"]),
    }
    shown = {s["store_code"]: (s["latitude"], s["longitude"]) for s in body["stores"]}
    assert shown == {r["ma"]: (float(r["vi_do"]), float(r["kinh_do"])) for r in rows if r["loai"] == "cua_hang"}
    with open(SAMPLE_DIR / "nhu_cau.csv", encoding="utf-8") as handle:
        demands = {r["ma_cua_hang"]: float(r["nhu_cau_kg"]) for r in csv.DictReader(handle)}
    assert {s["store_code"]: s["demand_kg"] for s in body["stores"]} == demands


def test_tc01_semicolon_and_decimal_comma_are_accepted(login):
    session = login(ADMIN)
    result = upload(session, "kho-cua-hang", "loai;ma;vi_do;kinh_do\ncua_hang;CH01;10,0500;105,7700\n").json()

    assert result["saved"] == 1
    assert store_map(session)["CH01"]["latitude"] == 10.05


def test_tc01_reimport_updates_existing_records(login):
    session = login(COORDINATOR)
    upload(session, "nhu-cau", "ma_cua_hang,nhu_cau_kg\nCH01,999\n")

    assert store_map(session)["CH01"]["demand_kg"] == 999
    assert len(store_map(session)) == 18


# --- TC02: invalid records are rejected with their line and reason -----------------------


def test_tc02_sample_error_file_reports_each_line(login):
    session = login(COORDINATOR)
    before = store_map(session)

    result = upload(session, "nhu-cau", sample("nhu_cau_co_loi.csv")).json()

    assert result["saved"] == 1
    assert [(e["line"], e["reason"]) for e in result["rejected"]] == [
        (3, "Thiếu trường"), (4, "Sai định dạng"), (5, "Nhu cầu âm"), (6, "Sai định dạng")
    ]
    after = store_map(session)
    assert [after[c]["demand_kg"] for c in ("CH02", "CH03", "CH04")] == [before[c]["demand_kg"] for c in ("CH02", "CH03", "CH04")]
    assert "CH99" not in after


@pytest.mark.parametrize(
    "row, reason",
    [
        ("cua_hang,CH50,,105.77", "Thiếu trường"),
        ("cua_hang,CH50,abc,105.77", "Sai định dạng"),
        ("cua_hang,CH50,95,105.77", "Sai định dạng"),
        ("cua_hang,CH50,10.0,190", "Sai định dạng"),
        ("cua_hang,CH 50,10.0,105.77", "Sai định dạng"),
        ("diem,CH50,10.0,105.77", "Sai định dạng"),
        ("kho,KHO02,10.0,105.77", "Sai định dạng"),
        ("cua_hang,KHO01,10.0,105.77", "Sai định dạng"),
        ("kho,CH01,10.0,105.77", "Sai định dạng"),
        ("cua_hang,CH50,nan,105.77", "Sai định dạng"),
    ],
)
def test_tc02_invalid_location_rows_are_rejected(login, row, reason):
    session = login(ADMIN)
    result = upload(session, "kho-cua-hang", f"loai,ma,vi_do,kinh_do\n{row}\n").json()

    assert result["saved"] == 0
    assert result["rejected"][0]["line"] == 2
    assert result["rejected"][0]["reason"] == reason
    assert "CH50" not in store_map(session)


@pytest.mark.parametrize("capacity", ["0", "-5", "nhiều", ""])
def test_tc02_invalid_vehicle_rows_are_rejected(login, capacity):
    session = login(ADMIN)
    result = upload(session, "xe", f"ma_xe,tai_trong_kg\nXE09,{capacity}\n").json()

    assert result["saved"] == 0
    assert result["rejected"][0]["reason"] == ("Thiếu trường" if capacity == "" else "Sai định dạng")


def test_tc02_duplicate_code_in_same_file_is_rejected(login):
    result = upload(login(ADMIN), "xe", "ma_xe,tai_trong_kg\nXE09,800\nXE09,900\n").json()

    assert result["saved"] == 1
    assert result["rejected"] == [{"line": 3, "reason": "Sai định dạng", "detail": "Mã XE09 bị trùng với dòng 2."}]


def test_tc02_valid_rows_are_kept_when_others_fail(login):
    session = login(ADMIN)
    result = upload(session, "xe", "ma_xe,tai_trong_kg\nXE05,800\nXE06,-1\nXE07,900\n").json()

    assert result["saved"] == 2
    codes = [v["vehicle_code"] for v in session.get("/api/distribution").json()["vehicles"]]
    assert "XE05" in codes and "XE07" in codes and "XE06" not in codes


@pytest.mark.parametrize(
    "content, message",
    [
        ("ma_xe\nXE09\n", "File thiếu cột: tai_trong_kg"),
        ("", "File trống."),
        ("ma_xe,tai_trong_kg\n", "File không có dòng dữ liệu."),
        ("ma_xe,tai_trong_kg\nXE09,8".encode("utf-16"), "File phải là CSV mã hóa UTF-8."),
    ],
)
def test_tc02_unreadable_files_are_rejected_whole(login, content, message):
    response = upload(login(ADMIN), "xe", content)

    assert response.status_code == 400
    assert response.json()["detail"].startswith(message)


def test_tc02_oversized_file_is_rejected(login):
    big = "ma_xe,tai_trong_kg\n" + "XE01,1000\n" * 120_000

    assert upload(login(ADMIN), "xe", big).status_code == 400


# --- TC03: view and edit a valid field ---------------------------------------------------


def test_tc03_edit_store_coordinates(login):
    session = login(ADMIN)
    response = session.patch("/api/distribution/stores/CH05", json={"latitude": 10.03, "longitude": 105.78})

    assert response.status_code == 200
    assert (store_map(session)["CH05"]["latitude"], store_map(session)["CH05"]["longitude"]) == (10.03, 105.78)


def test_tc03_edit_demand(login):
    session = login(COORDINATOR)
    response = session.put("/api/distribution/stores/CH05/demand", json={"demand_kg": 155.5})

    assert response.status_code == 200
    assert store_map(session)["CH05"]["demand_kg"] == 155.5


def test_tc03_edit_vehicle_capacity(login):
    session = login(COORDINATOR)
    session.patch("/api/distribution/vehicles/XE02", json={"capacity_kg": 1200})

    vehicles = {v["vehicle_code"]: v["capacity_kg"] for v in session.get("/api/distribution").json()["vehicles"]}
    assert vehicles["XE02"] == 1200


def test_tc03_edit_warehouse_coordinates(login):
    session = login(ADMIN)
    response = session.put("/api/distribution/warehouse", json={"warehouse_code": "KHO01", "latitude": 10.02, "longitude": 105.75})

    assert response.status_code == 200
    assert session.get("/api/distribution").json()["warehouse"]["latitude"] == 10.02


def test_add_store_then_its_demand(login):
    created = login(ADMIN).post("/api/distribution/stores", json={"store_code": "CH19", "latitude": 10.01, "longitude": 105.77})
    coordinator = login(COORDINATOR)

    assert created.status_code == 201
    assert store_map(coordinator)["CH19"]["demand_kg"] is None
    coordinator.put("/api/distribution/stores/CH19/demand", json={"demand_kg": 90})
    assert store_map(coordinator)["CH19"]["demand_kg"] == 90


def test_add_vehicle(login):
    response = login(COORDINATOR).post("/api/distribution/vehicles", json={"vehicle_code": "XE05", "capacity_kg": 800})

    assert response.status_code == 201


@pytest.mark.parametrize(
    "method, path, body, status",
    [
        ("POST", "/api/distribution/stores", {"store_code": "CH01", "latitude": 10, "longitude": 105}, 409),
        ("POST", "/api/distribution/stores", {"store_code": "KHO01", "latitude": 10, "longitude": 105}, 409),
        ("POST", "/api/distribution/vehicles", {"vehicle_code": "XE01", "capacity_kg": 500}, 409),
        ("PUT", "/api/distribution/warehouse", {"warehouse_code": "KHO02", "latitude": 10, "longitude": 105}, 409),
        ("PUT", "/api/distribution/warehouse", {"warehouse_code": "CH01", "latitude": 10, "longitude": 105}, 409),
        ("POST", "/api/distribution/stores", {"store_code": "CH 19", "latitude": 10, "longitude": 105}, 422),
        ("POST", "/api/distribution/stores", {"store_code": "CH19", "latitude": 91, "longitude": 105}, 422),
        ("PATCH", "/api/distribution/stores/CH01", {"latitude": 10, "longitude": 181}, 422),
        ("PATCH", "/api/distribution/vehicles/XE01", {"capacity_kg": 0}, 422),
        ("PUT", "/api/distribution/stores/CH01/demand", {"demand_kg": -1}, 422),
        ("PATCH", "/api/distribution/stores/CH99", {"latitude": 10, "longitude": 105}, 404),
        ("PATCH", "/api/distribution/vehicles/XE99", {"capacity_kg": 100}, 404),
        ("PUT", "/api/distribution/stores/CH99/demand", {"demand_kg": 10}, 404),
    ],
)
def test_invalid_form_data_is_rejected(login, method, path, body, status):
    assert login(COORDINATOR).request(method, path, json=body).status_code == status


# --- Permissions: matrix F1 and CB1 -----------------------------------------------------

READ = ("GET", "/api/distribution", None)
WAREHOUSE = ("PUT", "/api/distribution/warehouse", {"warehouse_code": "KHO01", "latitude": 10.02, "longitude": 105.75})
NEW_STORE = ("POST", "/api/distribution/stores", {"store_code": "CH19", "latitude": 10.01, "longitude": 105.77})
EDIT_STORE = ("PATCH", "/api/distribution/stores/CH01", {"latitude": 10.05, "longitude": 105.77})
DEMAND = ("PUT", "/api/distribution/stores/CH01/demand", {"demand_kg": 99})
NEW_VEHICLE = ("POST", "/api/distribution/vehicles", {"vehicle_code": "XE05", "capacity_kg": 800})
EDIT_VEHICLE = ("PATCH", "/api/distribution/vehicles/XE01", {"capacity_kg": 900})
ACTIONS = {"read": READ, "warehouse": WAREHOUSE, "new_store": NEW_STORE, "edit_store": EDIT_STORE,
           "demand": DEMAND, "new_vehicle": NEW_VEHICLE, "edit_vehicle": EDIT_VEHICLE}
EXPECTED = {
    COORDINATOR: {"read": 200, "warehouse": 200, "new_store": 201, "edit_store": 200, "demand": 200, "new_vehicle": 201, "edit_vehicle": 200},
    MONITOR: {"read": 200, **{a: 403 for a in ACTIONS if a != "read"}},
    DRIVER: {a: 403 for a in ACTIONS},
    MANAGER: {"read": 200, **{a: 403 for a in ACTIONS if a != "read"}},
    ADMIN: {"read": 200, "warehouse": 200, "new_store": 201, "edit_store": 200, "demand": 403, "new_vehicle": 201, "edit_vehicle": 200},
}
IMPORTS = {
    "kho-cua-hang": "loai,ma,vi_do,kinh_do\ncua_hang,CH01,10.05,105.77\n",
    "xe": "ma_xe,tai_trong_kg\nXE01,1000\n",
    "nhu-cau": "ma_cua_hang,nhu_cau_kg\nCH01,120\n",
}
EXPECTED_IMPORT = {
    COORDINATOR: {"kho-cua-hang": 200, "xe": 200, "nhu-cau": 200},
    MONITOR: {k: 403 for k in IMPORTS},
    DRIVER: {k: 403 for k in IMPORTS},
    MANAGER: {k: 403 for k in IMPORTS},
    ADMIN: {"kho-cua-hang": 200, "xe": 200, "nhu-cau": 403},
}


@pytest.mark.parametrize("username, action", [(u, a) for u in EXPECTED for a in ACTIONS])
def test_permissions_per_role(login, username, action):
    method, path, body = ACTIONS[action]

    assert login(username).request(method, path, json=body).status_code == EXPECTED[username][action]


@pytest.mark.parametrize("username, kind", [(u, k) for u in EXPECTED_IMPORT for k in IMPORTS])
def test_import_permissions_per_role(login, username, kind):
    assert upload(login(username), kind, IMPORTS[kind]).status_code == EXPECTED_IMPORT[username][kind]


@pytest.mark.parametrize("method, path, body", [READ, DEMAND, NEW_STORE])
def test_anonymous_is_rejected(client, method, path, body):
    assert client.request(method, path, json=body).status_code == 401


@pytest.mark.parametrize("username", [MONITOR, DRIVER, MANAGER, ADMIN])
def test_blocked_demand_change_leaves_data_untouched(login, username):
    login(username).put("/api/distribution/stores/CH01/demand", json={"demand_kg": 999})
    upload(login(username), "nhu-cau", "ma_cua_hang,nhu_cau_kg\nCH01,999\n")

    assert store_map(login(COORDINATOR))["CH01"]["demand_kg"] == 120


# --- Database constraints, independent of the API ----------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO warehouses VALUES ('KHO02', 10.0, 105.0)",
        "INSERT INTO stores VALUES ('CH01', 10.0, 105.0)",
        "INSERT INTO stores VALUES ('CH50', 95.0, 105.0)",
        "INSERT INTO stores VALUES ('CH50', 10.0, 200.0)",
        "INSERT INTO store_demands VALUES ('CH99', 100)",
        "UPDATE store_demands SET demand_kg = -1 WHERE store_code = 'CH01'",
        "INSERT INTO vehicles VALUES ('XE09', 0)",
        "INSERT INTO vehicles VALUES ('XE01', 500)",
        "DELETE FROM stores WHERE store_code = 'CH01'",
    ],
)
def test_database_rejects_invalid_rows(statement):
    with engine.connect() as connection, pytest.raises(IntegrityError) as caught:
        connection.exec_driver_sql(statement)
    assert isinstance(caught.value.orig, sqlite3.IntegrityError)
