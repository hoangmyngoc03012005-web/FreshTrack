"""US16 / FR18 / BRULE07: TC30, TC31, TC32, TC39, TC40."""
import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.auth.deps import require
from app.auth.models import User
from app.auth.permissions import Function, Level, Role, level_of
from app.auth.security import COOKIE_NAME
from app.auth.seed import DEMO_PASSWORD
from app.db import SessionLocal, engine

ACCOUNTS = {
    "Điều phối viên": "dieuphoi01",
    "Giám sát chuỗi lạnh": "giamsat01",
    "Tài xế": "taixe01",
    "Quản lý vận hành": "quanly01",
    "Quản trị hệ thống": "quantri01",
}
NON_ADMINS = [name for role, name in ACCOUNTS.items() if role != "Quản trị hệ thống"]

# Transcribed independently from Data Dictionary 5.3.4. Column order follows ACCOUNTS.
DOC_MATRIX = {
    "F1": ["Sửa", "Xem", "–", "Xem", "Sửa"],
    "F2": ["Sửa", "Xem", "Xem chuyến của mình", "Xem", "–"],
    "F3": ["Xử lý", "–", "–", "Xem", "–"],
    "F4": ["Xem", "Xem", "Xem xe của mình", "Xem", "–"],
    "F5": ["Xem", "Xử lý", "Nhận thông báo & Xác nhận đã nhận", "Xem, nhận báo cáo quá hạn", "Cấu hình ngưỡng (F5.4)"],
    "F6": ["Xem", "Xem", "–", "Xem", "–"],
    "F7": ["–", "–", "–", "–", "Sửa"],
}
CELLS = [
    (code, role, DOC_MATRIX[code][index])
    for code in DOC_MATRIX
    for index, role in enumerate(ACCOUNTS)
]
NEW_USER = {"username": "nguoimoi", "display_name": "Tên giả", "password": "MatKhau@123", "role": "Tài xế"}


# --- Login and logout -------------------------------------------------------------------


@pytest.mark.parametrize("role, username", ACCOUNTS.items())
def test_each_demo_account_logs_in_with_its_role(login, role, username):
    body = login(username).get("/api/auth/me").json()

    assert body["user"]["username"] == username
    assert body["user"]["role"] == role


def test_login_response_never_contains_password_data(client):
    response = client.post("/api/auth/login", json={"username": "quantri01", "password": DEMO_PASSWORD})

    assert "password" not in response.text
    assert "argon2" not in response.text


def test_session_cookie_is_http_only_and_strict(client):
    response = client.post("/api/auth/login", json={"username": "quantri01", "password": DEMO_PASSWORD})
    cookie = response.headers["set-cookie"].lower()

    assert "httponly" in cookie
    assert "samesite=strict" in cookie


@pytest.mark.parametrize(
    "username, password",
    [("quantri01", "sai-mat-khau"), ("khongtontai", DEMO_PASSWORD), ("QUANTRI01", DEMO_PASSWORD)],
)
def test_wrong_credentials_are_rejected_with_one_message(client, username, password):
    response = client.post("/api/auth/login", json={"username": username, "password": password})

    assert response.status_code == 401
    assert response.json()["detail"] == "Tên đăng nhập hoặc mật khẩu không đúng."
    assert COOKIE_NAME not in response.cookies


def test_empty_credentials_are_rejected(client):
    assert client.post("/api/auth/login", json={"username": "", "password": ""}).status_code == 422


def test_logout_ends_the_session(login):
    session = login("quantri01")

    assert session.post("/api/auth/logout").status_code == 204
    assert session.get("/api/auth/me").status_code == 401


def test_token_cannot_be_reused_after_logout(login):
    session = login("quantri01")
    token = session.cookies[COOKIE_NAME]
    session.post("/api/auth/logout")

    replay = TestClient(session.app, cookies={COOKIE_NAME: token})
    assert replay.get("/api/auth/me").status_code == 401


# --- TC30: not logged in ----------------------------------------------------------------


@pytest.mark.parametrize(
    "method, path",
    [("GET", "/api/auth/me"), ("GET", "/api/users"), ("GET", "/api/users/roles"),
     ("POST", "/api/users"), ("PATCH", "/api/users/ND001")],
)
def test_tc30_protected_routes_reject_anonymous(client, method, path):
    assert client.request(method, path, json={}).status_code == 401


def test_health_stays_public_and_reveals_no_account_data(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert set(response.json()) == {"status", "database", "foreign_keys"}


# --- TC31: matrix for five roles --------------------------------------------------------


@pytest.mark.parametrize("code, role, expected", CELLS)
def test_tc31_matrix_matches_document(code, role, expected):
    assert level_of(Role(role), Function[code]).value == expected


def test_tc31_exactly_the_five_documented_roles():
    assert [role.value for role in Role] == list(ACCOUNTS)


@pytest.mark.parametrize("role, username", ACCOUNTS.items())
def test_tc31_me_reports_the_role_matrix_row(login, role, username):
    index = list(ACCOUNTS).index(role)
    permissions = login(username).get("/api/auth/me").json()["permissions"]

    assert {p["code"]: p["level"] for p in permissions} == {
        code: levels[index] for code, levels in DOC_MATRIX.items()
    }


def _probe_app() -> FastAPI:
    """Routes guarded the same way future F1-F6 routes will be, per Data Dictionary 5.3.5."""
    probe = FastAPI()
    readable = [level for level in Level if level is not Level.NONE]
    for function in Function:
        probe.get(f"/{function.name}", dependencies=[Depends(require(function, *readable))])(lambda: {})
        probe.post(f"/{function.name}", dependencies=[Depends(require(function, Level.EDIT, Level.PROCESS))])(lambda: {})
    return probe


@pytest.mark.parametrize("code, role, level", CELLS)
def test_tc31_tc32_guard_enforces_every_cell(login, code, role, level):
    session = login(ACCOUNTS[role])
    probe = TestClient(_probe_app(), cookies={COOKIE_NAME: session.cookies[COOKIE_NAME]})

    assert probe.get(f"/{code}").status_code == (403 if level == "–" else 200)
    assert probe.post(f"/{code}").status_code == (200 if level in ("Sửa", "Xử lý") else 403)


# --- TC32: out-of-permission actions are blocked at the API -----------------------------


@pytest.mark.parametrize("username", NON_ADMINS)
@pytest.mark.parametrize(
    "method, path, body",
    [("GET", "/api/users", None), ("GET", "/api/users/roles", None),
     ("POST", "/api/users", NEW_USER), ("PATCH", "/api/users/ND003", {"role": "Quản trị hệ thống"})],
)
def test_tc32_non_admins_are_blocked(login, username, method, path, body):
    assert login(username).request(method, path, json=body).status_code == 403


@pytest.mark.parametrize("username", NON_ADMINS)
def test_tc32_blocked_write_changes_nothing(login, username):
    login(username).patch("/api/users/ND003", json={"role": "Quản trị hệ thống"})
    login(username).post("/api/users", json=NEW_USER)

    with SessionLocal() as db:
        assert db.get(User, "ND003").role is Role.DRIVER
        assert db.scalar(select(User).where(User.username == "nguoimoi")) is None


def test_tc32_forged_token_is_rejected(client):
    forged = jwt.encode({"sub": "ND005", "jti": "x", "exp": 9999999999}, "wrong-secret-" + "y" * 40, algorithm="HS256")

    assert TestClient(client.app, cookies={COOKIE_NAME: forged}).get("/api/users").status_code == 401


def test_tc32_role_is_read_from_database_not_token(login):
    session = login("taixe01")
    login("quantri01").patch("/api/users/ND003", json={"role": "Quản trị hệ thống"})

    assert session.get("/api/users").status_code == 200
    login("quantri01").patch("/api/users/ND003", json={"role": "Tài xế"})
    assert session.get("/api/users").status_code == 403


# --- F7.2 account management ------------------------------------------------------------


def test_admin_lists_users_without_password_data(login):
    response = login("quantri01").get("/api/users")

    assert [u["user_id"] for u in response.json()] == ["ND001", "ND002", "ND003", "ND004", "ND005"]
    assert "password" not in response.text


def test_admin_creates_account_that_can_log_in(login):
    created = login("quantri01").post("/api/users", json=NEW_USER)

    assert created.status_code == 201
    assert created.json()["user_id"] == "ND006"
    assert login("nguoimoi", "MatKhau@123").get("/api/auth/me").json()["user"]["role"] == "Tài xế"


def test_duplicate_username_is_rejected(login):
    response = login("quantri01").post("/api/users", json={**NEW_USER, "username": "taixe01"})

    assert response.status_code == 409


@pytest.mark.parametrize(
    "override",
    [{"role": "Giám đốc"}, {"password": "ngan"}, {"username": "a b"}, {"display_name": ""}],
)
def test_invalid_account_data_is_rejected(login, override):
    assert login("quantri01").post("/api/users", json={**NEW_USER, **override}).status_code == 422


def test_admin_updates_role_and_name(login):
    response = login("quantri01").patch("/api/users/ND003", json={"display_name": "Tên mới", "role": "Quản lý vận hành"})

    assert response.json()["display_name"] == "Tên mới"
    assert response.json()["role"] == "Quản lý vận hành"


def test_admin_resets_password(login):
    login("quantri01").patch("/api/users/ND003", json={"password": "MatKhauMoi@1"})

    assert login("taixe01", "MatKhauMoi@1").get("/api/auth/me").status_code == 200


def test_update_unknown_user_returns_404(login):
    assert login("quantri01").patch("/api/users/ND999", json={"display_name": "X"}).status_code == 404


def test_last_admin_cannot_lose_the_role(login):
    response = login("quantri01").patch("/api/users/ND005", json={"role": "Tài xế"})

    assert response.status_code == 409


# --- TC39: password hashing -------------------------------------------------------------


def test_tc39_passwords_are_stored_as_argon2_hashes():
    with SessionLocal() as db:
        users = list(db.scalars(select(User)))

    assert len(users) == 5
    assert all(u.password_hash.startswith("$argon2id$") for u in users)
    assert all(DEMO_PASSWORD not in u.password_hash for u in users)
    assert len({u.password_hash for u in users}) == 5


def test_tc39_created_and_reset_passwords_are_hashed(login):
    admin = login("quantri01")
    admin.post("/api/users", json=NEW_USER)
    admin.patch("/api/users/ND003", json={"password": "MatKhauMoi@1"})

    with SessionLocal() as db:
        assert db.get(User, "ND006").password_hash.startswith("$argon2id$")
        assert db.get(User, "ND003").password_hash.startswith("$argon2id$")


# --- TC40: no real personal data --------------------------------------------------------


def test_tc40_user_table_has_only_the_five_d8_fields():
    columns = {column["name"] for column in inspect(engine).get_columns("users")}

    assert columns == {"user_id", "username", "display_name", "password_hash", "role"}


def test_tc40_demo_accounts_use_pseudonyms():
    with SessionLocal() as db:
        names = list(db.scalars(select(User.display_name)))

    assert all(name.endswith("Demo") for name in names)
