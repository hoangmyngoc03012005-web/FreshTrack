"""NFR03 / TC37: HTTPS for every Dashboard/API endpoint, over real TLS connections.

A separate uvicorn process is started with HTTPS on a free local port, with certificates created in a
temporary folder and its own temporary database (never database/freshtrack.db, never the user's
%LOCALAPPDATA% certificates). Certificate verification is always on.
"""
import os
import re
import socket
import sqlite3
import ssl
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from cryptography import x509

from app.auth.seed import DEMO_PASSWORD
from app.config import PROJECT_ROOT, settings
from app.main import app

sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
import demo_db  # noqa: E402
import freshtrack_certs as certs  # noqa: E402
import probe  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def tls_dir(tmp_path_factory):
    folder = tmp_path_factory.mktemp("certs")
    actions, problems = certs.ensure(folder)
    assert problems == [] and actions
    return folder


@pytest.fixture(scope="module")
def https_server(tls_dir, tmp_path_factory):
    work = tmp_path_factory.mktemp("https-server")
    port = _free_port()
    env = {
        **os.environ,
        "PYTHONUTF8": "1",
        "FRESHTRACK_DATABASE_URL": f"sqlite:///{(work / 'server.db').as_posix()}",
        "FRESHTRACK_COOKIE_SECURE": "true",
        "FRESHTRACK_MQTT_ENABLED": "false",
        "FRESHTRACK_ALERT_ESCALATION_ENABLED": "false",
        "FRESHTRACK_TELEMETRY_LOG_PATH": str(work / "rejected.jsonl"),
        "FRESHTRACK_DEVICE_API_KEY": "https-test-key",
    }
    p = certs.Paths(tls_dir)
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", str(port),
         "--ssl-keyfile", str(p.server_key), "--ssl-certfile", str(p.server)],
        cwd=PROJECT_ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    context = ssl.create_default_context(cafile=str(p.ca))
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"https://127.0.0.1:{port}/api/health", verify=context, timeout=2).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.3)
    else:
        process.kill()
        pytest.fail("HTTPS test server did not start")
    yield {"port": port, "ca": str(p.ca), "context": context, "db": work / "server.db"}
    process.kill()
    process.wait(10)


def _login(server) -> httpx.Client:
    client = httpx.Client(base_url=f"https://127.0.0.1:{server['port']}", verify=server["context"], timeout=10)
    response = client.post("/api/auth/login", json={"username": "quanly01", "password": DEMO_PASSWORD})
    assert response.status_code == 200, response.text
    return client


def _endpoints():
    """Every API operation, from the application's own OpenAPI schema (path parameters filled in)."""
    for path, operations in app.openapi()["paths"].items():
        concrete = re.sub(r"\{[^}]+\}", "X", path)
        for method in operations:
            yield method.upper(), concrete


# --- TC37: every endpoint over HTTPS, none over plain HTTP ---------------------------------------


def test_tc37_every_api_endpoint_answers_over_https(https_server):
    endpoints = list(_endpoints())
    assert len(endpoints) >= 40  # the whole API, read from the application itself
    client = _login(https_server)
    served = []
    for method, path in endpoints:
        response = client.request(method, path)
        assert response.url.scheme == "https"
        served.append((method, path, response.status_code))
    assert len(served) == len(endpoints)  # 100% answered through TLS


def test_tc37_plain_http_is_refused_on_every_endpoint(https_server):
    for method, path in _endpoints():
        with pytest.raises(httpx.HTTPError):
            httpx.request(method, f"http://127.0.0.1:{https_server['port']}{path}", timeout=3)


def test_certificate_is_valid_for_localhost_and_127_0_0_1(https_server):
    for host in ("localhost", "127.0.0.1"):
        response = httpx.get(f"https://{host}:{https_server['port']}/api/health", verify=https_server["context"], timeout=5)
        assert response.status_code == 200 and response.json()["status"] == "ok"


def test_a_certificate_from_another_ca_is_rejected(https_server, tmp_path):
    certs.ensure(tmp_path)  # a different, unrelated CA
    other = ssl.create_default_context(cafile=str(certs.Paths(tmp_path).ca))
    with pytest.raises(httpx.ConnectError, match="CERTIFICATE_VERIFY_FAILED"):
        httpx.get(f"https://127.0.0.1:{https_server['port']}/api/health", verify=other, timeout=5)
    with pytest.raises(httpx.ConnectError, match="CERTIFICATE_VERIFY_FAILED"):  # nor by the system store alone
        httpx.get(f"https://127.0.0.1:{https_server['port']}/api/health", timeout=5)


def test_login_cookie_is_secure_and_works_over_https(https_server):
    client = httpx.Client(base_url=f"https://127.0.0.1:{https_server['port']}", verify=https_server["context"], timeout=10)
    response = client.post("/api/auth/login", json={"username": "giamsat01", "password": DEMO_PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie
    assert client.get("/api/auth/me").json()["user"]["username"] == "giamsat01"
    assert client.get("/api/dashboard").status_code == 200  # an authenticated business endpoint
    assert httpx.get(f"https://127.0.0.1:{https_server['port']}/api/auth/me", verify=https_server["context"]).status_code == 401


def test_health_probe_used_by_the_scripts(https_server, tmp_path):
    url = f"https://127.0.0.1:{https_server['port']}/api/health"
    assert probe.probe(url, https_server["ca"], 3)[0] == 0
    certs.ensure(tmp_path)
    assert probe.probe(url, str(certs.Paths(tmp_path).ca), 3)[0] == 2  # wrong CA: verification failure
    assert probe.probe(f"http://127.0.0.1:{https_server['port']}/api/health", None, 3)[0] in (1, 3)


def test_https_test_server_used_its_own_database(https_server):
    assert https_server["db"].exists()
    assert Path(settings.database_url.removeprefix("sqlite:///")).resolve() != https_server["db"].resolve()


def test_cookie_is_not_secure_by_default_and_secure_when_enabled(monkeypatch):
    from fastapi.testclient import TestClient

    plain = TestClient(app).post("/api/auth/login", json={"username": "quanly01", "password": DEMO_PASSWORD})
    assert "secure" not in plain.headers["set-cookie"].lower()  # default stays False (HTTP test setup)
    monkeypatch.setattr(settings, "cookie_secure", True)
    secure = TestClient(app, base_url="https://testserver").post("/api/auth/login", json={"username": "quanly01", "password": DEMO_PASSWORD})
    assert "secure" in secure.headers["set-cookie"].lower()


# --- Local certificates --------------------------------------------------------------------------


def test_certificates_have_san_chain_and_private_keys(tls_dir):
    p = certs.Paths(tls_dir)
    server = x509.load_pem_x509_certificate(p.server.read_bytes())
    ca = x509.load_pem_x509_certificate(p.ca.read_bytes())
    server.verify_directly_issued_by(ca)
    san = server.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert san.get_values_for_type(x509.DNSName) == ["localhost"]
    assert [str(a) for a in san.get_values_for_type(x509.IPAddress)] == ["127.0.0.1"]
    assert ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is True
    assert server.not_valid_after_utc - datetime.now(UTC) > timedelta(days=300)
    assert certs.key_access_problems(p.server_key) == [] and certs.key_access_problems(p.ca_key) == []
    assert certs.all_problems(p) == []


def test_ensure_does_not_recreate_valid_certificates(tmp_path):
    certs.ensure(tmp_path)
    p = certs.Paths(tmp_path)
    before = (p.ca.read_bytes(), p.server.read_bytes(), p.server_key.read_bytes())
    actions, problems = certs.ensure(tmp_path)
    assert (actions, problems) == ([], [])
    assert (p.ca.read_bytes(), p.server.read_bytes(), p.server_key.read_bytes()) == before


def test_broken_or_expiring_server_certificate_is_replaced_but_the_ca_is_kept(tmp_path, monkeypatch):
    certs.ensure(tmp_path)
    p = certs.Paths(tmp_path)
    ca_before = p.ca.read_bytes()
    p.server.write_text("broken")
    assert certs.ensure(tmp_path)[0] == ["tạo lại chứng chỉ máy chủ"]
    monkeypatch.setattr(certs, "SERVER_DAYS", 10)  # a certificate that expires within the 30-day margin
    certs._create_server(p)
    assert any("hết hạn" in problem for problem in certs.server_problems(p))
    monkeypatch.setattr(certs, "SERVER_DAYS", 397)
    assert certs.ensure(tmp_path)[0] == ["tạo lại chứng chỉ máy chủ"]
    assert p.ca.read_bytes() == ca_before and certs.all_problems(p) == []


def test_server_certificate_signed_by_another_ca_is_detected(tmp_path):
    certs.ensure(tmp_path / "a")
    certs.ensure(tmp_path / "b")
    a, b = certs.Paths(tmp_path / "a"), certs.Paths(tmp_path / "b")
    a.server.write_bytes(b.server.read_bytes())
    a.server_key.write_bytes(b.server_key.read_bytes())
    assert "chứng chỉ máy chủ không do CA cục bộ ký" in certs.server_problems(a)


def test_open_key_permissions_are_detected_and_fixed(tmp_path):
    certs.ensure(tmp_path)
    p = certs.Paths(tmp_path)
    if os.name == "nt":
        subprocess.run(["icacls", str(p.server_key), "/grant", "*S-1-5-32-545:R"], check=True, capture_output=True)  # BUILTIN\Users
    else:
        p.server_key.chmod(0o644)
    assert certs.key_access_problems(p.server_key)
    actions, problems = certs.ensure(tmp_path)
    assert "giới hạn quyền đọc server-key.pem" in actions and problems == []


def test_certificates_are_kept_outside_the_project_by_default():
    folder = certs.default_dir().resolve()
    assert PROJECT_ROOT.resolve() not in folder.parents and folder.parts[-2:] == ("FreshTrack", "certs")


# --- Demo database copy --------------------------------------------------------------------------


def test_demo_copy_includes_wal_data_and_leaves_the_source_untouched(tmp_path):
    source = tmp_path / "source.db"
    writer = sqlite3.connect(source)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE t (x)")
    writer.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(50)])
    writer.commit()  # committed rows still in the -wal file (no checkpoint yet)
    assert Path(str(source) + "-wal").stat().st_size > 0
    before = writer.execute("SELECT count(*), sum(x) FROM t").fetchone()

    target, action = demo_db.prepare(reset=False, source=source, target=tmp_path / "demo" / "demo.db")
    assert "tạo bản sao" in action
    copy = sqlite3.connect(target)
    assert copy.execute("SELECT count(*), sum(x) FROM t").fetchone() == before
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    copy.execute("INSERT INTO t VALUES (999)")  # writing the copy...
    copy.commit()
    copy.close()
    assert writer.execute("SELECT count(*), sum(x) FROM t").fetchone() == before  # ...never reaches the source
    writer.close()

    again = demo_db.prepare(reset=False, source=source, target=target)
    assert again[1] == "dùng lại CSDL demo đã có"


def test_demo_copy_refuses_to_target_the_real_database(tmp_path):
    with pytest.raises(SystemExit):
        demo_db.prepare(reset=True, source=demo_db.REAL_DB, target=demo_db.REAL_DB)
    assert demo_db.is_demo(demo_db.demo_path()) and not demo_db.is_demo(demo_db.REAL_DB)
    assert not demo_db.is_demo(tmp_path / "other.db")
